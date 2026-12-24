import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest import mock

from fastapi import HTTPException
from tortoise import Tortoise

from app import schemas
from app.constants import DATABASE_CONFIG, JST
from app.models.MirakurunRecordingRule import MirakurunRecordingRule
from app.models.MirakurunReservation import MirakurunReservation
from app.models.ReservationConditionArchive import ReservationConditionArchive
from app.routers import ReservationConditionsRouter


def CreateConfig(backend: str = 'Mirakurun') -> Any:
    """ ReservationConditionsRouter が参照する設定の代用品を作る """

    return SimpleNamespace(general=SimpleNamespace(backend=backend))


async def CreateRule(is_enabled: bool) -> MirakurunRecordingRule:
    """ 指定した有効状態の録画ルールを DB に作成する """

    rule = MirakurunRecordingRule()
    rule.setProgramSearchCondition(schemas.ProgramSearchCondition(is_enabled=is_enabled, keyword='テスト'))
    rule.setRecordSettings(schemas.RecordSettings())
    await rule.save()
    return rule


async def CreateReservation(comment: str, status: str = 'Pending') -> MirakurunReservation:
    """ 指定したコメントの予約を DB に作成する """

    now = datetime.now(JST)
    return await MirakurunReservation.create(
        network_id = 4, service_id = 101, title = '番組', comment = comment, status = status,
        start_time = now + timedelta(hours=1), end_time = now + timedelta(hours=2),
    )


class MirakurunReservationRuleIdTest(unittest.TestCase):
    """ 予約のコメントから生成元のルール ID を取り出す処理を検証する。 """

    def test_parse_rule_id(self) -> None:
        self.assertEqual(MirakurunReservation(comment='自動予約ルール ID:12 / メモ').getRecordingRuleId(), 12)
        self.assertEqual(MirakurunReservation(comment='自動予約ルール ID:3').getRecordingRuleId(), 3)
        self.assertIsNone(MirakurunReservation(comment='手動予約').getRecordingRuleId())
        self.assertIsNone(MirakurunReservation(comment='').getRecordingRuleId())


class ReservationConditionArchiveTest(unittest.IsolatedAsyncioTestCase):
    """ Mirakurun バックエンドでのキーワード自動予約条件のアーカイブと予約数の集計を、インメモリ DB で検証する。 """

    async def asyncSetUp(self) -> None:
        config = {**DATABASE_CONFIG, 'connections': {'default': 'sqlite://:memory:'}}
        await Tortoise.init(config=config)
        await Tortoise.generate_schemas()
        self.config_patch = mock.patch.object(ReservationConditionsRouter, 'Config', return_value=CreateConfig())
        self.config_patch.start()

    async def asyncTearDown(self) -> None:
        self.config_patch.stop()
        await Tortoise.close_connections()

    async def test_reservation_count_does_not_mix_rule_ids(self) -> None:
        """ ID:1 のルールの予約数に ID:12 のルールの予約が混ざらない """

        rule_1 = await CreateRule(is_enabled=True)
        for _ in range(11):
            await CreateRule(is_enabled=True)
        await CreateReservation(f'自動予約ルール ID:{rule_1.id}')
        await CreateReservation('自動予約ルール ID:12 / メモ')
        await CreateReservation('自動予約ルール ID:12', status='Recording')
        await CreateReservation(f'自動予約ルール ID:{rule_1.id}', status='Cancelled')

        result = await ReservationConditionsRouter.ReservationConditionsAPI(edcb=None)
        counts = {condition.id: condition.reservation_count for condition in result.reservation_conditions}
        self.assertEqual(counts[rule_1.id], 1)
        self.assertEqual(counts[12], 2)

    async def test_archive_requires_disabled_rule(self) -> None:
        """ 有効なルールはアーカイブできない """

        rule = await CreateRule(is_enabled=True)
        with self.assertRaises(HTTPException) as context:
            await ReservationConditionsRouter.ReservationConditionArchiveAPI(reservation_condition_id=rule.id, edcb=None)
        self.assertEqual(context.exception.status_code, 422)
        self.assertFalse(await ReservationConditionArchive.exists(reservation_condition_id=rule.id))

    async def test_archive_and_unarchive(self) -> None:
        """ 無効なルールをアーカイブ・アーカイブ解除でき、一覧に状態が反映される """

        rule = await CreateRule(is_enabled=False)
        archived = await ReservationConditionsRouter.ReservationConditionArchiveAPI(reservation_condition_id=rule.id, edcb=None)
        self.assertTrue(archived.is_archived)
        result = await ReservationConditionsRouter.ReservationConditionsAPI(edcb=None)
        self.assertTrue(result.reservation_conditions[0].is_archived)

        unarchived = await ReservationConditionsRouter.ReservationConditionUnarchiveAPI(reservation_condition_id=rule.id, edcb=None)
        self.assertFalse(unarchived.is_archived)
        self.assertFalse(await ReservationConditionArchive.exists(reservation_condition_id=rule.id))

    async def test_enabling_rule_unarchives_it(self) -> None:
        """ アーカイブしたルールを有効にするとアーカイブが解除される """

        rule = await CreateRule(is_enabled=False)
        await ReservationConditionsRouter.ReservationConditionArchiveAPI(reservation_condition_id=rule.id, edcb=None)
        request = schemas.ReservationConditionUpdateRequest(
            program_search_condition = schemas.ProgramSearchCondition(is_enabled=True, keyword='テスト'),
            record_settings = schemas.RecordSettings(),
        )
        with mock.patch('app.recording.MirakurunRuleMatchTask.MirakurunRuleMatchTask.runNow', new=mock.AsyncMock()):
            updated = await ReservationConditionsRouter.UpdateReservationConditionAPI(
                reservation_condition_id=rule.id, reserve_condition_update_request=request, edcb=None,
            )
        self.assertFalse(updated.is_archived)

    async def test_deleted_rule_archive_is_pruned(self) -> None:
        """ ルールを削除するとアーカイブ状態も消え、ID が再利用されてもアーカイブ扱いにならない """

        rule = await CreateRule(is_enabled=False)
        await ReservationConditionsRouter.ReservationConditionArchiveAPI(reservation_condition_id=rule.id, edcb=None)
        await ReservationConditionsRouter.DeleteReservationConditionAPI(reservation_condition_id=rule.id, edcb=None)
        self.assertFalse(await ReservationConditionArchive.exists(reservation_condition_id=rule.id))

        # KonomiTV 以外から削除された場合に残ったアーカイブ状態は、一覧取得時に掃除される
        await ReservationConditionArchive.create(backend='Mirakurun', reservation_condition_id=999)
        await ReservationConditionsRouter.ReservationConditionsAPI(edcb=None)
        self.assertFalse(await ReservationConditionArchive.exists(reservation_condition_id=999))
