from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path, PurePath, PurePosixPath
from typing import ClassVar

import anyio

from app import logging
from app.backup.BackupProviders import (
    BackupUploadError,
    BuildRemotePath,
    CreateBackupProvider,
    ValidateBackupTarget,
)
from app.config import Config, ServerSettingsBackupTarget
from app.constants import JST
from app.models.RecordedVideo import RecordedVideo
from app.models.RecordingBackup import RecordingBackup
from app.models.RecordingBackupTarget import RecordingBackupTarget


class RecordingBackupTask:
    """
    録画が完了した録画ファイルを、config.yaml の backup.targets に設定された各バックアップ先へ順にアップロードするバックグラウンドタスク。
    アップロード状況は RecordingBackup に記録し、失敗したアップロードは間隔を空けて再試行する。
    """

    # 失敗したアップロードを自動で再試行する最大回数
    ## これを超えた場合は、管理画面の API から再試行を指示されるまで再試行しない
    MAX_ATTEMPTS: ClassVar[int] = 8

    # 再試行までの待機時間の上限
    MAX_RETRY_INTERVAL: ClassVar[timedelta] = timedelta(hours=24)

    # 起動中のインスタンス (サーバー全体で 1 つ)
    ## 管理画面の API から再試行を指示する際に getInstance() で参照する
    _instance: ClassVar[RecordingBackupTask | None] = None


    def __init__(self) -> None:
        """
        RecordingBackupTask を初期化する。
        """

        # バックアップの確認を定期的に行うループの Task
        ## start() で生成し、stop() でキャンセルする
        self._loop_task: asyncio.Task[None] | None = None
        # バックアップの確認を同時に複数実行しないためのロック
        ## 定期実行と、管理画面からの再試行の指示が重なった場合に、同じファイルを二重にアップロードしないようにする
        self._run_lock = asyncio.Lock()
        # 次回の定期実行を待たずにバックアップの確認を行うよう要求されたことを通知するイベント
        ## requestRun() でセットされ、ループ側で待機を打ち切る
        self._run_requested = asyncio.Event()


    async def start(self) -> None:
        """
        バックアップの確認を定期的に行うループを開始する。
        """

        if self._loop_task is not None and self._loop_task.done() is False:
            return
        # 前回の終了時にアップロード中のまま中断された記録は、失敗として扱い再試行の対象に戻す
        interrupted_count = await RecordingBackup.filter(status='Uploading').update(
            status = 'Failed',
            error_message = 'Upload was interrupted by server shutdown.',
            next_retry_at = None,
        )
        if interrupted_count > 0:
            logging.warning(f'[RecordingBackupTask] {interrupted_count} interrupted upload(s) will be retried.')
        self._loop_task = asyncio.create_task(self.__loop())
        RecordingBackupTask._instance = self


    async def stop(self) -> None:
        """
        バックアップの確認を行うループを停止する (アップロード中であれば中断する)。
        """

        if RecordingBackupTask._instance is self:
            RecordingBackupTask._instance = None
        if self._loop_task is None:
            return
        self._loop_task.cancel()
        try:
            await self._loop_task
        except asyncio.CancelledError:
            pass
        self._loop_task = None


    @classmethod
    def getInstance(cls) -> RecordingBackupTask | None:
        """
        起動中のインスタンスを取得する。

        Returns:
            RecordingBackupTask | None: 起動中のインスタンス (起動していない場合は None)
        """

        return cls._instance


    @property
    def is_running(self) -> bool:
        """
        バックアップの確認・アップロードを実行中かどうか。

        Returns:
            bool: 実行中であれば True
        """

        return self._run_lock.locked()


    def requestRun(self) -> None:
        """
        次回の定期実行を待たずに、バックアップの確認を行うよう要求する。
        """

        self._run_requested.set()


    async def __loop(self) -> None:
        """
        設定された間隔ごとに、バックアップの確認とアップロードを行う。
        """

        # サーバー起動直後は録画フォルダのスキャンなどで負荷が高いため、少し待ってから開始する
        ## この間に requestRun() で要求された場合は、待機を打ち切ってすぐに開始する
        try:
            await asyncio.wait_for(self._run_requested.wait(), timeout=60)
        except TimeoutError:
            pass
        while True:
            # 実行を始める前に要求をクリアする
            ## 実行中に requestRun() で要求された場合 (管理画面の「今すぐバックアップ」ボタンなど) は、
            ## 要求が残ったままになるため、今回の実行が終わった直後にもう一度実行される
            self._run_requested.clear()
            try:
                await self.runOnce()
            except asyncio.CancelledError:
                raise
            except Exception as ex:
                # 予期しないエラーでもループを止めず、次回の定期実行で再度試みる
                logging.error('[RecordingBackupTask] Unexpected error during backup check:', exc_info=ex)

            # 次回の定期実行まで待つ (requestRun() が呼ばれた場合は待機を打ち切る)
            ## 間隔は config.yaml のホットリロードに追従するため、毎回読み直す
            try:
                await asyncio.wait_for(self._run_requested.wait(), timeout=Config().backup.check_interval_minutes * 60)
            except TimeoutError:
                pass


    async def runOnce(self) -> None:
        """
        有効なバックアップ先ごとに、まだバックアップしていない録画ファイルをアップロードする。
        """

        async with self._run_lock:
            for target in Config().backup.targets:
                if target.enabled is False:
                    continue
                # 設定に不備があるバックアップ先は、アップロードを試みずにログだけ残す
                validation_error = ValidateBackupTarget(target)
                if validation_error is not None:
                    logging.warning(f'[RecordingBackupTask][{target.name}] Skipped due to invalid settings: {validation_error}')
                    continue
                await self.__processTarget(target)


    async def __processTarget(self, target: ServerSettingsBackupTarget) -> None:
        """
        1 つのバックアップ先について、まだバックアップしていない録画ファイルを古い順にアップロードする。

        Args:
            target (ServerSettingsBackupTarget): バックアップ先の設定
        """

        # バックアップ先を初めて有効にした日時を取得する (初回はここで記録する)
        target_state, _ = await RecordingBackupTarget.get_or_create(name=target.name)

        # 録画が完了した (メタデータ解析が終わった) 録画ファイルだけを対象にする
        ## 録画中のファイルはまだ伸びている途中のため、アップロードしない
        recorded_videos_query = RecordedVideo.filter(status='Recorded').order_by('file_modified_at')
        if target.include_existing is False:
            recorded_videos_query = recorded_videos_query.filter(file_modified_at__gte=target_state.first_enabled_at)
        recorded_videos = await recorded_videos_query

        # このバックアップ先のアップロード状況を、録画ファイルのハッシュごとに取得する
        backups_by_hash = {
            backup.file_hash: backup
            for backup in await RecordingBackup.filter(target_name=target.name)
        }

        now = datetime.now(tz=JST)
        for recorded_video in recorded_videos:
            backup = backups_by_hash.get(recorded_video.file_hash)
            if backup is not None:
                # アップロード済みのファイルはスキップする
                if backup.status == 'Completed':
                    continue
                # 失敗したファイルは、再試行の上限に達しておらず、待機時間を過ぎている場合のみ再試行する
                if backup.attempt_count >= self.MAX_ATTEMPTS:
                    continue
                if backup.next_retry_at is not None and backup.next_retry_at > now:
                    continue
            await self.__uploadRecordedVideo(target, recorded_video, backup)


    async def __uploadRecordedVideo(
        self,
        target: ServerSettingsBackupTarget,
        recorded_video: RecordedVideo,
        backup: RecordingBackup | None,
    ) -> None:
        """
        1 つの録画ファイルを 1 つのバックアップ先へアップロードし、結果を RecordingBackup に記録する。

        Args:
            target (ServerSettingsBackupTarget): バックアップ先の設定
            recorded_video (RecordedVideo): アップロードする録画ファイル
            backup (RecordingBackup | None): 既存のアップロード状況 (初めてアップロードする場合は None)
        """

        # 録画ファイルが既に削除されている場合はアップロードしない (次回の録画フォルダのスキャンで DB からも削除される)
        local_path = Path(recorded_video.file_path)
        if await anyio.Path(local_path).is_file() is False:
            return

        remote_path = BuildRemotePath(target, self.__getRelativePath(local_path))
        if backup is None:
            backup = RecordingBackup(
                target_name = target.name,
                file_hash = recorded_video.file_hash,
            )
        backup.recorded_video_id = recorded_video.id
        backup.file_path = str(local_path)
        backup.file_size = recorded_video.file_size
        backup.remote_path = remote_path
        backup.status = 'Uploading'
        backup.attempt_count = backup.attempt_count + 1
        backup.error_message = None
        backup.next_retry_at = None
        await backup.save()

        logging.info(
            f'[RecordingBackupTask][{target.name}] Uploading {local_path} -> {remote_path} '
            f'({recorded_video.file_size / 1024 / 1024:.1f} MB, attempt {backup.attempt_count}).'
        )
        started_at = datetime.now(tz=JST)
        try:
            await CreateBackupProvider(target).upload(local_path, remote_path, recorded_video.file_size)
        except asyncio.CancelledError:
            # サーバーの終了などで中断された場合は、次回の起動時に start() で再試行の対象に戻す
            raise
        except (BackupUploadError, OSError) as ex:
            # 失敗するたびに待機時間を延ばし (10 分 → 40 分 → 90 分 ...)、相手先の障害中に何度も大きなファイルを送らないようにする
            retry_interval = min(timedelta(minutes=10 * backup.attempt_count ** 2), self.MAX_RETRY_INTERVAL)
            backup.status = 'Failed'
            backup.error_message = str(ex)
            backup.next_retry_at = datetime.now(tz=JST) + retry_interval
            await backup.save()
            logging.error(
                f'[RecordingBackupTask][{target.name}] Failed to upload {local_path} '
                f'(attempt {backup.attempt_count}/{self.MAX_ATTEMPTS}): {ex}'
            )
            return

        elapsed_seconds = max((datetime.now(tz=JST) - started_at).total_seconds(), 0.001)
        backup.status = 'Completed'
        backup.uploaded_at = datetime.now(tz=JST)
        await backup.save()
        logging.info(
            f'[RecordingBackupTask][{target.name}] Uploaded {local_path} in {elapsed_seconds:.0f}s '
            f'({recorded_video.file_size / 1024 / 1024 / elapsed_seconds:.1f} MB/s).'
        )


    @staticmethod
    def __getRelativePath(local_path: Path) -> PurePosixPath:
        """
        録画ファイルの、録画フォルダからの相対パスを返す。
        バックアップ先でも録画フォルダ内のフォルダ構成を保つために使う。

        Args:
            local_path (Path): 録画ファイルのパス

        Returns:
            PurePosixPath: 録画フォルダからの相対パス (どの録画フォルダにも含まれない場合はファイル名のみ)
        """

        for recorded_folder in Config().video.recorded_folders:
            try:
                return PurePosixPath(PurePath(local_path).relative_to(recorded_folder).as_posix())
            except ValueError:
                continue
        return PurePosixPath(local_path.name)
