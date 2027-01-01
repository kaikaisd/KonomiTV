import gzip
import os
import tempfile
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

from tortoise import timezone

from app.utils import LogRotation


class LogRotationCleanupTest(unittest.TestCase):
    """CleanupOldArchiveLogs() / CleanupOldEncoderLogs() がアーカイブの圧縮と期限切れ削除を正しく行うことを検証する。"""

    def setUp(self) -> None:
        """
        一時ディレクトリをログディレクトリ・アーカイブディレクトリに見立て、モジュールの参照先を差し替える。
        """

        self.temp_dir = tempfile.TemporaryDirectory()
        self.logs_dir = Path(self.temp_dir.name)
        self.archives_dir = self.logs_dir / 'archives'
        self.archives_dir.mkdir()
        self.server_log_path = self.logs_dir / 'KonomiTV-Server.log'
        self.access_log_path = self.logs_dir / 'KonomiTV-Access.log'
        self.patchers = [
            mock.patch.object(LogRotation, 'LOGS_ARCHIVES_DIR', self.archives_dir),
            mock.patch.object(LogRotation, 'LOGS_DIR', self.logs_dir),
        ]
        for patcher in self.patchers:
            patcher.start()

    def tearDown(self) -> None:
        """
        モジュールの参照先を元に戻し、一時ディレクトリを削除する。
        """

        for patcher in self.patchers:
            patcher.stop()
        self.temp_dir.cleanup()

    def date_key(self, days_ago: int) -> str:
        """
        JST 基準で指定日数前の日付キー (YYYYMMDD) を返す。

        Args:
            days_ago (int): 何日前か。

        Returns:
            str: 日付キー。
        """

        return (timezone.now().date() - timedelta(days=days_ago)).strftime('%Y%m%d')

    def write_archive(self, log_path: Path, days_ago: int, content: str) -> Path:
        """
        指定したログの未圧縮アーカイブを作成する。

        Args:
            log_path (Path): ローテーション元のログファイルのパス。
            days_ago (int): アーカイブの日付が何日前か。
            content (str): アーカイブの内容。

        Returns:
            Path: 作成したアーカイブのパス。
        """

        # LOGS_ARCHIVES_DIR を差し替えているため、一時ディレクトリ配下のパスが返る
        archive_path = LogRotation.GetArchiveFilePath(self.date_key(days_ago), log_path)
        archive_path.write_text(content, encoding='utf-8')
        return archive_path

    def test_compresses_archives_older_than_yesterday_only(self) -> None:
        """前日分は未圧縮のまま残し、それより前の未圧縮アーカイブだけを gzip 圧縮することを検証する。"""

        yesterday = self.write_archive(self.server_log_path, 1, 'yesterday\n')
        older = self.write_archive(self.server_log_path, 3, 'older\n')

        LogRotation.CleanupOldArchiveLogs(30, self.server_log_path)

        self.assertTrue(yesterday.exists())
        self.assertFalse(older.exists())
        compressed = older.with_name(older.name + '.gz')
        self.assertTrue(compressed.exists())
        with gzip.open(compressed, 'rt', encoding='utf-8') as file:
            self.assertEqual(file.read(), 'older\n')

    def test_appends_to_existing_compressed_archive(self) -> None:
        """同じ日付の圧縮済みアーカイブがある場合、gzip メンバーとして追記され内容が連結されることを検証する。"""

        first = self.write_archive(self.server_log_path, 3, 'first\n')
        LogRotation.CleanupOldArchiveLogs(30, self.server_log_path)
        # 起動時のログ分割などで、同じ日付の未圧縮アーカイブが再び作られたケース
        self.write_archive(self.server_log_path, 3, 'second\n')
        LogRotation.CleanupOldArchiveLogs(30, self.server_log_path)

        compressed = first.with_name(first.name + '.gz')
        self.assertFalse(first.exists())
        with gzip.open(compressed, 'rt', encoding='utf-8') as file:
            self.assertEqual(file.read(), 'first\nsecond\n')

    def test_deletes_expired_archives_compressed_or_not(self) -> None:
        """保持日数を超えたアーカイブは、圧縮済みかどうかにかかわらず削除されることを検証する。"""

        expired_plain = self.write_archive(self.server_log_path, 40, 'expired plain\n')
        expired_compressed = self.archives_dir / f'KonomiTV-Server.{self.date_key(35)}.log.gz'
        with gzip.open(expired_compressed, 'wt', encoding='utf-8') as file:
            file.write('expired compressed\n')
        kept = self.write_archive(self.server_log_path, 10, 'kept\n')

        LogRotation.CleanupOldArchiveLogs(30, self.server_log_path)

        self.assertFalse(expired_plain.exists())
        self.assertFalse(expired_compressed.exists())
        self.assertTrue(kept.with_name(kept.name + '.gz').exists())

    def test_only_touches_archives_of_the_given_log(self) -> None:
        """アクセスログのクリーンアップがサーバーログのアーカイブに影響しないことを検証する。"""

        server_archive = self.write_archive(self.server_log_path, 10, 'server\n')
        access_archive = self.write_archive(self.access_log_path, 10, 'access\n')

        LogRotation.CleanupOldArchiveLogs(7, self.access_log_path)

        self.assertTrue(server_archive.exists())
        self.assertFalse(access_archive.exists())
        self.assertFalse(access_archive.with_name(access_archive.name + '.gz').exists())

    def test_no_retention_still_compresses_without_deleting(self) -> None:
        """保持日数が None の場合、削除はせず圧縮だけ行うことを検証する。"""

        old = self.write_archive(self.server_log_path, 400, 'very old\n')

        LogRotation.CleanupOldArchiveLogs(None, self.server_log_path)

        self.assertTrue(old.with_name(old.name + '.gz').exists())

    def test_recovers_interrupted_compression(self) -> None:
        """圧縮の中断で残ったファイルが、壊れた gzip を作り直した上で圧縮されることを検証する。"""

        archive = self.write_archive(self.server_log_path, 3, 'interrupted\n' * 1000)
        working = archive.rename(archive.with_name(archive.name + '.compressing'))
        compressed = archive.with_name(archive.name + '.gz')
        # 末尾の欠けた gzip と、書きかけの一時ファイルが残っている状態を再現する
        compressed.write_bytes(gzip.compress(working.read_bytes())[:-10])
        temporary = archive.with_name(archive.name + '.gz.tmp')
        temporary.write_bytes(b'partial')

        LogRotation.RecoverInterruptedArchiveLogs(30, self.server_log_path)

        self.assertFalse(working.exists())
        self.assertFalse(temporary.exists())
        with gzip.open(compressed, 'rt', encoding='utf-8') as file:
            self.assertEqual(file.read(), 'interrupted\n' * 1000)

    def test_recovery_keeps_valid_compressed_archive(self) -> None:
        """正常な圧縮済みアーカイブがある場合は、その内容を失わずに追記されることを検証する。"""

        archive = self.write_archive(self.server_log_path, 3, 'second\n')
        archive.rename(archive.with_name(archive.name + '.compressing'))
        compressed = archive.with_name(archive.name + '.gz')
        compressed.write_bytes(gzip.compress(b'first\n'))

        LogRotation.RecoverInterruptedArchiveLogs(30, self.server_log_path)

        with gzip.open(compressed, 'rt', encoding='utf-8') as file:
            self.assertEqual(file.read(), 'first\nsecond\n')

    def test_recovery_deletes_expired_and_ignores_other_logs(self) -> None:
        """期限切れの中断ファイルは圧縮せずに削除し、他のログのファイルには触れないことを検証する。"""

        expired = self.write_archive(self.server_log_path, 40, 'expired\n')
        expired_working = expired.rename(expired.with_name(expired.name + '.compressing'))
        access = self.write_archive(self.access_log_path, 40, 'access\n')
        access_working = access.rename(access.with_name(access.name + '.compressing'))

        LogRotation.RecoverInterruptedArchiveLogs(30, self.server_log_path)

        self.assertFalse(expired_working.exists())
        self.assertFalse(expired.with_name(expired.name + '.gz').exists())
        self.assertTrue(access_working.exists())

    def test_failed_compression_keeps_original(self) -> None:
        """圧縮中にディスクが満杯になった場合、元のログと既存の圧縮済みアーカイブが失われないことを検証する。"""

        archive = self.write_archive(self.server_log_path, 3, 'second\n')
        compressed = archive.with_name(archive.name + '.gz')
        original = gzip.compress(b'first\n')
        compressed.write_bytes(original)

        with mock.patch.object(LogRotation.shutil, 'copyfileobj', side_effect=OSError('No space left on device')):
            LogRotation.CleanupOldArchiveLogs(30, self.server_log_path)

        self.assertEqual(archive.read_text(encoding='utf-8'), 'second\n')
        self.assertEqual(compressed.read_bytes(), original)
        self.assertEqual(len(list(self.archives_dir.iterdir())), 2)

    def test_cleanup_old_encoder_logs(self) -> None:
        """最終更新が保持日数より古いエンコーダーログだけが削除されることを検証する。"""

        old_log = self.logs_dir / 'KonomiTV-Encoder-NID32736-SID1024-1080p.log'
        new_log = self.logs_dir / 'KonomiTV-Encoder-NID32736-SID1024-720p.log'
        other_log = self.logs_dir / 'KonomiTV-Server.log'
        for path in (old_log, new_log, other_log):
            path.write_text('log\n', encoding='utf-8')
        old_timestamp = time.time() - 10 * 24 * 60 * 60
        os.utime(old_log, (old_timestamp, old_timestamp))
        os.utime(other_log, (old_timestamp, old_timestamp))

        LogRotation.CleanupOldEncoderLogs(7)

        self.assertFalse(old_log.exists())
        self.assertTrue(new_log.exists())
        self.assertTrue(other_log.exists())

    def rollover_date_key(self, handler: LogRotation.DailyRotatingFileHandler, days_ago: int) -> str:
        """
        ハンドラーのローテーション境界を指定日数前の日付に設定し、その日付キー (YYYYMMDD) を返す。

        DailyRotatingFileHandler はシステムのローカルタイムで日付を決めるため、テストも同じ基準で日付を求める。

        Args:
            handler (LogRotation.DailyRotatingFileHandler): 対象のハンドラー。
            days_ago (int): 何日前の分としてローテーションさせるか。

        Returns:
            str: ローテーションで作られるアーカイブの日付キー。
        """

        rollover_time = int(time.time()) - days_ago * 24 * 60 * 60
        handler.rolloverAt = rollover_time + handler.interval
        return time.strftime('%Y%m%d', time.localtime(rollover_time))

    def test_rollover_skips_when_compressed_archive_exists(self) -> None:
        """
        同じ日付のアーカイブが既に gzip 圧縮済みの場合、ローテーションで現在のログファイルを移動しないことを検証する。
        (同じファイルに接続された 2 つ目のハンドラーが、当日分のログを前日分として移動してしまうのを防ぐ)
        """

        self.server_log_path.write_text('current log\n', encoding='utf-8')
        handler = LogRotation.DailyRotatingFileHandler(self.server_log_path, encoding='utf-8', retention_days=30)
        try:
            date_key = self.rollover_date_key(handler, 3)
            compressed = self.archives_dir / f'KonomiTV-Server.{date_key}.log.gz'
            with gzip.open(compressed, 'wt', encoding='utf-8') as file:
                file.write('already archived\n')
            handler.doRollover()
        finally:
            handler.close()

        self.assertEqual(self.server_log_path.read_text(encoding='utf-8'), 'current log\n')
        self.assertFalse((self.archives_dir / f'KonomiTV-Server.{date_key}.log').exists())
        with gzip.open(compressed, 'rt', encoding='utf-8') as file:
            self.assertEqual(file.read(), 'already archived\n')

    def test_rollover_moves_log_into_access_log_archive(self) -> None:
        """アクセスログのハンドラーが、アクセスログ自身の名前でアーカイブを作成することを検証する。"""

        self.access_log_path.write_text('access\n', encoding='utf-8')
        handler = LogRotation.DailyRotatingFileHandler(self.access_log_path, encoding='utf-8', retention_days=7)
        try:
            date_key = self.rollover_date_key(handler, 1)
            handler.doRollover()
        finally:
            handler.close()

        archive = self.archives_dir / f'KonomiTV-Access.{date_key}.log'
        self.assertEqual(archive.read_text(encoding='utf-8'), 'access\n')
        self.assertEqual(self.access_log_path.read_text(encoding='utf-8'), '')

if __name__ == '__main__':
    unittest.main()
