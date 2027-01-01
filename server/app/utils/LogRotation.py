import gzip
import io
import re
import shutil
import sys
import tempfile
import time
import traceback
import zlib
from contextlib import ExitStack
from datetime import datetime, timedelta
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Literal, TextIO

from tortoise import timezone

from app.constants import (
    ENCODER_LOG_RETENTION_DAYS,
    KONOMITV_SERVER_LOG_PATH,
    LOGS_ARCHIVES_DIR,
    LOGS_DIR,
    SERVER_LOG_ARCHIVE_RETENTION_DAYS,
)


# サーバーログの日付プレフィックスを抽出するための正規表現
# ログフォーマット例: [2025/12/17 16:33:58.880] INFO: Message
LOG_DATE_PATTERN = re.compile(r'^\[(\d{4}/\d{2}/\d{2}) \d{2}:\d{2}:\d{2}\.\d{3}\]')

# gzip 圧縮済みアーカイブに付与する拡張子
## 例: KonomiTV-Server.20260212.log -> KonomiTV-Server.20260212.log.gz
ARCHIVE_COMPRESSED_SUFFIX = '.gz'

# gzip 圧縮中のアーカイブに一時的に付与する拡張子
## 圧縮中にプロセスが強制終了されると、この拡張子のファイルが残る (RecoverInterruptedArchiveLogs() で回収する)
ARCHIVE_COMPRESSING_SUFFIX = '.compressing'

# 書き込み途中の圧縮済みアーカイブに一時的に付与する拡張子
## 例: KonomiTV-Server.20260212.log.gz.tmp
ARCHIVE_TEMPORARY_SUFFIX = '.tmp'


def GetArchiveFilePattern(log_path: Path) -> re.Pattern[str]:
    """
    アーカイブファイル名から日付キー (YYYYMMDD) と圧縮の有無を抽出するための正規表現を生成する。

    Args:
        log_path (Path): ローテーション元のログファイルのパス (例: logs/KonomiTV-Server.log)

    Returns:
        re.Pattern[str]: 1 番目のグループに日付キー、2 番目のグループに圧縮拡張子 (未圧縮なら None) を持つ正規表現
    """

    # サーバーログ・アクセスログなど、ログごとに異なるファイル名のアーカイブを同じ archives ディレクトリに置くため、
    # ログファイル名ごとに正規表現を生成して、他のログのアーカイブを誤って処理しないようにする
    return re.compile(
        rf'^{re.escape(log_path.stem)}\.(\d{{8}}){re.escape(log_path.suffix)}({re.escape(ARCHIVE_COMPRESSED_SUFFIX)})?$',
    )


class DailyRotatingFileHandler(TimedRotatingFileHandler):
    """
    JST 基準で日次ローテーションを行うログハンドラー。
    """

    def __init__(
        self,
        filename: str | Path,
        encoding: str | None = None,
        retention_days: int | None = None,
    ) -> None:
        """
        ログハンドラーを初期化する。

        Args:
            filename (str | Path): ログファイルのパス
            encoding (str | None): ファイルエンコーディング
            retention_days (int | None): アーカイブ保持日数 (None の場合は無期限保持)
        """

        super().__init__(
            filename=filename,
            when='midnight',
            interval=1,
            backupCount=0,
            encoding=encoding,
            utc=False,
        )

        # 日次ローテーション用の命名規則を固定する
        ## TimedRotatingFileHandler の既定サフィックスではなく YYYYMMDD を使う
        self.suffix = '%Y%m%d'

        # ローテーション後の移動先を archives ディレクトリへ切り替える
        ## サーバーログとアクセスログで同じハンドラーを使うため、アーカイブ名はログファイル自身の名前から決める
        self.namer = self._namer

        # アーカイブのファイル名やクリーンアップ対象の判定に使う、ローテーション元のログファイルのパス
        ## _namer() / doRollover() から参照される
        self.log_path = Path(self.baseFilename)

        # 後続の cleanup で使用する保持日数を保持しておく
        self.retention_days = retention_days

    def _open(self) -> io.TextIOWrapper:
        """
        ログファイルを開き、ファイルの権限を緩和する。

        Docker 上のサーバープロセスは root で実行されるため、ログファイルがデフォルト権限 (0o600) で
        作成されると、一般ユーザー権限ではログの閲覧ができない。
        ファイルオープン時（初回・ローテーション後の両方）に権限を緩和して、
        ログ確認を容易にする。

        Returns:
            io.TextIOWrapper: 開かれたログファイルストリーム
        """

        stream = super()._open()
        # ログファイルを誰でも読み書きできるようにする
        ## アーカイブファイルの権限緩和 (doRollover 内の chmod(0o777)) と一貫した対応
        try:
            Path(self.baseFilename).chmod(0o666)
        except (NotImplementedError, OSError):
            pass
        return stream

    def _namer(self, default_name: str) -> str:
        """
        ローテーション後のファイル名を archives ディレクトリ配下に変換する。

        Args:
            default_name (str): TimedRotatingFileHandler が生成するファイル名

        Returns:
            str: 変換後のアーカイブファイル名
        """

        date_suffix = default_name.rsplit('.', 1)[1]
        return str(GetArchiveFilePath(date_suffix, self.log_path))

    def doRollover(self) -> None:
        """
        日付変更時のローテーション処理を実行する。

        NOTE: doRollover は TimedRotatingFileHandler の既存メソッドのオーバーライドのため、
              あえて snake_case() ではなく camelCase() で命名されている。
        """

        # ローテーション対象時刻と現在時刻を決定する
        ## rollover_time は「前回の切り替え境界」を示す時刻
        current_time = int(time.time())
        rollover_time = self.rolloverAt - self.interval

        # ハンドラー設定に応じて、ローテーション対象日時の time tuple を取得する
        if self.utc is True:
            time_tuple = time.gmtime(rollover_time)
        else:
            time_tuple = time.localtime(rollover_time)
            dst_now = time.localtime(current_time)[-1]
            dst_then = time_tuple[-1]

            # DST（夏時間）境界を跨いだ場合の 1 時間ズレを補正する
            ## 日本は DST を採用していないため本来不要だが、標準実装と同じ補正ロジックを維持して安全性を確保する
            if dst_now != dst_then:
                dst_offset = 3600 if dst_now else -3600
                time_tuple = time.localtime(rollover_time + dst_offset)

        # ローテーション後に配置するアーカイブファイルパスを確定する
        archive_name = self.rotation_filename(self.baseFilename + '.' + time.strftime(self.suffix, time_tuple))
        archive_path = Path(archive_name)

        # 先に stream を閉じて、Windows を含む環境で rename が失敗しにくい状態にする
        if self.stream is not None:
            self.stream.close()
            # close() 後は stream を未オープン状態に戻しておく（標準実装の doRollover() と同等の挙動）
            # pyright の型定義では stream が TextIOWrapper 扱いのため、None 代入は reportAttributeAccessIssue になる
            self.stream = None  # type: ignore[reportAttributeAccessIssue]

        # ローテーション先ディレクトリを事前に用意する
        LOGS_ARCHIVES_DIR.mkdir(parents=True, exist_ok=True)

        # 既に同名アーカイブがある場合は上書きせず、重複ローテーションを避ける
        ## サーバーログには default_file / debug_file の 2 つのハンドラーが接続されており、
        ## 先にローテーションしたハンドラーが作ったアーカイブを、後からローテーションするハンドラーが検出してスキップする
        ## アーカイブが既に gzip 圧縮されている場合も「既にある」とみなす必要がある
        ## (見落とすと、後のハンドラーがその日のログが書かれ始めた現在のログファイルを前日分として移動してしまう)
        compressed_archive_path = archive_path.with_name(archive_path.name + ARCHIVE_COMPRESSED_SUFFIX)
        if archive_path.exists() is False and compressed_archive_path.exists() is False:
            try:
                self.rotate(self.baseFilename, archive_name)
            except OSError:
                # 同一ログファイルに複数ハンドラーが接続されている場合、Windows で共有違反が発生することがある
                pass

        # delay=False の場合は、次ログ書き込みに備えて stream を再オープンする
        if self.delay is False:
            self.stream = self._open()

        # 次回ローテーション時刻を再計算する
        self.rolloverAt = self.computeRollover(current_time)

        # ログファイルとアーカイブ側の権限を緩める
        ## Docker 上のサーバープロセスは root で実行されるため、一般ユーザー権限ではログの閲覧・削除ができない問題への対策
        try:
            # ディレクトリにはトラバーサルに必要な x ビットを含む 0o777 を付与する
            LOGS_ARCHIVES_DIR.chmod(0o777)
        except (NotImplementedError, OSError):
            pass
        try:
            # ファイルには x ビット不要のため 0o666 を付与する
            archive_path.chmod(0o666)
        except (NotImplementedError, OSError):
            pass

        # ローテーション完了後に、古いアーカイブの圧縮と期限切れアーカイブの削除を行う
        CleanupOldArchiveLogs(self.retention_days, self.log_path)


def GetArchiveFilePath(date_key: str, log_path: Path = KONOMITV_SERVER_LOG_PATH) -> Path:
    """
    日付キー (YYYYMMDD) からアーカイブファイルのパスを生成する。

    Args:
        date_key (str): 日付キー（例: '20260212'）
        log_path (Path): ローテーション元のログファイルのパス (省略時はサーバーログ)

    Returns:
        Path: アーカイブファイルのパス（例: logs/archives/KonomiTV-Server.20260212.log）
    """

    # アーカイブ命名規則を 1 箇所に集約して、生成と解析の不一致を防ぐ
    ## 例: KonomiTV-Server.log -> KonomiTV-Server.20260212.log
    return LOGS_ARCHIVES_DIR / f'{log_path.stem}.{date_key}{log_path.suffix}'


def CompressArchiveLog(archive_path: Path) -> None:
    """
    未圧縮のアーカイブログを gzip 圧縮し、元のファイルを削除する。

    ログはテキストのため gzip で概ね 1/10 程度に縮み、長期間保持してもディスクを圧迫しにくくなる。
    同じ日付の圧縮済みアーカイブが既にある場合は、gzip のマルチメンバー形式で末尾に追記する。
    (gzip は複数のメンバーを連結したファイルを 1 つの連続したデータとして展開できる)

    Args:
        archive_path (Path): 圧縮する未圧縮アーカイブのパス (例: logs/archives/KonomiTV-Server.20260212.log)
    """

    compressed_path = archive_path.with_name(archive_path.name + ARCHIVE_COMPRESSED_SUFFIX)

    # 圧縮中の一時ファイル名に一旦リネームしてから圧縮する
    ## Windows では他のハンドルが開いているファイルはリネームできないため、まだログが書き込まれうるファイルをここで検出してスキップできる
    ## また、リネーム後は同じ日付の未圧縮アーカイブ (起動時のログ分割で追記されるもの) と取り違えることがない
    working_path = archive_path.with_name(archive_path.name + ARCHIVE_COMPRESSING_SUFFIX)
    # 中断された圧縮の元ファイルが残っている場合は、上書きして失わないよう次回起動時の回収に任せる
    if working_path.exists() is True:
        return
    try:
        archive_path.replace(working_path)
    except OSError:
        return

    if CompressWorkingFile(working_path, compressed_path) is False:
        # 圧縮に失敗した場合は、次回のクリーンアップで再試行できるよう元のファイル名に戻す
        try:
            working_path.replace(archive_path)
        except OSError:
            pass


def CompressWorkingFile(working_path: Path, compressed_path: Path) -> bool:
    """
    圧縮中の一時ファイル名にリネーム済みのログを gzip 圧縮し、成功したら元のファイルを削除する。

    Args:
        working_path (Path): 圧縮するファイルのパス (例: logs/archives/KonomiTV-Server.20260212.log.compressing)
        compressed_path (Path): 圧縮済みアーカイブのパス (例: logs/archives/KonomiTV-Server.20260212.log.gz)

    Returns:
        bool: 圧縮に成功したかどうか
    """

    # 圧縮済みアーカイブへ直接書き込むと、途中で強制終了されたりディスクが満杯になった際に壊れた gzip が残ってしまう
    ## 一時ファイルに書き終えてから置き換えることで、圧縮済みアーカイブが常に完全な状態であることを保証する
    temporary_path = compressed_path.with_name(compressed_path.name + ARCHIVE_TEMPORARY_SUFFIX)
    try:
        # 既存の圧縮済みアーカイブがあれば引き継ぎ、その末尾に gzip メンバーとして追記する
        if compressed_path.exists() is True:
            shutil.copyfile(compressed_path, temporary_path)
        else:
            temporary_path.unlink(missing_ok=True)
        with working_path.open('rb') as source_file, gzip.open(temporary_path, 'ab') as compressed_file:
            shutil.copyfileobj(source_file, compressed_file)
        temporary_path.replace(compressed_path)
    except OSError:
        # 書きかけの一時ファイルがディスクを消費し続けないよう削除する
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False

    # 圧縮済みアーカイブが完成したので、元のファイルを削除する
    ## ここで失敗を返すと同じ内容が再び追記されてしまうため、削除に失敗しても圧縮自体は成功扱いとする
    try:
        working_path.unlink()
    except OSError:
        pass

    # Docker 上のサーバープロセスは root で実行されるため、一般ユーザー権限でも閲覧・削除できるよう権限を緩める
    try:
        compressed_path.chmod(0o666)
    except (NotImplementedError, OSError):
        pass
    return True


def RecoverInterruptedArchiveLogs(retention_days: int | None, log_path: Path = KONOMITV_SERVER_LOG_PATH) -> None:
    """
    圧縮中にプロセスが強制終了されて残ったファイルを回収する。

    残ったファイルは通常のアーカイブの命名規則に一致せず、CleanupOldArchiveLogs() の対象にならないため、
    ここで回収しないと未圧縮のまま永久にディスクを消費し続ける。
    稼働中に呼び出すと、別のハンドラーが圧縮している最中のファイルを横取りしかねないため、必ずサーバーの起動時にのみ呼び出すこと。

    Args:
        retention_days (int | None): アーカイブ保持日数。None の場合は無期限保持 (圧縮の再試行のみ行う)。
        log_path (Path): 回収対象のアーカイブのローテーション元のログファイルのパス (省略時はサーバーログ)
    """

    # アーカイブディレクトリがまだ存在しない場合は、対象がないため即終了する
    if LOGS_ARCHIVES_DIR.exists() is False:
        return

    archive_file_pattern = GetArchiveFilePattern(log_path)

    # 書きかけの圧縮済みアーカイブは不完全なため削除する (元のファイルは .compressing として残っている)
    for temporary_path in LOGS_ARCHIVES_DIR.glob(f'{log_path.stem}.*{ARCHIVE_TEMPORARY_SUFFIX}'):
        if archive_file_pattern.match(temporary_path.name.removesuffix(ARCHIVE_TEMPORARY_SUFFIX)) is None:
            continue
        try:
            temporary_path.unlink()
        except OSError:
            continue

    # 保持日数が無効（未設定または 0 以下）の場合は、安全のため削除処理を行わない
    delete_before_date = None
    if retention_days is not None and retention_days >= 1:
        delete_before_date = timezone.now().date() - timedelta(days=retention_days)

    for working_path in sorted(LOGS_ARCHIVES_DIR.glob(f'{log_path.stem}.*{ARCHIVE_COMPRESSING_SUFFIX}')):
        # 命名規則から外れるファイルは、他用途の可能性があるため触らない
        archive_name = working_path.name.removesuffix(ARCHIVE_COMPRESSING_SUFFIX)
        match = archive_file_pattern.match(archive_name)
        if match is None or match.group(2) is not None:
            continue
        try:
            archive_date = datetime.strptime(match.group(1), '%Y%m%d').date()
        except ValueError:
            continue

        # 保存期間を超えたものは、時間のかかる圧縮を行わずにそのまま削除する
        if delete_before_date is not None and archive_date < delete_before_date:
            try:
                working_path.unlink()
            except OSError:
                pass
            continue

        # 以前のバージョンでは圧縮済みアーカイブへ直接書き込んでいたため、中断されると末尾の欠けた gzip が残っている
        ## 壊れた gzip に追記すると以降の内容を展開できなくなるので、最後まで展開できなければ削除して作り直す
        compressed_path = working_path.with_name(archive_name + ARCHIVE_COMPRESSED_SUFFIX)
        try:
            if compressed_path.exists() is True:
                try:
                    with gzip.open(compressed_path, 'rb') as compressed_file:
                        while compressed_file.read(1024 * 1024):
                            pass
                except (EOFError, gzip.BadGzipFile, zlib.error):
                    compressed_path.unlink()
        except OSError:
            continue

        # 失敗した場合は .compressing のまま残し、次回起動時に再試行する
        CompressWorkingFile(working_path, compressed_path)


def CleanupOldArchiveLogs(retention_days: int | None, log_path: Path = KONOMITV_SERVER_LOG_PATH) -> None:
    """
    古いアーカイブログを gzip 圧縮し、保存期間を超えたアーカイブログを削除する。

    前日分のアーカイブは、まだ他のハンドラーがローテーション中である可能性と、
    直近のログを手軽に閲覧できるようにするため、圧縮せずに残す。

    Args:
        retention_days (int | None): アーカイブ保持日数。None の場合は無期限保持 (圧縮のみ行う)。
        log_path (Path): クリーンアップ対象のアーカイブのローテーション元のログファイルのパス (省略時はサーバーログ)
    """

    # アーカイブディレクトリがまだ存在しない場合は、対象がないため即終了する
    if LOGS_ARCHIVES_DIR.exists() is False:
        return

    # JST 基準で圧縮・削除の閾値を算出する
    ## 例: retention_days=30 の場合、30 日より前の日付ファイルのみ削除する
    ## 前日より前の日付の未圧縮ファイルのみ圧縮する
    today_in_jst = timezone.now().date()
    compress_before_date = today_in_jst - timedelta(days=1)
    # 保持日数が無効（未設定または 0 以下）の場合は、安全のため削除処理を行わない
    delete_before_date = None
    if retention_days is not None and retention_days >= 1:
        delete_before_date = today_in_jst - timedelta(days=retention_days)

    # 命名規則に一致するアーカイブファイルのみを対象にクリーンアップする
    archive_file_pattern = GetArchiveFilePattern(log_path)
    for archive_path in sorted(LOGS_ARCHIVES_DIR.glob(f'{log_path.stem}.*')):
        match = archive_file_pattern.match(archive_path.name)

        # 命名規則から外れるファイルは、他用途の可能性があるため触らない
        if match is None:
            continue

        try:
            archive_date = datetime.strptime(match.group(1), '%Y%m%d').date()
        except ValueError:
            # 日付として解釈できないファイル名は安全のためスキップする
            continue

        # 保存期間を超えたアーカイブは、圧縮の有無にかかわらず削除する
        if delete_before_date is not None and archive_date < delete_before_date:
            try:
                archive_path.unlink()
            # パーミッション等で削除できない場合でも、他ファイルのクリーンアップは継続する
            except OSError:
                pass
            continue

        # 前日より前の未圧縮アーカイブは gzip 圧縮してサイズを削減する
        is_compressed = match.group(2) is not None
        if is_compressed is False and archive_date < compress_before_date:
            CompressArchiveLog(archive_path)


def CleanupOldEncoderLogs(retention_days: int | None = ENCODER_LOG_RETENTION_DAYS) -> None:
    """
    保存期間を超えたエンコーダーログ (KonomiTV-Encoder-*.log) を削除する。

    エンコーダーログはデバッグ用設定 (debug_encoder) が有効な場合にライブストリームごとに作成され、
    削除されないまま増え続けるため、最終更新日時が保持日数より古いものを削除する。

    Args:
        retention_days (int | None): 保持日数。None または 0 以下の場合は削除しない。
    """

    # 保持日数が無効な場合は、安全のため削除処理を行わない
    if retention_days is None or retention_days < 1:
        return

    # ログディレクトリがまだ存在しない場合は、削除対象がないため即終了する
    if LOGS_DIR.exists() is False:
        return

    delete_before_timestamp = time.time() - retention_days * 24 * 60 * 60
    for encoder_log_path in LOGS_DIR.glob('KonomiTV-Encoder-*.log'):
        try:
            if encoder_log_path.stat().st_mtime < delete_before_timestamp:
                encoder_log_path.unlink()
        # パーミッション等で削除できない場合でも、他ファイルのクリーンアップは継続する
        except OSError:
            continue


def SplitServerLogByDate() -> None:
    """
    起動時にサーバーログを日付単位で分割する。

    サーバーログ内の各行を、行頭の日付プレフィックスに基づいて振り分ける。
    スタックトレースなど日付を持たない行は、直前に出現した日付と同じファイルへ書き出す。
    分割の成否にかかわらず、処理の最後に期限切れアーカイブのクリーンアップを実行する。
    """

    def PrintBootstrapLog(level: Literal['INFO', 'WARNING', 'ERROR'], message: str) -> None:
        """
        ロガー初期化前のフェーズで、Uvicorn 形式に寄せたログを標準エラー出力に出力する。

        Args:
            level (Literal['INFO', 'WARNING', 'ERROR']): ログレベル
            message (str): 出力するログメッセージ
        """

        # ロガー初期化前でも既存ログに近い見た目で観測できるよう、JST タイムスタンプ付きで出力する
        now_in_jst = timezone.now()
        date_time_str = now_in_jst.strftime('%Y/%m/%d %H:%M:%S')
        timestamp = f'{date_time_str}.{now_in_jst.microsecond // 1000:03d}'
        level_prefix = f'{level.upper()}:'.ljust(10)
        print(f'[{timestamp}] {level_prefix} {message}', file=sys.stderr)

    # 分割処理で使用する一時ファイルのパス
    ## 例外時のクリーンアップで参照するため、try ブロックの外で宣言する
    today_temp_path: Path | None = None

    try:
        # ======== Phase 1: 分割が必要かの事前判定 ========

        # ログファイルが存在しない場合は分割不要
        if KONOMITV_SERVER_LOG_PATH.exists() is False:
            return

        # ファイルサイズの取得を試みる
        ## サイズ取得に失敗する環境（権限不足・I/O エラー等）では分割処理を諦めて起動継続を優先する
        try:
            file_size = KONOMITV_SERVER_LOG_PATH.stat().st_size
        except OSError as ex:
            PrintBootstrapLog('ERROR', f'Failed to get server log file size: {ex}. Skip log split.')
            return

        # 空ファイルであれば分割対象は存在しない
        if file_size == 0:
            return

        # ======== Phase 2: 高速パス判定 ========

        # ログ本文に含まれる日付表記に合わせて、比較用の今日の日付文字列を JST で生成する
        today_str = timezone.now().date().strftime('%Y/%m/%d')

        # ログの先頭で最初に見つかる日付行が今日であれば、全行が今日のログとみなして分割をスキップする
        ## 通常の運用ではほとんどの起動がこのパスを通るため、全行パースのコストを回避できる
        try:
            with KONOMITV_SERVER_LOG_PATH.open(encoding='utf-8', errors='replace') as source_file:
                for source_line in source_file:
                    match = LOG_DATE_PATTERN.match(source_line)
                    # 最初に見つかった日付行のみで判定し、今日の日付であれば分割不要と判断する
                    if match is not None:
                        if match.group(1) == today_str:
                            return
                        break
        # 高速判定が失敗しても、分割本体を試せば復旧できるため WARNING のみに留める
        except OSError as ex:
            PrintBootstrapLog(
                'WARNING',
                f'Failed to pre-scan server log for fast path: {ex}. Continue full split.',
            )

        # ======== Phase 3: 日付別分割の実行 ========

        PrintBootstrapLog(
            'INFO',
            f'Splitting server log by date (file size: {file_size / 1024 / 1024:.1f} MB)...',
        )

        archive_entry_counts: dict[str, int] = {}
        archived_paths: set[Path] = set()

        try:
            # 複数ファイル（入力ログ・一時ファイル・複数アーカイブ）を安全に扱うため ExitStack を使う
            with ExitStack() as exit_stack:
                # 元のログファイルを読み取り用に開く
                source_file = exit_stack.enter_context(
                    KONOMITV_SERVER_LOG_PATH.open(encoding='utf-8', errors='replace'),
                )

                # 今日分のログを書き出す一時ファイルを作成する
                ## 分割完了後にアトミックに本体ログへ置換するため、同じディレクトリに一時ファイルを生成する
                today_temp_file = exit_stack.enter_context(
                    tempfile.NamedTemporaryFile(
                        mode='w',
                        encoding='utf-8',
                        dir=KONOMITV_SERVER_LOG_PATH.parent,
                        prefix='.KonomiTV-Server.today.',
                        suffix='.log.tmp',
                        delete=False,
                    ),
                )
                today_temp_path = Path(today_temp_file.name)

                # 日付ごとのアーカイブファイルハンドルを遅延生成するための辞書
                archive_files: dict[str, TextIO] = {}

                # current_date は「直近で観測した日付プレフィックス」を保持する
                ## スタックトレース行のような日付無し行も直前日付へ帰属できるようにする
                current_date: str | None = None

                # -------- ログ行の振り分けループ --------

                for source_line in source_file:
                    match = LOG_DATE_PATTERN.match(source_line)

                    # 日付プレフィックスを持つ行で帰属先日付を更新する
                    if match is not None:
                        current_date = match.group(1)

                    # 今日の日付の行、または日付が未確定の先頭行は今日分として扱う
                    if current_date is None or current_date == today_str:
                        today_temp_file.write(source_line)
                        continue

                    # 過去日付の行をアーカイブファイルに書き出す
                    date_key = current_date.replace('/', '')
                    archive_file = archive_files.get(date_key)

                    # 日付ごとのアーカイブファイルハンドルは初回アクセス時に遅延生成する
                    if archive_file is None:
                        archive_file_path = GetArchiveFilePath(date_key, KONOMITV_SERVER_LOG_PATH)
                        LOGS_ARCHIVES_DIR.mkdir(parents=True, exist_ok=True)
                        archive_file = exit_stack.enter_context(archive_file_path.open('a', encoding='utf-8'))
                        archive_files[date_key] = archive_file
                        archived_paths.add(archive_file_path)

                    # アーカイブファイルに行を書き出す
                    archive_file.write(source_line)

                    # 日付プレフィックスを持つ行のみエントリとしてカウントする
                    ## スタックトレース等の継続行はカウントに含めない
                    if match is not None:
                        archive_entry_counts[date_key] = archive_entry_counts.get(date_key, 0) + 1

            # -------- ExitStack を抜けてすべてのファイルハンドルが閉じられた後の後処理 --------

            # 分割対象がなかった場合は一時ファイルを削除して終了
            if len(archived_paths) == 0:
                if today_temp_path is not None and today_temp_path.exists() is True:
                    today_temp_path.unlink()
                return

            # 今日分の一時ファイルを本体ログへアトミックに置換する
            if today_temp_path is not None:
                today_temp_path.replace(KONOMITV_SERVER_LOG_PATH)

            # ログファイルとアーカイブ側の権限を緩める
            ## Docker 上のサーバープロセスは root で実行されるため、一般ユーザー権限ではログの閲覧・削除ができない問題への対策
            # ディレクトリにはトラバーサルに必要な x ビットを含む 0o777 を付与する
            try:
                LOGS_ARCHIVES_DIR.chmod(0o777)
            except (NotImplementedError, OSError):
                pass
            # アーカイブファイルには x ビット不要のため 0o666 を付与する
            for archived_path in archived_paths:
                try:
                    archived_path.chmod(0o666)
                # 権限変更に失敗しても分割そのものは成功扱いとする
                except (NotImplementedError, OSError):
                    continue

            # 分割結果のサマリーをログ出力する
            archived_dates = sorted(archive_entry_counts.keys())
            if len(archived_dates) > 0:
                archived_summary = ', '.join(
                    f'{date_key} ({archive_entry_counts[date_key]} entries)' for date_key in archived_dates
                )
                PrintBootstrapLog(
                    'INFO',
                    f'Successfully split server log into {len(archived_dates)} archive(s): {archived_summary}',
                )

        # 分割全体で予期しない例外が起きた場合は、起動継続を優先してエラーのみ出力する
        ## 途中生成した一時ファイルが残ると次回処理のノイズになるため、可能な限り削除する
        except Exception as ex:
            PrintBootstrapLog('ERROR', f'Failed to split server log by date: {ex}')
            traceback.print_exc()
            if today_temp_path is not None and today_temp_path.exists() is True:
                try:
                    today_temp_path.unlink()
                except OSError:
                    pass

    # 分割の成否にかかわらず、中断された圧縮の回収と期限切れアーカイブのクリーンアップを最後に実行する
    finally:
        RecoverInterruptedArchiveLogs(SERVER_LOG_ARCHIVE_RETENTION_DAYS)
        CleanupOldArchiveLogs(SERVER_LOG_ARCHIVE_RETENTION_DAYS)
