import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest import mock

from app import schemas
from app.constants import JST
from app.routers import MaintenanceRouter
from app.routers.MaintenanceRouter import (
    FindBackedUpRecordingsToCleanup,
    RecordingBackupsRunAPI,
)


def CreateConfig(*target_names: str, disabled: tuple[str, ...] = ()) -> Any:
    """ 指定した名前のバックアップ先を持つ設定の代用品を作る (disabled に含めた名前は無効) """

    targets = [SimpleNamespace(name=name, enabled=name not in disabled) for name in target_names]
    return SimpleNamespace(backup=SimpleNamespace(targets=targets, cleanup_older_than_days=90))


def CreateRecordedProgram(video_id: int, file_hash: str, file_size: int = 1000) -> Any:
    """ FindBackedUpRecordingsToCleanup() が参照する属性だけを持つ録画番組の代用品を作る """

    return SimpleNamespace(
        id = video_id,
        title = f'番組 {video_id}',
        recorded_video = SimpleNamespace(file_hash=file_hash, file_size=file_size, file_path=f'/rec/{video_id}.ts'),
    )


def PatchDatabase(completed_backups: list[tuple[str, str]], old_recorded_programs: list[Any]) -> Any:
    """
    RecordingBackup / RecordedProgram の取得結果を差し替える。

    Args:
        completed_backups (list[tuple[str, str]]): アップロードが完了した (バックアップ先の名前, ファイルハッシュ) の一覧
        old_recorded_programs (list[Any]): 放送開始から一定日数以上経った録画番組の一覧
    """

    async def ValuesList(*_args: Any) -> list[tuple[str, str]]:
        return completed_backups

    async def OrderBy(*_args: Any) -> list[Any]:
        return old_recorded_programs

    backup_query = mock.Mock(values_list=ValuesList)
    program_query = mock.Mock()
    program_query.select_related.return_value.order_by = OrderBy
    return mock.patch.multiple(
        MaintenanceRouter,
        RecordingBackup = mock.Mock(filter=mock.Mock(return_value=backup_query)),
        RecordedProgram = mock.Mock(filter=mock.Mock(return_value=program_query)),
    )


class FindBackedUpRecordingsToCleanupTest(unittest.IsolatedAsyncioTestCase):
    """ 削除できるバックアップ済みの録画番組の判定を検証する。 """

    async def test_only_recordings_backed_up_to_all_enabled_targets(self) -> None:
        # 有効なすべてのバックアップ先 (nas / r2) へのアップロードが完了したものだけが対象になる
        programs = [CreateRecordedProgram(1, 'a'), CreateRecordedProgram(2, 'b'), CreateRecordedProgram(3, 'c')]
        completed = [('nas', 'a'), ('r2', 'a'), ('nas', 'b')]  # b は r2 へ未完了、c はどこにもない
        with PatchDatabase(completed, programs), \
             mock.patch.object(MaintenanceRouter, 'Config', return_value=CreateConfig('nas', 'r2', 'old', disabled=('old',))):
            result = await FindBackedUpRecordingsToCleanup()
        self.assertEqual([program.id for program in result], [1])

    async def test_cleanup_age_comes_from_config(self) -> None:
        # 放送からの経過日数は config.yaml の backup.cleanup_older_than_days から読む
        config = CreateConfig('nas')
        config.backup.cleanup_older_than_days = 30
        with PatchDatabase([('nas', 'a')], [CreateRecordedProgram(1, 'a')]), \
             mock.patch.object(MaintenanceRouter, 'Config', return_value=config):
            await FindBackedUpRecordingsToCleanup()
            threshold = MaintenanceRouter.RecordedProgram.filter.call_args.kwargs['start_time__lt']  # type: ignore[attr-defined]
        elapsed = datetime.now(tz=JST) - threshold
        self.assertAlmostEqual(elapsed.total_seconds(), timedelta(days=30).total_seconds(), delta=60)

    async def test_no_enabled_targets_means_nothing_to_delete(self) -> None:
        # 有効なバックアップ先がない場合は、何も削除しない
        with PatchDatabase([('nas', 'a')], [CreateRecordedProgram(1, 'a')]), \
             mock.patch.object(MaintenanceRouter, 'Config', return_value=CreateConfig('nas', disabled=('nas',))):
            self.assertEqual(await FindBackedUpRecordingsToCleanup(), [])


class RecordingBackupsRunAPITest(unittest.IsolatedAsyncioTestCase):
    """ 「今すぐバックアップ」で、承認されかつ条件を満たす録画番組だけが削除されることを検証する。 """

    async def test_deletes_only_confirmed_candidates(self) -> None:
        candidates = [CreateRecordedProgram(1, 'a', 100), CreateRecordedProgram(2, 'b', 200)]
        backup_task = mock.Mock(is_running=False)
        delete_api = mock.AsyncMock()
        reset_query = mock.Mock(update=mock.AsyncMock(return_value=0))
        with mock.patch.object(MaintenanceRouter, 'Config', return_value=CreateConfig('nas')), \
             mock.patch.object(MaintenanceRouter, 'FindBackedUpRecordingsToCleanup', mock.AsyncMock(return_value=candidates)), \
             mock.patch.object(MaintenanceRouter.RecordingBackupTask, 'getInstance', return_value=backup_task), \
             mock.patch.object(MaintenanceRouter, 'VideoDeleteAPI', delete_api), \
             mock.patch.object(MaintenanceRouter.RecordingBackup, 'filter', return_value=reset_query):
            # 2 は承認されていないので削除しない / 99 は条件を満たさないので削除しない
            result = await RecordingBackupsRunAPI(
                current_user = mock.Mock(),
                run_request = schemas.RecordingBackupRunRequest(delete_video_ids=[1, 99]),
            )
        self.assertEqual(result.deleted_count, 1)
        self.assertEqual(result.deleted_file_size, 100)
        self.assertEqual(result.skipped_count, 1)
        self.assertEqual([call.kwargs['recorded_program'].id for call in delete_api.await_args_list], [1])
        backup_task.requestRun.assert_called_once()

    async def test_without_delete_ids_nothing_is_deleted(self) -> None:
        # 削除の承認がない場合は、バックアップを開始するだけで何も削除しない
        backup_task = mock.Mock(is_running=True)
        delete_api = mock.AsyncMock()
        reset_query = mock.Mock(update=mock.AsyncMock(return_value=0))
        with mock.patch.object(MaintenanceRouter, 'Config', return_value=CreateConfig('nas')), \
             mock.patch.object(MaintenanceRouter.RecordingBackupTask, 'getInstance', return_value=backup_task), \
             mock.patch.object(MaintenanceRouter, 'VideoDeleteAPI', delete_api), \
             mock.patch.object(MaintenanceRouter.RecordingBackup, 'filter', return_value=reset_query):
            result = await RecordingBackupsRunAPI(current_user=mock.Mock(), run_request=None)
        self.assertEqual(result.deleted_count, 0)
        delete_api.assert_not_awaited()
        backup_task.requestRun.assert_called_once()


if __name__ == '__main__':
    unittest.main()
