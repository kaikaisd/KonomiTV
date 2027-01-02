
import asyncio
from datetime import date
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Path, status
from tortoise.transactions import in_transaction

from app import logging, schemas
from app.config import Config
from app.models.Channel import Channel
from app.models.MirakurunRecordingRule import MirakurunRecordingRule
from app.models.SeasonalAnimeRule import SeasonalAnimeRule
from app.recording.MirakurunRuleMatchTask import MirakurunRuleMatchTask
from app.utils.AnimeSeason import AnimeSeason
from app.utils.SeasonalAnimeClient import SeasonalAnimeClient


async def CheckMirakurunBackend() -> None:
    """
    録画バックエンドが Mirakurun であることを確認する。
    EDCB はキーワード自動予約条件の登録時に ID を返さず、作品とルールを確実に紐付けられないため対応していない。

    Raises:
        HTTPException: 録画バックエンドが Mirakurun ではない場合
    """

    if Config().general.backend != 'Mirakurun':
        raise HTTPException(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            detail = 'This API is only available when the backend is Mirakurun',
        )


async def GetAnimeSeason(
    year: Annotated[int, Path(description='放送年。', ge=2000, le=2100)],
    season: Annotated[Literal['Winter', 'Spring', 'Summer', 'Autumn'], Path(description='放送シーズン。')],
) -> AnimeSeason:
    """ パスパラメータから放送シーズンを取得する """

    return AnimeSeason(year=year, season=season)


# ルーター
router = APIRouter(
    tags = ['Anime Seasons'],
    prefix = '/api/recording/anime-seasons',
    dependencies = [Depends(CheckMirakurunBackend)],
)

# 二重送信によって同じ作品のルールが重複して作成されるのを防ぐためのロック
register_lock = asyncio.Lock()


async def FetchSeasonalAnimes(season: AnimeSeason) -> list[schemas.SeasonalAnime]:
    """
    シーズンアニメの一覧を取得する。取得に失敗した場合は API のエラーレスポンスに変換する。

    Args:
        season (AnimeSeason): 放送シーズン

    Returns:
        list[schemas.SeasonalAnime]: シーズンアニメの一覧

    Raises:
        HTTPException: Bangumi から取得できなかった場合
    """

    try:
        return await SeasonalAnimeClient.fetchSeason(season)
    except httpx.HTTPError as ex:
        raise HTTPException(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            detail = 'Failed to fetch seasonal anime from Bangumi',
        ) from ex


async def GetSeasonalAnimes(season: AnimeSeason) -> schemas.SeasonalAnimes:
    """
    シーズンアニメの一覧を、各作品から作成済みのキーワード自動予約条件の ID とともに取得する。

    Args:
        season (AnimeSeason): 放送シーズン

    Returns:
        schemas.SeasonalAnimes: シーズンアニメの一覧
    """

    animes = await FetchSeasonalAnimes(season)
    seasonal_rules = await SeasonalAnimeRule.filter(season_year=season.year, season=season.season).all()
    rule_ids = {rule.bangumi_subject_id: rule.recording_rule_id for rule in seasonal_rules}
    return schemas.SeasonalAnimes(
        total = len(animes),
        year = season.year,
        season = season.season,
        tag = season.tag,
        start_date = season.start_date,
        end_date = season.end_date,
        is_ended = season.isEnded(),
        # キャッシュされている一覧を書き換えないよう、コピーに対して予約状況を設定する
        animes = [
            anime.model_copy(update={'reservation_condition_id': rule_ids.get(anime.bangumi_subject_id)})
            for anime in animes
        ],
    )


def CreateProgramSearchCondition(
    keyword: str,
    service_ranges: list[schemas.ProgramSearchConditionService] | None,
) -> schemas.ProgramSearchCondition:
    """
    シーズンアニメの放送に一致する番組検索条件を作成する。

    Args:
        keyword (str): 検索キーワード
        service_ranges (list[schemas.ProgramSearchConditionService] | None): 対象のチャンネル (None の場合は全チャンネル)

    Returns:
        schemas.ProgramSearchCondition: 番組検索条件
    """

    return schemas.ProgramSearchCondition(
        keyword = keyword,
        # 番組概要まで検索すると、出演者や主題歌の紹介などで作品名に触れただけの番組にも一致してしまう
        is_title_only = True,
        # 同じ理由で、ジャンルもアニメに限定する (中分類の空文字列はすべての中分類に一致する)
        genre_ranges = [{'major': 'アニメ・特撮', 'middle': ''}],
        service_ranges = service_ranges,
    )


async def GetCandidateServiceRanges(
    channel_type: Literal['Auto', 'GR', 'BS', 'CS'],
    service_ranges: list[schemas.ProgramSearchConditionService] | None,
) -> list[schemas.ProgramSearchConditionService]:
    """
    録画するチャンネルを自動で決める際の、候補のチャンネルを取得する。

    Args:
        channel_type (Literal['Auto', 'GR', 'BS', 'CS']): 放送種別 (Auto の場合は BS4K 以外のすべて)
        service_ranges (list[schemas.ProgramSearchConditionService] | None): ユーザーが絞り込んだチャンネル (None の場合は全チャンネル)

    Returns:
        list[schemas.ProgramSearchConditionService]: 候補のチャンネル

    Raises:
        HTTPException: 候補のチャンネルが 1 つもない場合
    """

    # BS4K は同じ番組が BS でも放送されることが多く、録画形式も異なるため、自動では選ばない
    channel_types = ['GR', 'BS', 'CS', 'CATV', 'SKY'] if channel_type == 'Auto' else [channel_type]
    allowed_services = (
        {(service.network_id, service.service_id) for service in service_ranges}
        if service_ranges is not None else None
    )
    candidates = [
        schemas.ProgramSearchConditionService(
            network_id = channel.network_id,
            transport_stream_id = channel.transport_stream_id or 0,
            service_id = channel.service_id,
        )
        for channel in await Channel.filter(type__in=channel_types, is_watchable=True, is_radiochannel=False)
        if allowed_services is None or (channel.network_id, channel.service_id) in allowed_services
    ]

    # 空のリストは「全チャンネル」として扱われ、意図しないチャンネルまで録画してしまうためエラーにする
    if len(candidates) == 0:
        raise HTTPException(
            status_code = status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail = 'No channels are available for the specified channel type',
        )
    return candidates


def ParseAirDate(air_date: str | None) -> date | None:
    """
    Bangumi に登録されている放送開始日を変換する。

    Args:
        air_date (str | None): 放送開始日 (YYYY-MM-DD)

    Returns:
        date | None: 放送開始日 (未定の場合や、日付として解釈できない場合は None)
    """

    try:
        return date.fromisoformat(air_date) if air_date is not None else None
    except ValueError:
        return None


@router.get(
    '/subjects/{bangumi_subject_id}/casts',
    summary = 'シーズンアニメ声優一覧 API',
    response_description = '登場人物と声優のリスト。',
    response_model = schemas.SeasonalAnimeCasts,
)
async def SeasonalAnimeCastsAPI(
    bangumi_subject_id: Annotated[int, Path(description='Bangumi の条目 ID 。', ge=1)],
):
    """
    指定された作品の登場人物と声優の一覧を Bangumi から取得する。
    """

    try:
        return schemas.SeasonalAnimeCasts(casts=await SeasonalAnimeClient.fetchCasts(bangumi_subject_id))
    except httpx.HTTPError as ex:
        raise HTTPException(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            detail = 'Failed to fetch casts from Bangumi',
        ) from ex


@router.get(
    '/{year}/{season}',
    summary = 'シーズンアニメ一覧 API',
    response_description = 'シーズンアニメのリスト。',
    response_model = schemas.SeasonalAnimes,
)
async def SeasonalAnimesAPI(
    season: Annotated[AnimeSeason, Depends(GetAnimeSeason)],
):
    """
    指定された放送シーズン (3 か月) に始まるテレビアニメの一覧を Bangumi から取得する。
    """

    return await GetSeasonalAnimes(season)


@router.get(
    '/{year}/{season}/trailers',
    summary = 'シーズンアニメ PV 一覧 API',
    response_description = 'PV が見つかった作品と、YouTube の動画 ID のリスト。',
    response_model = schemas.SeasonalAnimeTrailers,
)
async def SeasonalAnimeTrailersAPI(
    season: Annotated[AnimeSeason, Depends(GetAnimeSeason)],
):
    """
    指定された放送シーズン (3 か月) に始まるテレビアニメの PV の一覧を AniList から取得する。
    """

    try:
        return schemas.SeasonalAnimeTrailers(trailers=await SeasonalAnimeClient.fetchTrailers(season))
    except httpx.HTTPError as ex:
        raise HTTPException(
            status_code = status.HTTP_503_SERVICE_UNAVAILABLE,
            detail = 'Failed to fetch trailers from AniList',
        ) from ex


@router.post(
    '/{year}/{season}/broadcasts',
    summary = 'シーズンアニメ初回放送検索 API',
    response_description = '放送種別ごとの最初の放送のリスト。',
    response_model = schemas.SeasonalAnimeBroadcasts,
)
async def SeasonalAnimeBroadcastsAPI(
    season: Annotated[AnimeSeason, Depends(GetAnimeSeason)],
    search_request: Annotated[schemas.SeasonalAnimeBroadcastsSearchRequest, Body(description='検索するシーズンアニメ。')],
):
    """
    指定された作品が最初に放送されるチャンネルと時刻を、現在の番組表から地上波・BS・CS などの放送種別ごとに検索する。
    """

    anime = next((
        anime for anime in await FetchSeasonalAnimes(season)
        if anime.bangumi_subject_id == search_request.bangumi_subject_id
    ), None)
    if anime is None:
        raise HTTPException(
            status_code = status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail = 'Specified anime was not found in the season',
        )

    # ルールの作成後に録画するチャンネルを決める処理と同じ方法で検索し、表示と実際の録画が食い違わないようにする
    broadcasts = await MirakurunRuleMatchTask.findFirstBroadcasts(
        CreateProgramSearchCondition(
            search_request.keyword,
            await GetCandidateServiceRanges('Auto', search_request.service_ranges),
        ),
        ParseAirDate(anime.air_date),
    )

    # 放送の早い順に並んでいるため、放送種別ごとに最初に現れたものだけを残す
    first_broadcasts: dict[str, schemas.SeasonalAnimeBroadcast] = {}
    for broadcast in broadcasts:
        first_broadcasts.setdefault(broadcast.channel.type, schemas.SeasonalAnimeBroadcast(
            channel_type = broadcast.channel.type,
            channel_name = broadcast.channel.name,
            program_title = broadcast.program_title,
            start_time = broadcast.start_time,
            is_first_episode = broadcast.is_first_episode,
        ))
    return schemas.SeasonalAnimeBroadcasts(broadcasts=list(first_broadcasts.values()))


@router.post(
    '/{year}/{season}/rules',
    summary = 'シーズンアニメ一括予約 API',
    response_description = '予約状況を反映したシーズンアニメのリスト。',
    response_model = schemas.SeasonalAnimes,
    status_code = status.HTTP_201_CREATED,
)
async def SeasonalAnimeRulesRegisterAPI(
    season: Annotated[AnimeSeason, Depends(GetAnimeSeason)],
    register_request: Annotated[schemas.SeasonalAnimeRulesRegisterRequest, Body(description='予約するシーズンアニメ。')],
):
    """
    選択されたシーズンアニメごとに、キーワード自動予約条件を作成する。<br>
    放送種別が All 以外の場合は、その中で最初に放送されるチャンネルだけを録画する。番組表にまだ放送が載っていない作品は、載った時点でチャンネルを決める。<br>
    既に作成済みの作品は無視する。作成した条件は、シーズンの終了後に自動で無効化・アーカイブされる。
    """

    # 終了したシーズンのルールは作成してもすぐにアーカイブされてしまうため、受け付けない
    if season.isEnded() is True:
        raise HTTPException(
            status_code = status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail = 'Specified anime season has already ended',
        )

    # 作品名や画像はクライアントから受け取らず、Bangumi から取得した情報を使う
    animes = {anime.bangumi_subject_id: anime for anime in await FetchSeasonalAnimes(season)}
    if any(item.bangumi_subject_id not in animes for item in register_request.animes):
        raise HTTPException(
            status_code = status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail = 'Specified anime was not found in the season',
        )

    created_count = 0
    # 途中で失敗した場合に一部の作品だけが登録された状態にならないよう、まとめて 1 つのトランザクションで登録する
    async with register_lock, in_transaction():
        registered_ids = {
            rule.bangumi_subject_id
            for rule in await SeasonalAnimeRule.filter(season_year=season.year, season=season.season).all()
        }
        for item in register_request.animes:
            if item.bangumi_subject_id in registered_ids:
                continue
            registered_ids.add(item.bangumi_subject_id)
            rule = MirakurunRecordingRule()
            rule.setProgramSearchCondition(CreateProgramSearchCondition(
                item.keyword,
                register_request.service_ranges if item.channel_type == 'All' else
                await GetCandidateServiceRanges(item.channel_type, register_request.service_ranges),
            ))
            rule.setRecordSettings(register_request.record_settings)
            await rule.save()
            await SeasonalAnimeRule.create(
                recording_rule = rule,
                bangumi_subject_id = item.bangumi_subject_id,
                title = animes[item.bangumi_subject_id].title,
                image_url = animes[item.bangumi_subject_id].image_url,
                season_year = season.year,
                season = season.season,
                air_date = ParseAirDate(animes[item.bangumi_subject_id].air_date),
                is_channel_selection_pending = item.channel_type != 'All',
            )
            created_count += 1

    logging.info(f'[AnimeSeasonsRouter][SeasonalAnimeRulesRegisterAPI] Created {created_count} seasonal anime rule(s). '
                 f'[year: {season.year}, season: {season.season}]')

    # 登録直後にスキャンを走らせ、マッチした番組の予約をすぐ生成する
    if created_count > 0:
        asyncio.create_task(MirakurunRuleMatchTask.runNow())  # noqa: RUF006
    return await GetSeasonalAnimes(season)
