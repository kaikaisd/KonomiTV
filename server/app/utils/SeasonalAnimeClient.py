from __future__ import annotations

import asyncio
import re
import time
import unicodedata
from datetime import timedelta
from typing import Any, ClassVar, cast

import httpx

from app import logging, schemas
from app.constants import HTTPX_CLIENT
from app.utils.AnimeSeason import AnimeSeason
from app.utils.BangumiClient import BangumiClient
from app.utils.TSInformation import TSInformation


class SeasonalAnimeClient:
    """
    Bangumi の公開 API から、放送シーズンごとのアニメの一覧と声優の情報を取得する。
    Bangumi には PV の情報がないため、PV だけは AniList の公開 API から取得する。
    どちらも匿名で閲覧できるため、アカウントとの連携は必要としない。
    """

    # 1 回のリクエストで取得する作品数
    PAGE_SIZE: ClassVar[int] = 20
    # 1 シーズンあたりに取得する作品数の上限 (API の仕様変更などで無限に取得し続けるのを防ぐ)
    MAX_SUBJECTS: ClassVar[int] = 300
    # 取得した情報をメモリ上に保持する時間 (秒)
    CACHE_TTL_SECONDS: ClassVar[float] = 6 * 60 * 60
    # Bangumi API の応答を待つ時間 (秒)
    TIMEOUT_SECONDS: ClassVar[float] = 15.0

    # AniList の API の URL と、シーズンの作品を PV の情報とともに取得する GraphQL クエリ
    ANILIST_API_URL: ClassVar[str] = 'https://graphql.anilist.co'
    ANILIST_QUERY: ClassVar[str] = '''
        query ($page: Int, $start: FuzzyDateInt, $end: FuzzyDateInt) {
            Page(page: $page, perPage: 50) {
                pageInfo { hasNextPage }
                media(type: ANIME, format_in: [TV, TV_SHORT, ONA], startDate_greater: $start, startDate_lesser: $end, sort: ID) {
                    title { native }
                    trailer { id site }
                }
            }
        }
    '''
    # AniList から取得するページ数の上限 (リクエスト数の制限が厳しいため、無制限に取得しない)
    ANILIST_MAX_PAGES: ClassVar[int] = 6
    # YouTube の動画 ID の形式 (クライアントで埋め込み URL に使うため、想定外の文字列は受け付けない)
    YOUTUBE_VIDEO_ID_PATTERN: ClassVar[re.Pattern[str]] = re.compile(r'[A-Za-z0-9_-]{11}')

    # 取得済みの情報のキャッシュ (値は取得した時刻とのタプル)
    _season_cache: ClassVar[dict[AnimeSeason, tuple[float, list[schemas.SeasonalAnime]]]] = {}
    _cast_cache: ClassVar[dict[int, tuple[float, list[schemas.SeasonalAnimeCast]]]] = {}
    _trailer_cache: ClassVar[dict[AnimeSeason, tuple[float, list[schemas.SeasonalAnimeTrailer]]]] = {}
    # 一覧の表示時に声優の情報をまとめて要求されても、Bangumi に過度な負荷を掛けないよう同時接続数を制限する
    _semaphore: ClassVar[asyncio.Semaphore] = asyncio.Semaphore(4)

    # 作品名の末尾にある「第2期」「Season 2」などの表記
    ## EPG では放送局ごとに表記が異なったり省略されたりするため、検索キーワードからは取り除く
    SEASON_SUFFIX_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r'\s*[(\[]?(?:'
        r'第\s*[0-9一二三四五六七八九十]+\s*(?:期|クール|シーズン)'
        r'|(?<![0-9])[0-9]+\s*(?:期|クール目)'
        r'|(?:the\s+)?(?:final|[0-9]+(?:st|nd|rd|th)|first|second|third|fourth|fifth)\s+season'
        r'|(?:season|シーズン)\s*[0-9]+'
        r').*$',
        re.IGNORECASE,
    )
    # 作品名の途中から始まる「～副題～」と、その直前や末尾にある、続編であることを表すローマ数字
    ## 副題は EPG では省略されたり、波線の種類が異なったりするため、検索キーワードからは取り除く
    SUBTITLE_PATTERN: ClassVar[re.Pattern[str]] = re.compile(r'^([^~～〜]+?)\s*[~～〜].*$')
    ROMAN_NUMERAL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(r'\s*(?:[Ⅱ-Ⅻ]|(?<=[^A-Za-z])(?:II|III|IV|VI|VII|VIII))$')

    @classmethod
    def buildKeyword(cls, title: str) -> str:
        """
        作品名から、EPG の番組名に一致しやすい検索キーワードを生成する。

        Args:
            title (str): 作品名

        Returns:
            str: 検索キーワード
        """

        # DB に保存されている番組名と同じ規則で、英数字や記号の表記を揃える
        formatted_title = TSInformation.formatString(title).strip()
        keyword = cls.SEASON_SUFFIX_PATTERN.sub('', formatted_title).strip()
        keyword = cls.SUBTITLE_PATTERN.sub(r'\1', keyword).strip()
        keyword = cls.ROMAN_NUMERAL_PATTERN.sub('', keyword).strip()

        # 短すぎるキーワードは無関係な番組にまで一致してしまうため、その場合は元の作品名をそのまま使う
        return keyword if len(keyword) >= 2 else formatted_title

    @classmethod
    def _parseSubject(cls, subject: dict[str, Any]) -> schemas.SeasonalAnime | None:
        """
        Bangumi の条目を、シーズンアニメの情報に変換する。

        Args:
            subject (dict[str, Any]): Bangumi の条目

        Returns:
            schemas.SeasonalAnime | None: シーズンアニメの情報 (日本のテレビアニメではない場合は None)
        """

        # 劇場版・OVA・Web 配信のみの作品は、テレビ放送を録画できないため除外する
        platform = str(subject.get('platform') or '')
        if platform not in ('', 'TV'):
            return None

        # 制作国が明記されていて、かつ日本を含まない作品は除外する
        meta_tags = {str(tag) for tag in subject.get('meta_tags') or []}
        if '日本' not in meta_tags and len(meta_tags & {'中国', '欧美', '美国', '韩国'}) > 0:
            return None

        title = str(subject.get('name') or subject.get('name_cn') or '').strip()
        if title == '' or subject.get('nsfw') is True:
            return None

        images = cast(dict[str, Any], subject.get('images') or {})
        return schemas.SeasonalAnime(
            bangumi_subject_id = int(subject['id']),
            title = title,
            image_url = str(images.get('large') or images.get('common') or subject.get('image') or '') or None,
            introduction = str(subject.get('summary') or '').replace('\r\n', '\n').strip(),
            air_date = str(subject.get('date') or '') or None,
            episode_count = int(subject.get('eps') or 0) or None,
            keyword = cls.buildKeyword(title),
        )

    @classmethod
    async def fetchSeason(cls, season: AnimeSeason) -> list[schemas.SeasonalAnime]:
        """
        指定した放送シーズンに始まるテレビアニメの一覧を取得する。

        Args:
            season (AnimeSeason): 放送シーズン

        Returns:
            list[schemas.SeasonalAnime]: 注目度の高い順に並んだアニメの一覧

        Raises:
            httpx.HTTPError: Bangumi から取得できず、以前に取得した情報もない場合
        """

        cached = cls._season_cache.get(season)
        if cached is not None and time.monotonic() - cached[0] < cls.CACHE_TTL_SECONDS:
            return cached[1]

        animes: dict[int, schemas.SeasonalAnime] = {}
        try:
            offset = 0
            async with HTTPX_CLIENT() as httpx_client:
                while offset < cls.MAX_SUBJECTS:
                    response = await httpx_client.post(
                        url = f'{BangumiClient.API_BASE_URL}/search/subjects',
                        params = {'limit': cls.PAGE_SIZE, 'offset': offset},
                        json = {
                            'keyword': '',
                            'sort': 'heat',
                            'filter': {
                                # 2 はアニメを表す
                                'type': [2],
                                'air_date': [
                                    f'>={season.start_date - timedelta(days=season.EARLY_START_DAYS)}',
                                    f'<={season.end_date - timedelta(days=season.EARLY_START_DAYS)}',
                                ],
                            },
                        },
                        timeout = cls.TIMEOUT_SECONDS,
                    )
                    response.raise_for_status()
                    payload = cast(dict[str, Any], response.json())
                    subjects = cast(list[dict[str, Any]], payload.get('data') or [])
                    for subject in subjects:
                        anime = cls._parseSubject(subject)
                        if anime is not None:
                            animes[anime.bangumi_subject_id] = anime

                    # 実際に返ってきた件数だけ進めることで、API 側の上限が PAGE_SIZE より小さくても取りこぼさない
                    offset += len(subjects)
                    if len(subjects) == 0 or offset >= int(payload.get('total') or 0):
                        break
        # JSON として解釈できない応答も、接続エラーと同じく取得の失敗として扱う
        except (httpx.HTTPError, ValueError) as ex:
            logging.warning(f'[SeasonalAnimeClient][fetchSeason] Failed to fetch seasonal anime. [season: {season}]', exc_info=ex)
            # 一時的な障害であれば、期限が切れていても以前に取得した情報を返した方が役に立つ
            if cached is not None:
                return cached[1]
            if isinstance(ex, httpx.HTTPError):
                raise
            raise httpx.DecodingError('Invalid response from Bangumi') from ex

        result = list(animes.values())
        cls._season_cache[season] = (time.monotonic(), result)
        return result

    @classmethod
    async def fetchCasts(cls, bangumi_subject_id: int) -> list[schemas.SeasonalAnimeCast]:
        """
        指定した作品の登場人物と声優の一覧を取得する。

        Args:
            bangumi_subject_id (int): Bangumi の条目 ID

        Returns:
            list[schemas.SeasonalAnimeCast]: 主要な登場人物から順に並んだ、登場人物と声優の一覧

        Raises:
            httpx.HTTPError: Bangumi から取得できず、以前に取得した情報もない場合
        """

        cached = cls._cast_cache.get(bangumi_subject_id)
        if cached is not None and time.monotonic() - cached[0] < cls.CACHE_TTL_SECONDS:
            return cached[1]

        try:
            async with cls._semaphore, HTTPX_CLIENT() as httpx_client:
                response = await httpx_client.get(
                    url = f'{BangumiClient.API_BASE_URL}/subjects/{bangumi_subject_id}/characters',
                    timeout = cls.TIMEOUT_SECONDS,
                )
                response.raise_for_status()
                characters = cast(list[dict[str, Any]], response.json())
        except (httpx.HTTPError, ValueError) as ex:
            logging.warning(
                f'[SeasonalAnimeClient][fetchCasts] Failed to fetch casts. [bangumi_subject_id: {bangumi_subject_id}]', exc_info=ex)
            if cached is not None:
                return cached[1]
            if isinstance(ex, httpx.HTTPError):
                raise
            raise httpx.DecodingError('Invalid response from Bangumi') from ex

        # 声優がまだ発表されていない登場人物は省き、主人公 (主角) → 脇役 (配角) → その他の順に並べる
        relation_order = {'主角': 0, '配角': 1}
        characters.sort(key=lambda character: relation_order.get(str(character.get('relation')), 2))
        casts = [
            schemas.SeasonalAnimeCast(
                character_name = str(character.get('name') or ''),
                voice_actor_names = [str(actor['name']) for actor in character['actors'] if actor.get('name')],
            )
            for character in characters if character.get('actors')
        ]
        cls._cast_cache[bangumi_subject_id] = (time.monotonic(), casts)
        return casts

    @classmethod
    def _normalizeTitle(cls, title: str) -> str:
        """
        作品名を、サービスごとの表記の違いを無視して比較できる形に変換する。

        Args:
            title (str): 作品名

        Returns:
            str: 空白や記号を取り除き、英数字の表記を揃えた作品名
        """

        return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', title)).casefold()

    @classmethod
    def _matchTrailers(
        cls,
        animes: list[schemas.SeasonalAnime],
        media_list: list[dict[str, Any]],
    ) -> list[schemas.SeasonalAnimeTrailer]:
        """
        Bangumi の作品と AniList の作品を作品名で照合し、作品ごとの PV を取得する。

        Args:
            animes (list[schemas.SeasonalAnime]): Bangumi から取得した作品
            media_list (list[dict[str, Any]]): AniList から取得した、同じシーズンの作品

        Returns:
            list[schemas.SeasonalAnimeTrailer]: PV が見つかった作品の一覧
        """

        # まず作品名全体で照合し、一致しなければ「第2期」や副題などを除いたキーワードで照合する
        ## どちらも同じシーズンの作品だけを比較するため、キーワードが一致しても別の期と取り違えることはほとんどない
        media_by_title: dict[str, list[dict[str, Any]]] = {}
        media_by_keyword: dict[str, list[dict[str, Any]]] = {}
        for media in media_list:
            title = str((media.get('title') or {}).get('native') or '')
            if title == '':
                continue
            media_by_title.setdefault(cls._normalizeTitle(title), []).append(media)
            media_by_keyword.setdefault(cls._normalizeTitle(cls.buildKeyword(title)), []).append(media)
        keywords = [cls._normalizeTitle(anime.keyword) for anime in animes]

        trailers: list[schemas.SeasonalAnimeTrailer] = []
        for anime, keyword in zip(animes, keywords):
            # 記号だけの作品名は正規化すると空になり、無関係な作品と一致してしまうため照合しない
            matches = media_by_title.get(cls._normalizeTitle(anime.title) or ' ', [])
            # キーワードが同じ作品が複数ある場合は、どの作品の PV か判断できないため採用しない
            if len(matches) == 0 and keyword != '' and keywords.count(keyword) == 1:
                matches = media_by_keyword.get(keyword, [])
            if len(matches) != 1:
                continue
            trailer = matches[0].get('trailer') or {}
            video_id = str(trailer.get('id') or '')
            if trailer.get('site') == 'youtube' and cls.YOUTUBE_VIDEO_ID_PATTERN.fullmatch(video_id) is not None:
                trailers.append(schemas.SeasonalAnimeTrailer(
                    bangumi_subject_id = anime.bangumi_subject_id,
                    youtube_video_id = video_id,
                ))
        return trailers

    @classmethod
    async def fetchTrailers(cls, season: AnimeSeason) -> list[schemas.SeasonalAnimeTrailer]:
        """
        指定した放送シーズンに始まるテレビアニメの PV の一覧を取得する。

        Args:
            season (AnimeSeason): 放送シーズン

        Returns:
            list[schemas.SeasonalAnimeTrailer]: PV が見つかった作品の一覧

        Raises:
            httpx.HTTPError: Bangumi か AniList から取得できず、以前に取得した情報もない場合
        """

        cached = cls._trailer_cache.get(season)
        if cached is not None and time.monotonic() - cached[0] < cls.CACHE_TTL_SECONDS:
            return cached[1]

        try:
            animes = await cls.fetchSeason(season)
            media_list: list[dict[str, Any]] = []
            async with HTTPX_CLIENT() as httpx_client:
                for page in range(1, cls.ANILIST_MAX_PAGES + 1):
                    response = await httpx_client.post(
                        url = cls.ANILIST_API_URL,
                        json = {
                            'query': cls.ANILIST_QUERY,
                            'variables': {
                                'page': page,
                                # 放送開始日の登録はサービスごとに数日ずれることがあるため、Bangumi より広い範囲を取得する
                                'start': int((season.start_date - timedelta(days=season.EARLY_START_DAYS * 2)).strftime('%Y%m%d')),
                                'end': int((season.end_date + timedelta(days=1)).strftime('%Y%m%d')),
                            },
                        },
                        timeout = cls.TIMEOUT_SECONDS,
                    )
                    response.raise_for_status()
                    page_data = response.json()['data']['Page']
                    media_list.extend(page_data['media'])
                    if page_data['pageInfo']['hasNextPage'] is not True:
                        break
        # 想定した構造ではない応答も、接続エラーと同じく取得の失敗として扱う
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as ex:
            logging.warning(f'[SeasonalAnimeClient][fetchTrailers] Failed to fetch trailers. [season: {season}]', exc_info=ex)
            if cached is not None:
                return cached[1]
            if isinstance(ex, httpx.HTTPError):
                raise
            raise httpx.DecodingError('Invalid response from AniList') from ex

        trailers = cls._matchTrailers(animes, media_list)
        cls._trailer_cache[season] = (time.monotonic(), trailers)
        return trailers
