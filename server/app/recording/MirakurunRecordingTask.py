
from __future__ import annotations

import asyncio
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, ClassVar

import aiohttp

from app import logging
from app.config import Config, ReadCurrentConfig
from app.constants import API_REQUEST_HEADERS, JST, THUMBNAILS_DIR
from app.models.MirakurunReservation import MirakurunReservation
from app.recording.TSRecordingProcessor import GetErrorLogPath, TSRecordingProcessor
from app.utils import GetMirakurunAPIEndpointURL
from app.utils.TelegramNotifier import TelegramNotifier


# ストリームの読み取りチャンクサイズ (64 KB)
_CHUNK_SIZE = 65536

# 録画開始を試みる時間的猶予 (秒): 開始時刻のこの秒数前から録画準備を開始する
_START_LOOKAHEAD_SECONDS = 60

# 録画開始タイムアウト (秒): Mirakurun に接続しても最初のデータが届くまでの最大待機時間
_STREAM_START_TIMEOUT = 20

# ファイル名として使えない文字のパターン (Windows / Linux 共通)
_UNSAFE_FILENAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _sanitizeFilename(name: str) -> str:
    """
    ファイル名に使えない文字を全角相当の文字または空白に置換する。

    Args:
        name (str): 元のファイル名文字列

    Returns:
        str: サニタイズ済みファイル名文字列
    """
    # 制御文字・記号類を '_' に置換
    sanitized = _UNSAFE_FILENAME_RE.sub('_', name)
    # 連続する空白・アンダースコアをまとめる
    sanitized = re.sub(r'[_\s]+', '_', sanitized).strip('_')
    return sanitized or 'untitled'


class MirakurunRecordingTask:
    """
    Mirakurun バックエンドで録画予約を管理する常駐タスク。

    EPGStation の RecordingManageModel / RecorderModel に相当するロジックを提供する。
    定期的にデータベースを参照し、録画開始時刻が近づいた MirakurunReservation を検出して
    aiohttp 経由で Mirakurun の Service Stream API からストリームを取得し、
    設定された録画フォルダに MPEG2-TS ファイルとして保存する。

    並行録画に対応しており、各録画は独立した asyncio.Task として管理される。
    """

    # クラス変数: 実行中の録画 Task を reservation_id -> asyncio.Task で管理
    _recording_tasks: ClassVar[dict[int, asyncio.Task[None]]] = {}
    # クラス変数: 実行中の通知 Task を保持する Set (GC による早期破棄を防ぐため参照を保持する)
    _notification_tasks: ClassVar[set[asyncio.Task[None]]] = set()

    def __init__(self) -> None:
        """
        コンストラクタ。
        - _scheduler_task: スケジューラーループの asyncio.Task
        """
        # スケジューラーループを保持する Task (None のときは停止中)
        self._scheduler_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """
        スケジューラーを開始する。
        既に開始済みの場合は何もしない。
        """
        if self._scheduler_task is not None and not self._scheduler_task.done():
            return
        self._scheduler_task = asyncio.create_task(self._schedulerLoop(), name='MirakurunRecordingScheduler')
        logging.info('MirakurunRecordingTask: Scheduler started.')

    async def stop(self) -> None:
        """
        スケジューラーと全ての進行中録画タスクを停止する。
        サーバーシャットダウン時に呼び出される。
        """
        # スケジューラーを停止
        if self._scheduler_task is not None and not self._scheduler_task.done():
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except asyncio.CancelledError:
                pass
            self._scheduler_task = None

        # 進行中の全録画タスクをキャンセル
        for reservation_id, task in list(MirakurunRecordingTask._recording_tasks.items()):
            if not task.done():
                logging.info(f'MirakurunRecordingTask: Cancelling recording task for reservation_id={reservation_id}.')
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        MirakurunRecordingTask._recording_tasks.clear()

        logging.info('MirakurunRecordingTask: Scheduler stopped.')

    async def _schedulerLoop(self) -> None:
        """
        スケジューラーのメインループ。
        30 秒ごとに Pending な予約を確認し、開始時刻が近いものの録画を開始する。
        また、end_time を過ぎても Pending のままの「録画ミス」予約を検出して通知する。
        """
        while True:
            try:
                await self._checkAndStartRecordings()
                await self._handleMissedRecordings()
            except Exception:
                logging.error('MirakurunRecordingTask: Unexpected error in scheduler loop.', exc_info=True)
            # 30 秒待機してから再チェック
            await asyncio.sleep(30)

    async def _checkAndStartRecordings(self) -> None:
        """
        録画開始時刻が _START_LOOKAHEAD_SECONDS 秒以内の Pending 予約を取得し、
        まだ録画タスクが起動していないものについて録画タスクを生成する。
        """
        now = datetime.now(tz=JST)
        # 有効開始時刻 = start_time - start_margin であるが、DB には start_time のみ保存されているため
        # 余裕を見て _START_LOOKAHEAD_SECONDS 秒以内に start_time が来る予約をまとめて取得する
        lookahead_cutoff = now + timedelta(seconds=_START_LOOKAHEAD_SECONDS)

        # Pending 且つ start_time が lookahead_cutoff 以内の予約を取得
        upcoming: list[MirakurunReservation] = await MirakurunReservation.filter(
            status='Pending',
            start_time__lte=lookahead_cutoff,
        ).all()

        for reservation in upcoming:
            # 既に録画タスクが起動済みの場合はスキップ
            if reservation.id in MirakurunRecordingTask._recording_tasks:
                existing_task = MirakurunRecordingTask._recording_tasks[reservation.id]
                if not existing_task.done():
                    continue
                # タスクが終了済みなら辞書から除去して再チェック可能にする
                del MirakurunRecordingTask._recording_tasks[reservation.id]

            # 録画タスクを生成して辞書に登録
            task = asyncio.create_task(
                self._recordStream(reservation.id),
                name=f'MirakurunRecording-{reservation.id}',
            )
            MirakurunRecordingTask._recording_tasks[reservation.id] = task
            logging.info(
                f'MirakurunRecordingTask: Scheduled recording task for reservation_id={reservation.id} '
                f'(title="{reservation.title}", start_time={reservation.start_time.isoformat()}).'
            )

    async def _handleMissedRecordings(self) -> None:
        """
        end_time を過ぎても Pending のままになっている予約 (録画ミス) を検出する。
        該当予約のステータスを Failed に更新する。
        """
        now = datetime.now(tz=JST)

        # end_time が現在時刻より前で、かつ Pending のまま残っている予約を取得する。
        # Recording 状態のものは _recordStream が終了時に Completed / Failed へ遷移させるので除外する。
        missed: list[MirakurunReservation] = await MirakurunReservation.filter(
            status='Pending',
            end_time__lt=now,
        ).all()

        for reservation in missed:
            logging.warning(
                f'MirakurunRecordingTask: Missed recording detected for reservation_id={reservation.id} '
                f'(title="{reservation.title}", end_time={reservation.end_time.isoformat()}).'
            )

            # ステータスを Failed に更新する
            reservation.status = 'Failed'  # type: ignore[assignment]
            await reservation.save()

    async def _recordStream(self, reservation_id: int) -> None:
        """
        1 件の録画予約に対して Mirakurun からストリームを取得してファイルに書き込む。

        Args:
            reservation_id (int): 録画対象の MirakurunReservation の主キー
        """
        # 予約を DB から再取得 (最新状態を反映)
        reservation = await MirakurunReservation.get_or_none(id=reservation_id)
        if reservation is None:
            logging.warning(f'MirakurunRecordingTask: reservation_id={reservation_id} not found, aborting.')
            return

        # キャンセル済み予約は録画しない
        if reservation.status == 'Cancelled':
            logging.info(f'MirakurunRecordingTask: reservation_id={reservation_id} is cancelled, skipping.')
            return

        # 有効開始時刻まで待機する
        effective_start = reservation.getEffectiveStartTime()
        now = datetime.now(tz=JST)
        wait_seconds = (effective_start - now).total_seconds()
        if wait_seconds > 0:
            logging.info(
                f'MirakurunRecordingTask: Waiting {wait_seconds:.1f}s before recording '
                f'reservation_id={reservation_id} ("{reservation.title}").'
            )
            await asyncio.sleep(wait_seconds)

        # 再度 DB から取得して最新状態を確認 (待機中にキャンセルされた可能性がある)
        reservation = await MirakurunReservation.get_or_none(id=reservation_id)
        if reservation is None or reservation.status == 'Cancelled':
            logging.info(f'MirakurunRecordingTask: reservation_id={reservation_id} cancelled during wait, aborting.')
            return

        # 録画先フォルダを決定する
        # RecordSettings に recording_folders が指定されていればそれを優先し、
        # なければ Config().video.recorded_folders の先頭を使う
        record_settings = reservation.getRecordSettings()
        output_dir: Path | None = None
        if record_settings.recording_folders:
            output_dir = Path(record_settings.recording_folders[0].recording_folder_path)
        else:
            config_folders = Config().video.recorded_folders
            if config_folders:
                output_dir = config_folders[0]

        if output_dir is None:
            logging.error(
                f'MirakurunRecordingTask: No recording folder configured for reservation_id={reservation_id}. '
                'Set video.recorded_folders in config.yaml.'
            )
            reservation.status = 'Failed'  # type: ignore[assignment]
            await reservation.save()
            return

        # ファイル名のベース部分を構築する
        # recording.filename_format が設定されている場合はテンプレートを展開し、
        # 未設定の場合は {title}_{YYYYMMDD_HHMMSS}_{channel_name} 形式のデフォルトを使う
        safe_title = _sanitizeFilename(reservation.title)
        start_time_jst = reservation.start_time.astimezone(JST)
        # channel_name_display: 通知メッセージとテンプレート変数 {CHANNEL} に使用するチャンネル名 (サニタイズ済み)
        channel_name_display = ''
        if reservation.channel_id:
            from app.models.Channel import Channel
            channel = await Channel.get_or_none(id=reservation.channel_id)
            if channel:
                channel_name_display = _sanitizeFilename(channel.name)
        recording_cfg = Config().recording
        if recording_cfg.filename_format:
            # テンプレートへ変数を展開してファイル名ベースを構築する
            # {TITLE}, {YEAR}, {MONTH}, {DAY}, {HOUR}, {MIN}, {SEC}, {CHANNEL} を置換する
            # テンプレートの静的文字列部分 (年・月・日 など) はそのまま保持される
            try:
                file_base = recording_cfg.filename_format.format_map({
                    'TITLE': safe_title,
                    'YEAR': start_time_jst.strftime('%Y'),
                    'MONTH': start_time_jst.strftime('%m'),
                    'DAY': start_time_jst.strftime('%d'),
                    'HOUR': start_time_jst.strftime('%H'),
                    'MIN': start_time_jst.strftime('%M'),
                    'SEC': start_time_jst.strftime('%S'),
                    'CHANNEL': channel_name_display,
                })
            except (KeyError, ValueError):
                # テンプレートが不正な場合はデフォルト形式にフォールバックする
                logging.warning(
                    f'MirakurunRecordingTask: Invalid filename_format template, falling back to default. '
                    f'reservation_id={reservation_id}'
                )
                channel_suffix = ('_' + channel_name_display) if channel_name_display else ''
                file_base = f'{safe_title}_{start_time_jst.strftime("%Y%m%d_%H%M%S")}{channel_suffix}'
            # テンプレートの静的部分にファイル名として使用できない文字が含まれる場合に備えて除去する
            file_base = _UNSAFE_FILENAME_RE.sub('_', file_base)
        else:
            # デフォルト形式: {title}_{YYYYMMDD_HHMMSS}_{channel_name}
            channel_suffix = ('_' + channel_name_display) if channel_name_display else ''
            file_base = f'{safe_title}_{start_time_jst.strftime("%Y%m%d_%H%M%S")}{channel_suffix}'
        file_name = file_base + '.m2ts'
        output_path = output_dir / file_name

        # 同名ファイルが既に存在する場合は連番サフィックスを付与する
        # open() を 'xb' (排他的作成) モードで使い、存在チェックとファイル作成をアトミックに行う
        # これにより、別の録画ソフト (EPGStation など) が同時に同じ名前のファイルを作成した場合でも
        # KonomiTV が既存ファイルを破壊 (truncate) するのを防ぐ
        counter = 1
        output_file: IO[bytes] | None = None
        while output_file is None:
            try:
                # 'xb': ファイルが存在しない場合のみ作成 (存在すれば FileExistsError)
                output_file = open(output_path, 'xb')
            except FileExistsError:
                output_path = output_dir / f'{file_base}_{counter}.m2ts'
                counter += 1

        # 字幕・データ放送を録画するかどうかを決める
        ## 「デフォルト設定を使う (Default)」の場合は config.yaml の recording.record_caption / record_data_broadcasting に従う
        is_record_caption = (
            record_settings.caption_recording_mode == 'Enable' or
            (record_settings.caption_recording_mode == 'Default' and recording_cfg.record_caption is True)
        )
        is_record_data_broadcasting = (
            record_settings.data_broadcasting_recording_mode == 'Enable' or
            (record_settings.data_broadcasting_recording_mode == 'Default' and recording_cfg.record_data_broadcasting is True)
        )
        # 受信したストリームのドロップ・エラー・スクランブルを集計し、録画しないストリームを取り除く
        ## 取り除くストリームがない場合は、受信したデータを一切加工せずにそのまま書き込む
        ts_processor = TSRecordingProcessor(
            remove_caption = is_record_caption is False,
            remove_data_broadcasting = is_record_data_broadcasting is False,
        )

        # Mirakurun 形式のサービス ID を計算
        mirakurun_service_id = reservation.getMirakurunServiceId()
        stream_url = GetMirakurunAPIEndpointURL(f'/api/services/{mirakurun_service_id}/stream')

        # ステータスを Recording に更新
        reservation.status = 'Recording'  # type: ignore[assignment]
        reservation.recording_file_path = str(output_path)
        await reservation.save()
        logging.info(
            f'MirakurunRecordingTask: Starting recording reservation_id={reservation_id} '
            f'-> "{output_path}" (service_id={mirakurun_service_id}, '
            f'caption: {is_record_caption}, data_broadcasting: {is_record_data_broadcasting}).'
        )

        # Mirakurun の Service Stream API に接続してストリームをファイルへ書き込む
        # recording.end_margin_seconds だけ番組終了後も録画を継続し、末尾の音声・映像切れを防ぐ
        effective_end = reservation.getEffectiveEndTime() + timedelta(seconds=Config().recording.end_margin_seconds)
        session: aiohttp.ClientSession | None = None
        try:
            # X-Mirakurun-Priority: 指定した録画設定の優先度をそのまま渡す (EPGStation の recPriority に相当)
            priority_header = str(record_settings.priority)
            session = aiohttp.ClientSession()
            response = await session.get(
                url=stream_url,
                headers={**API_REQUEST_HEADERS, 'X-Mirakurun-Priority': priority_header},
                timeout=aiohttp.ClientTimeout(connect=_STREAM_START_TIMEOUT, sock_connect=_STREAM_START_TIMEOUT, sock_read=None),
            )

            if response.status != 200:
                logging.error(
                    f'MirakurunRecordingTask: Mirakurun returned HTTP {response.status} for '
                    f'reservation_id={reservation_id} (url={stream_url}).'
                )
                # Mirakurun への接続に失敗したため、排他作成したファイルを閉じて削除する
                output_file.close()
                try:
                    output_path.unlink(missing_ok=True)
                except OSError:
                    pass
                reservation.status = 'Failed'  # type: ignore[assignment]
                await reservation.save()
                return

            # 出力先ディレクトリが存在しない場合は作成する
            output_dir.mkdir(parents=True, exist_ok=True)

            # ストリームをファイルへ書き込む
            # effective_end になったら asyncio.wait_for でタイムアウトさせる
            # output_file は既に 'xb' モードで開いているため、ここでは再度 open() しない
            bytes_written = 0
            with output_file:
                while True:
                    # 残り録画時間を計算して次のチャンクの読み取りタイムアウトを設定
                    remaining = (effective_end - datetime.now(tz=JST)).total_seconds()
                    if remaining <= 0:
                        # 録画終了時刻に到達
                        break
                    try:
                        chunk = await asyncio.wait_for(
                            response.content.read(_CHUNK_SIZE),
                            timeout=min(remaining + 5, 30),  # 残り時間 + 5 秒の余裕
                        )
                    except TimeoutError:
                        # タイムアウト = 録画終了時刻超過または受信停止
                        logging.info(
                            f'MirakurunRecordingTask: Stream read timed out for reservation_id={reservation_id}, '
                            'ending recording.'
                        )
                        break
                    if not chunk:
                        # ストリームが正常に終端に達した
                        logging.info(
                            f'MirakurunRecordingTask: Stream ended for reservation_id={reservation_id}.'
                        )
                        break
                    processed_chunk = ts_processor.process(chunk)
                    output_file.write(processed_chunk)
                    bytes_written += len(processed_chunk)
                # 1 パケットに満たず持ち越していた末尾のデータも書き込む
                processed_chunk = ts_processor.flush()
                output_file.write(processed_chunk)
                bytes_written += len(processed_chunk)

            logging.info(
                f'MirakurunRecordingTask: Recording completed for reservation_id={reservation_id}. '
                f'Written {bytes_written / 1024 / 1024:.1f} MB to "{output_path}".'
            )

            # ドロップ・エラー・スクランブルの集計を EDCB 互換の .err ファイルに書き出す
            ## RecordedScanTask が録画ファイルの解析時にこのファイルを読み、ドロップがある録画番組として警告を表示できるようにする
            self.__writeErrorLog(ts_processor, output_path, reservation_id)

            # ステータスを Completed に更新
            reservation.status = 'Completed'  # type: ignore[assignment]
            await reservation.save()

            # Telegram 通知を非同期で送信する (録画フローをブロックしない)
            # RecordedScanTask によるスキャン完了・サムネイル生成を待機してから通知するため別タスクで実行する
            # RUF006: GC による早期破棄を防ぐため _notification_tasks に参照を保持し、完了時に自動削除する
            notification_task = asyncio.create_task(
                self._sendCompletionNotification(
                    reservation_id = reservation_id,
                    title = reservation.title,
                    channel_name = channel_name_display or None,
                    start_time = reservation.start_time,
                    end_time = reservation.end_time,
                    description = reservation.description,
                    output_path = output_path,
                    bytes_written = bytes_written,
                ),
                name = f'MirakurunNotification-{reservation_id}',
            )
            MirakurunRecordingTask._notification_tasks.add(notification_task)
            notification_task.add_done_callback(MirakurunRecordingTask._notification_tasks.discard)

        except asyncio.CancelledError:
            # シャットダウンなどによるキャンセル: ファイルが途中まで書き込まれている場合はそのまま残す
            logging.warning(
                f'MirakurunRecordingTask: Recording cancelled for reservation_id={reservation_id}. '
                'Partial file may exist.'
            )
            # 途中まで書き込まれた録画ファイルにも、そこまでの集計を残しておく
            self.__writeErrorLog(ts_processor, output_path, reservation_id)
            reservation.status = 'Failed'  # type: ignore[assignment]
            await reservation.save()
            raise  # CancelledError は再送出して asyncio に伝える

        except (aiohttp.ClientConnectorError, aiohttp.ClientError, TimeoutError) as e:
            logging.error(
                f'MirakurunRecordingTask: Network error during recording reservation_id={reservation_id}: {e}'
            )
            reservation.status = 'Failed'  # type: ignore[assignment]
            await reservation.save()

        except Exception:
            logging.error(
                f'MirakurunRecordingTask: Unexpected error during recording reservation_id={reservation_id}.',
                exc_info=True,
            )
            reservation.status = 'Failed'  # type: ignore[assignment]
            await reservation.save()

        finally:
            # aiohttp セッションを確実に閉じる
            if session is not None:
                await session.close()
            # 排他作成したファイルが例外などにより閉じられていない場合は、ここで必ず閉じる
            if not output_file.closed:
                output_file.close()
            # 録画タスク辞書から除去
            MirakurunRecordingTask._recording_tasks.pop(reservation_id, None)

    @staticmethod
    def __writeErrorLog(ts_processor: TSRecordingProcessor, output_path: Path, reservation_id: int) -> None:
        """
        録画中に集計したドロップ・エラー・スクランブルを .err ファイルに書き出し、ドロップがあればログに残す。

        Args:
            ts_processor (TSRecordingProcessor): 録画中のストリームを処理したインスタンス
            output_path (Path): 録画ファイルのパス
            reservation_id (int): ログ出力用の録画予約 ID
        """

        summary = ts_processor.getErrorSummary()
        try:
            ts_processor.writeErrorLog(GetErrorLogPath(output_path))
        except OSError as ex:
            # .err ファイルを書き出せなくても録画ファイル自体は正常なので、警告のみ残す
            logging.warning(f'MirakurunRecordingTask: Failed to write error log for reservation_id={reservation_id}: {ex}')
        if summary.drop_count > 0 or (summary.error_count or 0) > 0 or summary.scramble_count > 0:
            logging.warning(
                f'MirakurunRecordingTask: Recording reservation_id={reservation_id} has packet errors. '
                f'[drop: {summary.drop_count}, error: {summary.error_count}, scramble: {summary.scramble_count}]'
            )

    async def _sendCompletionNotification(
        self,
        reservation_id: int,
        title: str,
        channel_name: str | None,
        start_time: datetime,
        end_time: datetime,
        description: str,
        output_path: Path,
        bytes_written: int,
    ) -> None:
        """
        録画完了後に Telegram 通知を送信する。
        RecordedScanTask がスキャンを完了してサムネイルが生成されるまで待機してから送信するため、
        最大 _NOTIFICATION_SCAN_TIMEOUT_SECONDS 秒待機する。
        通知設定が無効な場合や bot_token/chat_id が未設定の場合は何もしない。

        Args:
            reservation_id (int): 録画予約 ID (ログ出力用)
            title (str): 番組タイトル
            channel_name (str | None): チャンネル名 (不明な場合は None)
            start_time (datetime): 録画開始時刻
            end_time (datetime): 録画終了時刻
            description (str): 番組概要
            output_path (Path): 録画ファイルのパス
            bytes_written (int): 録画中に書き込んだバイト数 (ファイルサイズの初期値)
        """
        # 通知設定を確認する (SaveConfig はインメモリを更新しないため ReadCurrentConfig を使う)
        cfg = ReadCurrentConfig().notification
        if not cfg.telegram_notification_enabled or not cfg.telegram_bot_token or not cfg.telegram_chat_id:
            return

        try:
            # RecordedVideo レコードが DB に登録され、サムネイルファイルがディスク上に生成されるのを待つ。
            # ThumbnailGenerator がサムネイル (.webp) をディスクに書き込んだ後 thumbnail_info を DB に保存する順序で動作するため、
            # ファイルの存在確認が最も確実な「サムネイル生成完了」の判定となる。
            # これにより通知には必ずサムネイルが添付される。
            # 最大 600 秒 (10 分) まで 5 秒ごとにポーリングする。
            import anyio as _anyio

            from app.models.RecordedVideo import RecordedVideo
            POLL_INTERVAL_SECONDS = 5
            MAX_POLLS = 120  # 5 秒 × 120 = 600 秒
            file_hash = ''
            recorded_program_id = 0

            # RecordedScanTask は resolveRecordedPath() でシンボリックリンクを解決したパスを DB に保存する。
            # Config() から得た output_path が未解決パスの場合でも一致するよう、解決済みパスも候補に加える。
            output_path_str = str(output_path)
            try:
                resolved_path_str = str(await _anyio.Path(output_path_str).resolve())
            except Exception:
                resolved_path_str = output_path_str

            for _ in range(MAX_POLLS):
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                # まず元のパスで検索し、見つからなければ解決済みパスで再検索する
                recorded_video = await RecordedVideo.get_or_none(file_path=output_path_str)
                if recorded_video is None and resolved_path_str != output_path_str:
                    recorded_video = await RecordedVideo.get_or_none(file_path=resolved_path_str)
                if recorded_video is not None:
                    file_hash = recorded_video.file_hash
                    recorded_program_id = recorded_video.recorded_program_id
                    # サムネイルファイルがディスク上に存在するかを直接確認する
                    # ThumbnailGenerator はファイルを書き込んだ後に thumbnail_info を DB に保存するため、
                    # ファイルの存在確認が最も確実な「サムネイル生成完了」の判定になる。
                    # 旧ロジックは key_frames 非空を主判定としていたが、キーフレーム解析完了時点では
                    # サムネイルがまだ生成されていない可能性があり、通知にサムネイルが付かないことがあった。
                    thumbnail_path = Path(str(THUMBNAILS_DIR)) / f'{file_hash}.webp'
                    if thumbnail_path.exists():
                        logging.info(
                            f'MirakurunRecordingTask: Thumbnail is ready for reservation_id={reservation_id}, '
                            'sending notification.'
                        )
                        break
            else:
                # タイムアウト: サムネイルが生成されなくてもテキスト通知を送信する
                logging.warning(
                    f'MirakurunRecordingTask: Timed out waiting for thumbnail for '
                    f'reservation_id={reservation_id}. Sending notification without thumbnail.'
                )

            # ファイルサイズを取得する (録画完了後にファイルが存在すれば stat で取得、なければ書き込みバイト数を使う)
            file_size = bytes_written
            try:
                if output_path.exists():
                    file_size = output_path.stat().st_size
            except OSError:
                pass

            # RecordedProgram から is_partially_recorded を取得する。
            # DB に登録済みの場合のみ参照し、未登録時は False にフォールバックする。
            is_partially_recorded = False
            if recorded_program_id:
                from app.models.RecordedProgram import RecordedProgram
                recorded_program = await RecordedProgram.get_or_none(id=recorded_program_id)
                if recorded_program is not None:
                    is_partially_recorded = recorded_program.is_partially_recorded

            # 放送時間を HH:MM 形式でフォーマット
            start_jst = start_time.astimezone(JST)
            start_str = start_jst.strftime('%H:%M')
            date_str = start_jst.strftime('%Y/%m/%d')
            end_str = end_time.astimezone(JST).strftime('%H:%M')
            duration_min = max(1, int((end_time - start_time).total_seconds() / 60))

            # Telegram 通知を送信する
            await TelegramNotifier.sendRecordingNotification(
                bot_token = cfg.telegram_bot_token,
                chat_id = cfg.telegram_chat_id,
                title = title,
                channel_name = channel_name,
                date_jst = date_str,
                start_time_jst = start_str,
                end_time_jst = end_str,
                duration_min = duration_min,
                description = description,
                file_size = file_size,
                file_hash = file_hash,
                recorded_program_id = recorded_program_id,
                base_url = cfg.telegram_base_url,
                notification_template = cfg.telegram_notification_template,
                is_partially_recorded = is_partially_recorded,
                silent = cfg.telegram_silent_notification,
            )

            # 通知送信完了後、予約ステータスが Completed になっていることを確認・保証する。
            # _recordStream では録画完了直後に Completed を保存しているが、asyncio のキャンセル
            # タイミングによっては Failed に上書きされる可能性がある。通知が正常に送信された以上、
            # 録画自体は成功しているため、ここで Completed に正し直す。
            reservation_after = await MirakurunReservation.get_or_none(id=reservation_id)
            if reservation_after is not None and reservation_after.status != 'Completed':
                wrong_status = reservation_after.status
                reservation_after.status = 'Completed'  # type: ignore[assignment]
                await reservation_after.save()
                logging.info(
                    f'MirakurunRecordingTask: Status corrected to Completed after notification '
                    f'for reservation_id={reservation_id} (was: {wrong_status}).'
                )

        except asyncio.CancelledError:
            # サーバーシャットダウン時など: キャンセルは再送出して asyncio に伝える
            raise
        except Exception:
            logging.error(
                f'MirakurunRecordingTask: Unexpected error in _sendCompletionNotification '
                f'for reservation_id={reservation_id}.',
                exc_info=True,
            )

    @classmethod
    def isRecording(cls, reservation_id: int) -> bool:
        """
        指定された予約 ID の録画タスクが実行中かどうかを確認する。

        Args:
            reservation_id (int): チェック対象の予約 ID

        Returns:
            bool: 録画タスクが実行中なら True
        """
        task = cls._recording_tasks.get(reservation_id)
        return task is not None and not task.done()

    @classmethod
    async def cancelRecording(cls, reservation_id: int) -> None:
        """
        実行中の録画タスクをキャンセルする。

        Args:
            reservation_id (int): キャンセル対象の予約 ID
        """
        task = cls._recording_tasks.get(reservation_id)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        cls._recording_tasks.pop(reservation_id, None)
