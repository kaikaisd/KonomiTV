import asyncio
import unittest
from unittest import mock

from app.backup.RecordingBackupTask import RecordingBackupTask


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
