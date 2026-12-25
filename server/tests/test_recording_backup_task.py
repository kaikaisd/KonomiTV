import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from app.backup.RecordingBackupTask import RecordingBackupTask
from app.config import ServerSettingsBackupTarget


class RecordingBackupTaskLoopTest(unittest.IsolatedAsyncioTestCase):
    """ RecordingBackupTask の定期実行ループが、「今すぐバックアップ」の要求を取りこぼさないことを検証する。 """

    async def test_request_during_run_triggers_another_run(self) -> None:
        # 1 回目の実行中に requestRun() が呼ばれた場合、実行が終わった直後にもう一度実行されることを確認する
        task = RecordingBackupTask()
        run_count = 0
        first_run_started = asyncio.Event()
        release_first_run = asyncio.Event()
        second_run_started = asyncio.Event()

        async def FakeRunOnce() -> None:
            nonlocal run_count
            run_count += 1
            if run_count == 1:
                first_run_started.set()
                await release_first_run.wait()
            elif run_count == 2:
                second_run_started.set()

        # 定期実行の間隔は config.yaml から読むため、テストでは既定値 (10 分) を返す設定に差し替える
        fake_config = mock.Mock()
        fake_config.backup.check_interval_minutes = 10
        with mock.patch.object(task, 'runOnce', FakeRunOnce), \
             mock.patch('app.backup.RecordingBackupTask.Config', return_value=fake_config):
            # 起動直後の待機も requestRun() で打ち切られる
            loop_task = asyncio.create_task(task._RecordingBackupTask__loop())  # type: ignore[attr-defined]
            task.requestRun()
            await asyncio.wait_for(first_run_started.wait(), timeout=5)
            # 1 回目の実行中に要求する
            task.requestRun()
            release_first_run.set()
            # 定期実行の間隔 (既定 10 分) を待たずに 2 回目が実行される
            await asyncio.wait_for(second_run_started.wait(), timeout=5)
            loop_task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await loop_task
        self.assertEqual(run_count, 2)


if __name__ == '__main__':
    unittest.main()


class RecordingBackupSchedulingTest(unittest.IsolatedAsyncioTestCase):
    """ バックアップ先ごとの並行処理・同時アップロード数・録画中の待機を、DB とアップロードを差し替えて検証する。 """

    def CreateConfig(self, *targets: ServerSettingsBackupTarget) -> Any:
        """ 指定したバックアップ先を持つ設定の代用品を作る """

        return SimpleNamespace(backup=SimpleNamespace(targets=list(targets)), video=SimpleNamespace(recorded_folders=[]))

    def CreateTarget(self, name: str, **overrides: Any) -> ServerSettingsBackupTarget:
        """ 設定に不備のないバックアップ先 (コピー先のフォルダ) を作る """

        return ServerSettingsBackupTarget.model_validate({
            'name': name, 'type': 'Folder', 'folder_path': '/mnt/backup', 'pause_while_recording': False, **overrides,
        })

    def PatchDatabase(self, video_count: int) -> Any:
        """ 録画ファイル video_count 件がすべて未バックアップである状態に、DB の取得結果を差し替える """

        videos = [SimpleNamespace(id=index, file_hash=f'hash{index}', file_size=100, file_path=f'/rec/{index}.ts') for index in range(video_count)]

        class FakeQuery:
            """ order_by() / filter() を連ねて await できる、Tortoise ORM のクエリの代用品 """

            def order_by(self, *_args: Any) -> 'FakeQuery':
                return self

            def filter(self, **_kwargs: Any) -> 'FakeQuery':
                return self

            def __await__(self) -> Any:
                async def Result() -> list[Any]:
                    return videos
                return Result().__await__()

        return mock.patch.multiple(
            'app.backup.RecordingBackupTask',
            RecordedVideo = mock.Mock(filter=mock.Mock(return_value=FakeQuery())),
            RecordingBackup = mock.Mock(filter=mock.AsyncMock(return_value=[])),
            RecordingBackupTarget = mock.Mock(get_or_create=mock.AsyncMock(return_value=(SimpleNamespace(first_enabled_at=None), True))),
        )

    async def test_targets_run_in_parallel_and_parallel_uploads_is_respected(self) -> None:
        # 遅いバックアップ先 (slow) のアップロード中も、もう一方 (fast) のアップロードが進み、
        # 1 つのバックアップ先で同時に進むアップロードは parallel_uploads 個までであることを確認する
        task = RecordingBackupTask()
        slow_release = asyncio.Event()
        running: dict[str, int] = {'slow': 0, 'fast': 0}
        max_running: dict[str, int] = {'slow': 0, 'fast': 0}
        finished: dict[str, int] = {'slow': 0, 'fast': 0}

        async def FakeUpload(target: ServerSettingsBackupTarget, recorded_video: Any, backup: Any, limiter: Any = None) -> None:
            running[target.name] += 1
            max_running[target.name] = max(max_running[target.name], running[target.name])
            if target.name == 'slow':
                await slow_release.wait()
            else:
                await asyncio.sleep(0)
            running[target.name] -= 1
            finished[target.name] += 1

        config = self.CreateConfig(self.CreateTarget('slow', parallel_uploads=2), self.CreateTarget('fast', parallel_uploads=3))
        with self.PatchDatabase(video_count=6), \
             mock.patch('app.backup.RecordingBackupTask.Config', return_value=config), \
             mock.patch.object(task, '_RecordingBackupTask__uploadRecordedVideo', FakeUpload):
            run_task = asyncio.create_task(task.runOnce())
            # slow のアップロードが止まっている間に、fast はすべて終わる
            for _ in range(100):
                if finished['fast'] == 6:
                    break
                await asyncio.sleep(0.01)
            self.assertEqual(finished['fast'], 6)
            self.assertEqual(finished['slow'], 0)
            slow_release.set()
            await asyncio.wait_for(run_task, timeout=5)
        self.assertEqual(finished['slow'], 6)
        self.assertEqual(max_running['slow'], 2)
        self.assertEqual(max_running['fast'], 3)

    async def test_waits_while_recording(self) -> None:
        # pause_while_recording が有効な場合、録画中は新しいアップロードを始めず、録画が終わってから始めることを確認する
        task = RecordingBackupTask()
        recording_states = [True, True, False]
        uploaded_after_checks: list[int] = []

        async def FakeActiveRecordings(_config: Any) -> Any:
            is_recording = recording_states.pop(0) if len(recording_states) > 0 else False
            return SimpleNamespace(is_reliable=True, paths={'/rec/now.ts'} if is_recording else set())

        async def FakeUpload(target: Any, recorded_video: Any, backup: Any, limiter: Any = None) -> None:
            uploaded_after_checks.append(3 - len(recording_states))

        config = self.CreateConfig(self.CreateTarget('nas', pause_while_recording=True))
        with self.PatchDatabase(video_count=1), \
             mock.patch('app.backup.RecordingBackupTask.Config', return_value=config), \
             mock.patch('app.backup.RecordingBackupTask.GetActiveRecordingFilePaths', FakeActiveRecordings), \
             mock.patch.object(RecordingBackupTask, 'RECORDING_CHECK_INTERVAL_SECONDS', 0), \
             mock.patch.object(task, '_RecordingBackupTask__uploadRecordedVideo', FakeUpload):
            await asyncio.wait_for(task.runOnce(), timeout=5)
        # 3 回目の確認 (録画が終わった) の後に初めてアップロードされる
        self.assertEqual(uploaded_after_checks, [3])

    async def test_skip_existing_marks_completed_without_upload(self) -> None:
        # バックアップ先に同じサイズのファイルが既にある場合は、アップロードせずにバックアップ済みにすることを確認する
        task = RecordingBackupTask()
        provider = mock.Mock(getRemoteFileSize=mock.AsyncMock(return_value=100), upload=mock.AsyncMock())
        backup = mock.Mock(attempt_count=0, save=mock.AsyncMock())
        with tempfile.TemporaryDirectory() as temp_dir:
            local_path = Path(temp_dir) / 'hoge.ts'
            local_path.write_bytes(b'x' * 100)
            recorded_video = SimpleNamespace(id=1, file_hash='hash', file_size=100, file_path=str(local_path))
            config = self.CreateConfig()
            with mock.patch('app.backup.RecordingBackupTask.Config', return_value=config), \
                 mock.patch('app.backup.RecordingBackupTask.CreateBackupProvider', return_value=provider):
                await task._RecordingBackupTask__uploadRecordedVideo(self.CreateTarget('nas'), recorded_video, backup)  # type: ignore[attr-defined]
                provider.upload.assert_not_called()
                self.assertEqual(backup.status, 'Completed')

                # バックアップ先のファイルのサイズが異なる場合 (途中までしかない場合など) はアップロードする
                provider.getRemoteFileSize.return_value = 50
                await task._RecordingBackupTask__uploadRecordedVideo(self.CreateTarget('nas'), recorded_video, backup)  # type: ignore[attr-defined]
                provider.upload.assert_awaited_once()
