
import asyncio
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Path, status
from tortoise.transactions import in_transaction

from app import logging, schemas
from app.config import Config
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
            rule.setProgramSearchCondition(schemas.ProgramSearchCondition(
                keyword = item.keyword,
                # 番組概要まで検索すると、出演者や主題歌の紹介などで作品名に触れただけの番組にも一致してしまう
                is_title_only = True,
                # 同じ理由で、ジャンルもアニメに限定する (中分類の空文字列はすべての中分類に一致する)
                genre_ranges = [{'major': 'アニメ・特撮', 'middle': ''}],
                service_ranges = register_request.service_ranges,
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
            )
            created_count += 1

    logging.info(f'[AnimeSeasonsRouter][SeasonalAnimeRulesRegisterAPI] Created {created_count} seasonal anime rule(s). '
                 f'[year: {season.year}, season: {season.season}]')

    # 登録直後にスキャンを走らせ、マッチした番組の予約をすぐ生成する
    if created_count > 0:
        asyncio.create_task(MirakurunRuleMatchTask.runNow())  # noqa: RUF006
    return await GetSeasonalAnimes(season)
