import json
import unittest
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest import mock

import httpx
from fastapi import HTTPException
from tortoise import Tortoise

from app import schemas
from app.constants import DATABASE_CONFIG, JST
from app.models.Channel import Channel
from app.models.MirakurunRecordingRule import MirakurunRecordingRule
from app.models.MirakurunReservation import MirakurunReservation
from app.models.Program import Program
from app.models.ReservationConditionArchive import ReservationConditionArchive
from app.models.SeasonalAnimeRule import SeasonalAnimeRule
from app.recording.MirakurunRuleMatchTask import MirakurunRuleMatchTask
from app.routers import AnimeSeasonsRouter, ReservationConditionsRouter
from app.utils import SeasonalAnimeClient as SeasonalAnimeClientModule
from app.utils.AnimeSeason import AnimeSeason
from app.utils.SeasonalAnimeClient import SeasonalAnimeClient


def CreateSubject(subject_id: int, name: str, **kwargs: Any) -> dict[str, Any]:
    """ Bangumi API が返す条目の代用品を作る """

    return {
        'id': subject_id, 'name': name, 'name_cn': '', 'platform': 'TV', 'date': '2027-01-08', 'eps': 12,
        'summary': '紹介文\r\n2 行目', 'images': {'large': f'https://example.com/{subject_id}.jpg'}, **kwargs,
    }


class AnimeSeasonTest(unittest.TestCase):
    """ 放送シーズンの期間の計算を検証する。 """

    def test_period_and_tag(self) -> None:
        winter = AnimeSeason(2027, 'Winter')
        self.assertEqual((winter.start_date, winter.end_date), (date(2027, 1, 1), date(2027, 3, 31)))
        self.assertEqual(winter.tag, '2027年冬アニメ')
        # 秋シーズンの終わりは年をまたがない
        self.assertEqual(AnimeSeason(2026, 'Autumn').end_date, date(2026, 12, 31))

    def test_is_ended(self) -> None:
        season = AnimeSeason(2027, 'Winter')
        self.assertFalse(season.isEnded(date(2027, 3, 31)))
        self.assertTrue(season.isEnded(date(2027, 4, 1)))


class SeasonalAnimeClientTest(unittest.IsolatedAsyncioTestCase):
    """ Bangumi API の応答の変換とキャッシュを、通信を差し替えて検証する。 """

    def setUp(self) -> None:
        SeasonalAnimeClient._season_cache.clear()
        SeasonalAnimeClient._cast_cache.clear()
        SeasonalAnimeClient._trailer_cache.clear()
        self.requests: list[httpx.Request] = []

    async def test_fetch_trailers(self) -> None:
        """ 作品名の表記が異なっていても照合でき、どの作品か判断できない PV は採用しない """

        titles = ['星屑の図書館 第2期', '夜明けの航路！', '同名作品 第1期', '同名作品 第2期', 'PVなし', '別サイト', '不正ID']
        media = [
            ('星屑の図書館 Season 2', 'AAAAAAAAAAA', 'youtube'), ('夜明けの航路', 'BBBBBBBBBBB', 'youtube'),
            ('同名作品', 'CCCCCCCCCCC', 'youtube'), ('別サイト', 'DDDDDDDDDDD', 'dailymotion'), ('不正ID', '../evil', 'youtube'),
        ]

        def Handle(request: httpx.Request) -> httpx.Response:
            if request.url.host == 'api.bgm.tv':
                return httpx.Response(200, json={
                    'total': len(titles), 'data': [{'id': i, 'name': title} for i, title in enumerate(titles, 1)]})
            # 2 ページに分かれていても、すべてのページを取得する
            page = json.loads(request.content)['variables']['page']
            items = [
                {'title': {'native': title}, 'trailer': {'id': video_id, 'site': site}} for title, video_id, site in media
            ] + [{'title': {'native': 'PVなし'}, 'trailer': None}, {'title': {'native': None}, 'trailer': None}]
            return httpx.Response(200, json={'data': {'Page': {
                'pageInfo': {'hasNextPage': page == 1}, 'media': items[:1] if page == 1 else items[1:]}}})

        with self.patch_transport(Handle):
            trailers = await SeasonalAnimeClient.fetchTrailers(AnimeSeason(2027, 'Winter'))
        self.assertEqual(
            {trailer.bangumi_subject_id: trailer.youtube_video_id for trailer in trailers},
            {1: 'AAAAAAAAAAA', 2: 'BBBBBBBBBBB'},
        )

    async def test_fetch_trailers_failure(self) -> None:
        """ AniList が想定外の応答を返した場合は、取得の失敗として扱う """

        with self.patch_transport(lambda _: httpx.Response(200, json={'data': None})):
            with self.assertRaises(httpx.HTTPError):
                await SeasonalAnimeClient.fetchTrailers(AnimeSeason(2027, 'Winter'))

    def patch_transport(self, handler: Any) -> Any:
        """ HTTPX_CLIENT を、指定した関数が応答を返すクライアントに差し替える """

        def Handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return handler(request)
        return mock.patch.object(
            SeasonalAnimeClientModule, 'HTTPX_CLIENT',
            lambda: httpx.AsyncClient(transport=httpx.MockTransport(Handle)),
        )

    def test_build_keyword(self) -> None:
        for title, expected in {
            '作品名 第2期': '作品名',
            '作品名 第二期': '作品名',
            '作品名 Season 2': '作品名',
            '作品名 2nd Season': '作品名',
            '作品名 The Final Season': '作品名',
            '作品名 第2クール': '作品名',
            'ＡＢＣ物語': 'ABC物語',
            '作品名Ⅲ ～副題～': '作品名',
            '作品名～副題～ 3rd Season': '作品名',
            '作品名 II': '作品名',
            # 先頭にある波線は副題ではない
            '～作品名～物語': '～作品名～物語',
            '86―エイティシックス―': '86―エイティシックス―',
            # キーワードが短くなりすぎる場合は元の作品名を使う
            'A 第2期': 'A 第2期',
        }.items():
            with self.subTest(title=title):
                self.assertEqual(SeasonalAnimeClient.buildKeyword(title), expected)

    async def test_fetch_season_pages_filters_and_caches(self) -> None:
        subjects = [
            CreateSubject(1, '作品A'),
            CreateSubject(2, '劇場版', platform='剧场版'),
            CreateSubject(3, '中国作品', meta_tags=['TV', '中国']),
            CreateSubject(4, '作品B', eps=0, date=None, images=None, summary=None),
        ]

        def Handle(request: httpx.Request) -> httpx.Response:
            # 1 ページにつき 2 件ずつ返す
            offset = int(request.url.params['offset'])
            return httpx.Response(200, json={'total': 4, 'data': subjects[offset:offset + 2]})
        with self.patch_transport(Handle):
            animes = await SeasonalAnimeClient.fetchSeason(AnimeSeason(2027, 'Winter'))
            await SeasonalAnimeClient.fetchSeason(AnimeSeason(2027, 'Winter'))

        self.assertEqual([anime.bangumi_subject_id for anime in animes], [1, 4])
        self.assertEqual(animes[0].introduction, '紹介文\n2 行目')
        self.assertEqual(animes[0].image_url, 'https://example.com/1.jpg')
        self.assertIsNone(animes[1].image_url)
        self.assertIsNone(animes[1].episode_count)
        self.assertIsNone(animes[1].air_date)
        # 2 回目はキャッシュから返すため、リクエストは 2 ページ分だけになる
        self.assertEqual(len(self.requests), 2)
        self.assertIn(b'>=2026-12-25', self.requests[0].content)
        self.assertIn(b'<=2027-03-24', self.requests[0].content)

    async def test_fetch_season_failure(self) -> None:
        season = AnimeSeason(2027, 'Winter')
        with self.patch_transport(lambda _: httpx.Response(500)):
            with self.assertRaises(httpx.HTTPError):
                await SeasonalAnimeClient.fetchSeason(season)
            # 期限切れのキャッシュがあれば、エラーにせずそれを返す
            SeasonalAnimeClient._season_cache[season] = (-10.0 ** 9, [])
            self.assertEqual(await SeasonalAnimeClient.fetchSeason(season), [])

    async def test_fetch_casts(self) -> None:
        characters = [
            {'name': '脇役', 'relation': '配角', 'actors': [{'name': '声優B'}]},
            {'name': '未発表', 'relation': '主角', 'actors': []},
            {'name': '主人公', 'relation': '主角', 'actors': [{'name': '声優A'}]},
        ]
        with self.patch_transport(lambda _: httpx.Response(200, json=characters)):
            casts = await SeasonalAnimeClient.fetchCasts(1)
        self.assertEqual([(cast.character_name, cast.voice_actor_names) for cast in casts], [('主人公', ['声優A']), ('脇役', ['声優B'])])


class SeasonalAnimeRuleTest(unittest.IsolatedAsyncioTestCase):
    """ シーズンアニメからのルールの作成と、シーズン終了後の自動アーカイブを、インメモリ DB で検証する。 """

    async def asyncSetUp(self) -> None:
        await Tortoise.init(config={**DATABASE_CONFIG, 'connections': {'default': 'sqlite://:memory:'}})
        await Tortoise.generate_schemas()
        config = SimpleNamespace(general=SimpleNamespace(backend='Mirakurun'))
        animes = [
            schemas.SeasonalAnime(
                bangumi_subject_id=i, title=f'作品{i}', image_url=None, introduction='', air_date=None, episode_count=None, keyword=f'作品{i}')
            for i in (1, 2)
        ]
        self.patches = [
            mock.patch.object(AnimeSeasonsRouter, 'Config', return_value=config),
            mock.patch.object(ReservationConditionsRouter, 'Config', return_value=config),
            mock.patch.object(SeasonalAnimeClient, 'fetchSeason', new=mock.AsyncMock(return_value=animes)),
            mock.patch.object(MirakurunRuleMatchTask, 'runNow', new=mock.AsyncMock()),
            # デバッグログの出力可否の判定にはサーバー設定の読み込みが必要なため、出力しないようにする
            mock.patch('app.recording.MirakurunRuleMatchTask.logging.debug'),
        ]
        for patch in self.patches:
            patch.start()
        self.now = datetime.now(JST)
        self.channel = await Channel.create(
            id='NID4-SID101', display_channel_id='bs101', network_id=4, service_id=101, transport_stream_id=1, remocon_id=1,
            channel_number='101', type='BS', name='テスト', is_subchannel=False, is_radiochannel=False, is_watchable=True,
        )
        # 番組表が取得済みであることを示す、ルールとは無関係な番組
        await self.create_program('ニュース', days=5)
        self.gr_channel = await Channel.create(
            id='NID1-SID201', display_channel_id='gr091', network_id=1, service_id=201, transport_stream_id=1, remocon_id=9,
            channel_number='091', type='GR', name='地上波テスト', is_subchannel=False, is_radiochannel=False, is_watchable=True,
        )

    async def asyncTearDown(self) -> None:
        for patch in self.patches:
            patch.stop()
        await Tortoise.close_connections()

    async def create_program(
        self, title: str, days: int, middle: str = '国内アニメ', channel: Channel | None = None) -> Program:
        """ 指定した日数後に始まるアニメの番組を作成する """

        channel = channel or self.channel

        event_id = await Program.all().count() + 1
        start_time = self.now + timedelta(days=days)
        return await Program.create(
            id=f'{channel.id}-EID{event_id}', channel=channel, network_id=channel.network_id, service_id=channel.service_id, event_id=event_id,
            title=title, description='', detail={}, start_time=start_time, end_time=start_time + timedelta(minutes=30),
            duration=1800, is_free=True, genres=[{'major': 'アニメ・特撮', 'middle': middle}],
            video_type=None, video_codec=None, video_resolution=None, primary_audio_type='2/0モード(ステレオ)',
            primary_audio_language='日本語', primary_audio_sampling_rate='48kHz',
        )

    async def register(
        self, *ids: int, season: AnimeSeason | None = None, channel_type: Any = 'Auto') -> schemas.SeasonalAnimes:
        """ 指定した作品のルールを作成する """

        return await AnimeSeasonsRouter.SeasonalAnimeRulesRegisterAPI(
            season = season or AnimeSeason(2099, 'Winter'),
            register_request = schemas.SeasonalAnimeRulesRegisterRequest(
                animes = [schemas.SeasonalAnimeRuleRegisterItem(bangumi_subject_id=i, keyword=f'作品{i}', channel_type=channel_type) for i in ids],
                record_settings = schemas.RecordSettings(),
            ),
        )

    async def end_season(self) -> None:
        """ 作成済みのルールの放送シーズンを、既に終了したシーズンに変更する """

        await SeasonalAnimeRule.all().update(season_year=2020)

    async def test_register_creates_rules_once(self) -> None:
        result = await self.register(1)
        self.assertEqual([anime.reservation_condition_id is not None for anime in result.animes], [True, False])
        # 既に作成済みの作品を含めても、重複して作成されない
        await self.register(1, 2)
        self.assertEqual(await MirakurunRecordingRule.all().count(), 2)
        conditions = await ReservationConditionsRouter.ReservationConditionsAPI(edcb=None)
        seasonal_anime = conditions.reservation_conditions[0].seasonal_anime
        assert seasonal_anime is not None
        self.assertEqual(seasonal_anime.tag, '2099年冬アニメ')

    async def test_register_rejects_ended_season_and_unknown_anime(self) -> None:
        for kwargs in ({'season': AnimeSeason(2020, 'Winter')}, {}):
            with self.assertRaises(HTTPException) as context:
                await self.register(1 if kwargs else 999, **kwargs)
            self.assertEqual(context.exception.status_code, 422)
        self.assertEqual(await MirakurunRecordingRule.all().count(), 0)

    async def test_deleting_rule_allows_rebooking(self) -> None:
        result = await self.register(1)
        rule_id = result.animes[0].reservation_condition_id
        assert rule_id is not None
        await ReservationConditionsRouter.DeleteReservationConditionAPI(reservation_condition_id=rule_id, edcb=None)
        self.assertEqual(await SeasonalAnimeRule.all().count(), 0)

    async def test_registered_rule_matches_anime_program(self) -> None:
        await self.register(1)
        await self.create_program('作品1 #1', days=1)
        await MirakurunRuleMatchTask._processAllRules()
        self.assertEqual(await MirakurunReservation.all().count(), 1)

    async def get_recorded_channels(self) -> set[int]:
        """ ルールを処理した後に、録画予約が生成されたチャンネルのサービス ID を取得する """

        await MirakurunRuleMatchTask._processAllRules()
        return {reservation.service_id for reservation in await MirakurunReservation.all()}

    async def test_first_broadcast_channel_is_selected(self) -> None:
        """ 複数のチャンネルで放送される場合、最初に放送されるチャンネルだけを録画する """

        await self.create_program('作品1 #1', days=2, channel=self.gr_channel)
        await self.create_program('作品1 #1', days=1)
        await self.register(1)
        self.assertEqual(await self.get_recorded_channels(), {101})
        self.assertFalse((await SeasonalAnimeRule.all().get()).is_channel_selection_pending)
        # 決まったチャンネルは、後から他のチャンネルで先に放送されても変わらない
        await self.create_program('作品1 #2', days=0, channel=self.gr_channel)
        self.assertEqual(await self.get_recorded_channels(), {101})

    async def test_first_episode_takes_priority(self) -> None:
        """ 途中の話数が先に放送される場合でも、第 1 話が放送されるチャンネルを選ぶ """

        await self.create_program('作品1 #5', days=1)
        await self.create_program('作品1 第1話', days=3, channel=self.gr_channel)
        await self.register(1)
        self.assertEqual(await self.get_recorded_channels(), {201})

    async def test_channel_type(self) -> None:
        for channel_type, expected in (('GR', {201}), ('BS', {101}), ('All', {101, 201})):
            with self.subTest(channel_type=channel_type):
                await MirakurunReservation.all().delete()
                await MirakurunRecordingRule.all().delete()
                await Program.filter(title__startswith='作品').delete()
                await self.create_program('作品1 #1', days=1)
                await self.create_program('作品1 #1', days=2, channel=self.gr_channel)
                await self.register(1, channel_type=channel_type)
                self.assertEqual(await self.get_recorded_channels(), expected)
        # 受信できない放送種別を選んだ場合は、全チャンネルを録画するルールを作らずにエラーにする
        with self.assertRaises(HTTPException) as context:
            await self.register(2, channel_type='CS')
        self.assertEqual(context.exception.status_code, 422)

    async def test_channel_is_selected_when_program_appears(self) -> None:
        """ 番組表にまだ放送が載っていない場合は、載った時点でチャンネルを決める """

        await self.register(1)
        self.assertEqual(await self.get_recorded_channels(), set())
        self.assertTrue((await SeasonalAnimeRule.all().get()).is_channel_selection_pending)
        await self.create_program('作品1 #1', days=6, channel=self.gr_channel)
        self.assertEqual(await self.get_recorded_channels(), {201})

    async def test_rerun_before_air_date_is_ignored(self) -> None:
        """ 放送開始日より前の再放送は、最初の放送とみなさない """

        await self.register(1)
        await SeasonalAnimeRule.all().update(air_date=(self.now + timedelta(days=10)).date())
        await self.create_program('作品1 #1', days=1)
        await self.create_program('作品1 #12', days=8)
        self.assertEqual(await self.get_recorded_channels(), set())
        await self.create_program('作品1 #13', days=10, channel=self.gr_channel)
        self.assertEqual(await self.get_recorded_channels(), {201})

    async def test_changing_channels_cancels_selection(self) -> None:
        """ ユーザーがチャンネルを変更した場合だけ、自動選択を取りやめる """

        await self.register(1)
        rule = await MirakurunRecordingRule.all().get()
        condition = rule.getProgramSearchCondition()
        condition.keyword = '変更後'
        for service_ranges, expected in ((condition.service_ranges, True), (None, False)):
            condition.service_ranges = service_ranges
            await ReservationConditionsRouter.UpdateReservationConditionAPI(
                reservation_condition_id = rule.id,
                reserve_condition_update_request = schemas.ReservationConditionUpdateRequest(
                    program_search_condition = condition, record_settings = schemas.RecordSettings()),
                edcb = None,
            )
            self.assertEqual((await SeasonalAnimeRule.all().get()).is_channel_selection_pending, expected)

    async def test_broadcasts_api(self) -> None:
        await self.create_program('作品1 #2', days=3)
        await self.create_program('作品1 #1', days=2)
        await self.create_program('作品1 #1', days=1, channel=self.gr_channel)
        result = await AnimeSeasonsRouter.SeasonalAnimeBroadcastsAPI(
            season = AnimeSeason(2099, 'Winter'),
            search_request = schemas.SeasonalAnimeBroadcastsSearchRequest(bangumi_subject_id=1, keyword='作品1'),
        )
        self.assertEqual(
            [(item.channel_type, item.channel_name, item.program_title, item.is_first_episode) for item in result.broadcasts],
            [('GR', '地上波テスト', '作品1 #1', True), ('BS', 'テスト', '作品1 #1', True)],
        )

    async def test_ended_season_is_archived(self) -> None:
        await self.register(1)
        await MirakurunRuleMatchTask._archiveEndedSeasonalRules()
        # 放送中のシーズンのルールはアーカイブされない
        self.assertEqual(await ReservationConditionArchive.all().count(), 0)
        await self.end_season()
        await MirakurunRuleMatchTask._archiveEndedSeasonalRules()
        condition = (await ReservationConditionsRouter.ReservationConditionsAPI(edcb=None)).reservation_conditions[0]
        self.assertTrue(condition.is_archived)
        self.assertFalse(condition.program_search_condition.is_enabled)

    async def test_ongoing_anime_is_not_archived(self) -> None:
        """ シーズンが終わっていても、番組表に続きの放送があるルールは有効なまま残す """

        await self.register(1)
        await self.end_season()
        program = await self.create_program('作品1 #13', days=2)
        await MirakurunRuleMatchTask._archiveEndedSeasonalRules()
        self.assertEqual(await ReservationConditionArchive.all().count(), 0)
        await program.delete()
        await MirakurunRuleMatchTask._archiveEndedSeasonalRules()
        self.assertEqual(await ReservationConditionArchive.all().count(), 1)

    async def test_not_archived_without_program_guide(self) -> None:
        """ 番組表を取得できていない間は、放送が終わったとはみなさない """

        await self.register(1)
        await self.end_season()
        await Program.all().delete()
        await MirakurunRuleMatchTask._archiveEndedSeasonalRules()
        self.assertEqual(await ReservationConditionArchive.all().count(), 0)

    async def test_reenabled_rule_is_not_archived_again(self) -> None:
        await self.register(1)
        await self.end_season()
        await MirakurunRuleMatchTask._archiveEndedSeasonalRules()
        rule = await MirakurunRecordingRule.all().get()
        await ReservationConditionsRouter.UpdateReservationConditionAPI(
            reservation_condition_id = rule.id,
            reserve_condition_update_request = schemas.ReservationConditionUpdateRequest(
                program_search_condition = schemas.ProgramSearchCondition(is_enabled=True, keyword='作品1'),
                record_settings = schemas.RecordSettings(),
            ),
            edcb = None,
        )
        await MirakurunRuleMatchTask._archiveEndedSeasonalRules()
        self.assertEqual(await ReservationConditionArchive.all().count(), 0)

    async def test_archive_all_disabled_rules(self) -> None:
        """ 一括アーカイブでは、無効なルールだけがアーカイブされる """

        for is_enabled in (True, False, False):
            rule = MirakurunRecordingRule()
            rule.setProgramSearchCondition(schemas.ProgramSearchCondition(is_enabled=is_enabled, keyword='テスト'))
            await rule.save()
        result = await ReservationConditionsRouter.ReservationConditionsArchiveDisabledAPI(edcb=None)
        self.assertEqual([condition.is_archived for condition in result.reservation_conditions], [False, True, True])
        self.assertEqual(await ReservationConditionArchive.all().count(), 2)

    def test_empty_middle_genre_matches_all(self) -> None:
        """ ルール編集ダイアログが保存する中分類が空のジャンルが、すべての中分類に一致する """

        program = {'title': '作品', 'genres': [{'major': 'アニメ・特撮', 'middle': '国内アニメ'}]}
        for major, expected in (('アニメ・特撮', True), ('ドラマ', False)):
            condition = schemas.ProgramSearchCondition(genre_ranges=[{'major': major, 'middle': ''}])
            self.assertEqual(MirakurunRuleMatchTask._matchesCondition(program, condition), expected)


if __name__ == '__main__':
    unittest.main()
