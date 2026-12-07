from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar


# MPEG-TS パケットの同期バイトとパケットサイズ
TS_SYNC_BYTE = 0x47
TS_PACKET_SIZE = 188

# ヌルパケットの PID (ドロップ・スクランブルの集計対象外)
NULL_PACKET_PID = 0x1FFF


def _CreateCRC32Table() -> list[int]:
    """
    MPEG-2 の PSI セクションで使われる CRC32 (多項式 0x04C11DB7、反転なし) の計算テーブルを生成する。

    Returns:
        list[int]: 256 要素の CRC32 計算テーブル
    """

    table: list[int] = []
    for index in range(256):
        crc = index << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) if (crc & 0x80000000) else (crc << 1)
        table.append(crc & 0xFFFFFFFF)
    return table


_CRC32_TABLE = _CreateCRC32Table()


def CalculateCRC32MPEG2(data: bytes) -> int:
    """
    MPEG-2 の PSI セクション向けの CRC32 を計算する。
    CRC32 フィールドを含むセクション全体を渡すと、正しいセクションであれば 0 が返る。

    Args:
        data (bytes): CRC を計算するバイト列

    Returns:
        int: CRC32 の値
    """

    crc = 0xFFFFFFFF
    for byte in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC32_TABLE[((crc >> 24) ^ byte) & 0xFF]
    return crc


@dataclass(slots=True)
class TSPIDErrorCount:
    """
    1 つの PID についての受信パケット数とエラー数の集計値。
    """

    # 受信したパケットの総数
    total: int = 0
    # 連続性指標 (continuity_counter) の不連続から検出したドロップ数
    drop: int = 0
    # transport_error_indicator が立っていたパケット数
    error: int = 0
    # スクランブル (transport_scrambling_control != 0) が解除されていなかったパケット数
    scramble: int = 0


@dataclass(frozen=True, slots=True)
class RecordingErrorSummary:
    """
    録画ファイル全体のドロップ・エラー・スクランブルの集計値。
    """

    # 全 PID のドロップ数の合計
    drop_count: int
    # 全 PID のエラーパケット数の合計 (EDCB の .err には記録されないため、不明な場合は None)
    error_count: int | None
    # 全 PID のスクランブルパケット数の合計
    scramble_count: int


class TSRecordingProcessor:
    """
    録画中の MPEG-TS ストリームを 1 パケットずつ検査し、ドロップ・エラー・スクランブルを集計しつつ、
    必要に応じて字幕・データ放送のストリームを取り除いて出力するクラス。
    """

    # ARIB STD-B10 / TR-B14 におけるコンポーネントタグの範囲
    ## 字幕 (0x30-0x37) と文字スーパー (0x38-0x3F)
    CAPTION_COMPONENT_TAG_RANGE: ClassVar[range] = range(0x30, 0x40)
    ## データ放送 (0x40-0x7F)
    DATA_BROADCASTING_COMPONENT_TAG_RANGE: ClassVar[range] = range(0x40, 0x80)

    # PMT の stream_type
    ## 字幕・文字スーパー・データ放送の一部は独立 PES (0x06) で送られる
    STREAM_TYPE_PRIVATE_PES: ClassVar[int] = 0x06
    ## データ放送のデータカルーセル・イベントメッセージは DSM-CC (0x0D) で送られる
    STREAM_TYPE_DSMCC: ClassVar[int] = 0x0D


    def __init__(self, remove_caption: bool = False, remove_data_broadcasting: bool = False) -> None:
        """
        TSRecordingProcessor を初期化する。

        Args:
            remove_caption (bool): 字幕・文字スーパーのストリームを取り除くかどうか
            remove_data_broadcasting (bool): データ放送のストリームを取り除くかどうか
        """

        # 取り除くストリームの種別
        ## process() で PMT を書き換えるか、パケットをそのまま通すかの判定に使う
        self.remove_caption = remove_caption
        self.remove_data_broadcasting = remove_data_broadcasting
        # いずれかのストリームを取り除く必要があるか
        ## False の場合は入力パケットを一切加工せずにそのまま出力する (集計のみ行う)
        self.is_filter_enabled = remove_caption is True or remove_data_broadcasting is True

        # PID ごとの集計値と、直前に受信したパケットの連続性指標
        ## process() / getErrorCounts() / writeErrorLog() から参照される
        self.pid_counts: dict[int, TSPIDErrorCount] = {}
        self._last_continuity_counters: dict[int, int] = {}
        # 同期が外れて読み飛ばしたバイト数 (受信状態の参考情報としてログに残す)
        self.resync_skipped_bytes = 0

        # 前回の process() で 1 パケットに満たず持ち越したデータ
        ## Mirakurun からのチャンクはパケット境界に揃っているとは限らないため、次のチャンクと連結して処理する
        self._remainder = b''

        # PAT から取得した PMT の PID の集合
        ## PMT の PID が分かるまでは、取り除くべきストリームを判定できない
        self._pmt_pids: set[int] = set()
        # 直近の PMT から判定した、取り除くストリームの PID の集合
        self._removed_pids: set[int] = set()
        # PMT の PID ごとの、組み立て途中のセクションのバイト列 (先頭パケット受信前は None)
        self._pmt_section_buffers: dict[int, bytearray | None] = {}
        # 書き換えた PMT を出力する際の連続性指標 (PMT の PID ごと)
        self._pmt_output_continuity_counters: dict[int, int] = {}
        # PID ごとの、名前の表示に使う情報 (PMT の stream_type から推定)
        ## .err ファイルの Info 欄に出力する
        self._pid_descriptions: dict[int, str] = {0x0000: 'PAT', 0x0010: 'NIT', 0x0011: 'SDT/BAT', 0x0012: 'EIT', 0x0014: 'TDT/TOT'}


    def process(self, chunk: bytes) -> bytes:
        """
        受信したチャンクを処理し、録画ファイルへ書き込むべきデータを返す。

        Args:
            chunk (bytes): Mirakurun から受信したデータ (パケット境界に揃っている必要はない)

        Returns:
            bytes: 録画ファイルへ書き込むデータ (取り除くストリームがない場合は入力と同じ内容)
        """

        data = self._remainder + chunk if self._remainder else chunk
        data_length = len(data)
        output = bytearray()
        offset = 0
        # 出力にそのまま含める連続したパケット範囲の開始位置
        ## パケットを 1 つずつコピーすると遅いため、取り除くパケットが現れるまでの範囲をまとめてコピーする
        run_start = 0

        while offset + TS_PACKET_SIZE <= data_length:
            # 同期バイトが見つからない場合は、次の同期バイトまで読み飛ばす
            ## 読み飛ばしたバイトも録画ファイルにはそのまま残し、録画内容自体は改変しない
            if data[offset] != TS_SYNC_BYTE:
                next_sync = data.find(bytes((TS_SYNC_BYTE,)), offset + 1)
                if next_sync == -1:
                    self.resync_skipped_bytes += data_length - offset
                    offset = data_length
                    break
                self.resync_skipped_bytes += next_sync - offset
                offset = next_sync
                continue

            header1 = data[offset + 1]
            header2 = data[offset + 2]
            header3 = data[offset + 3]
            pid = ((header1 & 0x1F) << 8) | header2

            # ドロップ・エラー・スクランブルを集計する
            ## 字幕・データ放送を取り除く場合も、受信状態を正しく反映するため取り除く前のパケットで集計する
            self.__countPacket(data, offset, pid, header1, header3)

            # 取り除くストリームがない場合は、PAT/PMT の解析も含めて何もせず次のパケットへ進む
            if self.is_filter_enabled is False:
                offset += TS_PACKET_SIZE
                continue

            if pid == 0x0000:
                self.__parsePAT(data, offset, header1, header3)
            elif pid in self._pmt_pids:
                # PMT は取り除くストリームを除いたセクションに書き換えて出力するため、元のパケットは出力しない
                output += data[run_start:offset]
                rewritten_packets = self.__processPMTPacket(data, offset, pid, header1, header3)
                if rewritten_packets is not None:
                    output += rewritten_packets
                offset += TS_PACKET_SIZE
                run_start = offset
                continue
            elif pid in self._removed_pids:
                # 取り除くストリームのパケットは出力しない
                output += data[run_start:offset]
                offset += TS_PACKET_SIZE
                run_start = offset
                continue

            offset += TS_PACKET_SIZE

        # 処理しきれなかった 1 パケット未満の末尾は、次回のチャンクと連結するため持ち越す
        output += data[run_start:offset]
        self._remainder = data[offset:]
        return bytes(output)


    def flush(self) -> bytes:
        """
        持ち越していた 1 パケット未満の末尾データを返す (録画終了時に呼び出す)。

        Returns:
            bytes: 録画ファイルの末尾に書き込むデータ
        """

        remainder = self._remainder
        self._remainder = b''
        return remainder


    def getErrorSummary(self) -> RecordingErrorSummary:
        """
        全 PID のドロップ・エラー・スクランブルの合計を返す。

        Returns:
            RecordingErrorSummary: 録画全体の集計値
        """

        return RecordingErrorSummary(
            drop_count = sum(count.drop for count in self.pid_counts.values()),
            error_count = sum(count.error for count in self.pid_counts.values()),
            scramble_count = sum(count.scramble for count in self.pid_counts.values()),
        )


    def writeErrorLog(self, error_log_path: Path) -> None:
        """
        PID ごとの集計値を、EDCB の .err ファイルと互換性のある形式で書き出す。
        EDCB で録画したファイルと同じ方法でドロップ数を読み取れるようにするため、行の形式を合わせている。

        Args:
            error_log_path (Path): 書き出す .err ファイルのパス (例: hoge.m2ts.err)
        """

        lines: list[str] = []
        for pid in sorted(self.pid_counts):
            count = self.pid_counts[pid]
            description = self._pid_descriptions.get(pid, '')
            lines.append(
                f'PID: 0x{pid:04X}  Total:{count.total:9d}  Drop:{count.drop:9d}  '
                f'Scramble: {count.scramble:9d}  {description}'.rstrip()
            )
        summary = self.getErrorSummary()
        lines.append('')
        # EDCB の形式にはない、KonomiTV が独自に集計したエラーパケット数と同期外れのバイト数
        lines.append(f'TransportError: {summary.error_count}')
        lines.append(f'ResyncSkippedBytes: {self.resync_skipped_bytes}')
        error_log_path.write_text('\r\n'.join(lines) + '\r\n', encoding='utf-8')


    def __countPacket(self, data: bytes, offset: int, pid: int, header1: int, header3: int) -> None:
        """
        1 パケット分のドロップ・エラー・スクランブルを集計する。

        Args:
            data (bytes): パケットを含むバイト列
            offset (int): パケットの先頭位置
            pid (int): パケットの PID
            header1 (int): TS ヘッダーの 2 バイト目
            header3 (int): TS ヘッダーの 4 バイト目
        """

        # ヌルパケットは内容を持たないため集計しない
        if pid == NULL_PACKET_PID:
            return

        count = self.pid_counts.get(pid)
        if count is None:
            count = self.pid_counts[pid] = TSPIDErrorCount()
        count.total += 1

        # transport_error_indicator が立っているパケットは、内容 (連続性指標を含む) を信用できないため以降の判定をしない
        if header1 & 0x80:
            count.error += 1
            return

        # スクランブルが解除されていないパケットを集計する
        if header3 & 0xC0:
            count.scramble += 1

        # 連続性指標はペイロードを持つパケットでのみ増加するため、アダプテーションフィールドのみのパケットは判定しない
        adaptation_field_control = (header3 >> 4) & 0x03
        continuity_counter = header3 & 0x0F
        if adaptation_field_control & 0x01 == 0:
            return

        last_continuity_counter = self._last_continuity_counters.get(pid)
        self._last_continuity_counters[pid] = continuity_counter
        if last_continuity_counter is None:
            return

        # discontinuity_indicator が立っている場合は、送出側が意図的に不連続にしているためドロップとはみなさない
        if adaptation_field_control & 0x02 and data[offset + 4] > 0 and data[offset + 5] & 0x80:
            return

        # 同じ連続性指標が続くのは重複パケット (規格上 1 回まで許される) なのでドロップとはみなさない
        if continuity_counter == last_continuity_counter:
            return
        if continuity_counter != ((last_continuity_counter + 1) & 0x0F):
            count.drop += 1


    def __parsePAT(self, data: bytes, offset: int, header1: int, header3: int) -> None:
        """
        PAT パケットから PMT の PID を取得する。
        Mirakurun のサービスストリームでは PAT は 1 パケットに収まるため、先頭パケットのセクションのみを解析する。

        Args:
            data (bytes): パケットを含むバイト列
            offset (int): パケットの先頭位置
            header1 (int): TS ヘッダーの 2 バイト目
            header3 (int): TS ヘッダーの 4 バイト目
        """

        payload = self.__getPayload(data, offset, header3)
        # payload_unit_start_indicator が立っていないパケット・エラーパケットは解析しない
        if payload is None or (header1 & 0x40) == 0 or (header1 & 0x80):
            return
        pointer_field = payload[0]
        section = payload[1 + pointer_field:]
        if len(section) < 8 or section[0] != 0x00:
            return
        section_length = ((section[1] & 0x0F) << 8) | section[2]
        if len(section) < 3 + section_length or CalculateCRC32MPEG2(section[:3 + section_length]) != 0:
            return

        pmt_pids: set[int] = set()
        # program_number (2 バイト) + PID (2 バイト) の繰り返し。末尾 4 バイトは CRC32
        for program_offset in range(8, 3 + section_length - 4, 4):
            program_number = (section[program_offset] << 8) | section[program_offset + 1]
            program_pid = ((section[program_offset + 2] & 0x1F) << 8) | section[program_offset + 3]
            # program_number が 0 のエントリは NIT の PID なので除外する
            if program_number != 0:
                pmt_pids.add(program_pid)
        self._pmt_pids = pmt_pids
        for pmt_pid in pmt_pids:
            self._pid_descriptions[pmt_pid] = 'PMT'


    def __processPMTPacket(self, data: bytes, offset: int, pid: int, header1: int, header3: int) -> bytes | None:
        """
        PMT パケットを組み立て、セクションが揃ったら取り除くストリームを除いた PMT のパケット列を返す。

        Args:
            data (bytes): パケットを含むバイト列
            offset (int): パケットの先頭位置
            pid (int): PMT の PID
            header1 (int): TS ヘッダーの 2 バイト目
            header3 (int): TS ヘッダーの 4 バイト目

        Returns:
            bytes | None: 書き換えた PMT のパケット列 (セクションがまだ揃っていない場合は None)
        """

        payload = self.__getPayload(data, offset, header3)
        if payload is None or (header1 & 0x80):
            return None

        # payload_unit_start_indicator が立っているパケットから新しいセクションの組み立てを始める
        if header1 & 0x40:
            pointer_field = payload[0]
            buffer = bytearray(payload[1 + pointer_field:])
        else:
            existing_buffer = self._pmt_section_buffers.get(pid)
            # 先頭パケットを受信していない途中のパケットは捨てる
            if existing_buffer is None:
                return None
            buffer = existing_buffer
            buffer += payload
        self._pmt_section_buffers[pid] = buffer

        if len(buffer) < 3:
            return None
        section_length = ((buffer[1] & 0x0F) << 8) | buffer[2]
        if len(buffer) < 3 + section_length:
            return None

        # セクションが揃ったので、次のセクションに備えてバッファを空にする
        section = bytes(buffer[:3 + section_length])
        self._pmt_section_buffers[pid] = None
        if section[0] != 0x02 or CalculateCRC32MPEG2(section) != 0:
            return None

        rewritten_section = self.__rewritePMTSection(section)
        return self.__packetizeSection(pid, rewritten_section)


    def __rewritePMTSection(self, section: bytes) -> bytes:
        """
        PMT セクションから取り除くストリームのエントリを除き、CRC32 を計算し直したセクションを返す。
        あわせて、取り除くストリームの PID の集合を更新する。

        Args:
            section (bytes): CRC32 が正しい PMT セクション

        Returns:
            bytes: 書き換えた PMT セクション
        """

        section_length = ((section[1] & 0x0F) << 8) | section[2]
        program_info_length = ((section[10] & 0x0F) << 8) | section[11]
        es_loop_start = 12 + program_info_length
        es_loop_end = 3 + section_length - 4

        kept_entries = bytearray()
        removed_pids: set[int] = set()
        es_offset = es_loop_start
        while es_offset + 5 <= es_loop_end:
            stream_type = section[es_offset]
            elementary_pid = ((section[es_offset + 1] & 0x1F) << 8) | section[es_offset + 2]
            es_info_length = ((section[es_offset + 3] & 0x0F) << 8) | section[es_offset + 4]
            entry_end = es_offset + 5 + es_info_length
            if entry_end > es_loop_end:
                break

            # ストリーム識別記述子 (タグ 0x52) からコンポーネントタグを取得する
            component_tag: int | None = None
            descriptor_offset = es_offset + 5
            while descriptor_offset + 2 <= entry_end:
                descriptor_tag = section[descriptor_offset]
                descriptor_length = section[descriptor_offset + 1]
                if descriptor_tag == 0x52 and descriptor_length >= 1:
                    component_tag = section[descriptor_offset + 2]
                descriptor_offset += 2 + descriptor_length

            if self.__shouldRemoveStream(stream_type, component_tag) is True:
                removed_pids.add(elementary_pid)
            else:
                kept_entries += section[es_offset:entry_end]
            self._pid_descriptions[elementary_pid] = self.__describeStream(stream_type, component_tag)
            es_offset = entry_end

        self._removed_pids = removed_pids

        # 取り除いたエントリの分だけ section_length を縮めたセクションを組み立て、CRC32 を付け直す
        body = bytearray(section[:es_loop_start]) + kept_entries
        new_section_length = len(body) - 3 + 4
        body[1] = (body[1] & 0xF0) | ((new_section_length >> 8) & 0x0F)
        body[2] = new_section_length & 0xFF
        crc = CalculateCRC32MPEG2(bytes(body))
        return bytes(body) + crc.to_bytes(4, 'big')


    def __shouldRemoveStream(self, stream_type: int, component_tag: int | None) -> bool:
        """
        PMT のエントリが、取り除く対象のストリームかどうかを判定する。

        Args:
            stream_type (int): PMT の stream_type
            component_tag (int | None): ストリーム識別記述子のコンポーネントタグ

        Returns:
            bool: 取り除く対象であれば True
        """

        # データ放送のデータカルーセル・イベントメッセージ
        if self.remove_data_broadcasting is True:
            if stream_type == self.STREAM_TYPE_DSMCC:
                return True
            if (stream_type == self.STREAM_TYPE_PRIVATE_PES and component_tag is not None and
                component_tag in self.DATA_BROADCASTING_COMPONENT_TAG_RANGE):
                return True
        # 字幕・文字スーパー
        if self.remove_caption is True:
            if (stream_type == self.STREAM_TYPE_PRIVATE_PES and component_tag is not None and
                component_tag in self.CAPTION_COMPONENT_TAG_RANGE):
                return True
        return False


    def __describeStream(self, stream_type: int, component_tag: int | None) -> str:
        """
        .err ファイルの Info 欄に出力する、ストリームの種別名を返す。

        Args:
            stream_type (int): PMT の stream_type
            component_tag (int | None): ストリーム識別記述子のコンポーネントタグ

        Returns:
            str: ストリームの種別名
        """

        if stream_type == 0x02:
            return 'MPEG2 VIDEO'
        if stream_type == 0x1B:
            return 'H.264 VIDEO'
        if stream_type == 0x24:
            return 'H.265 VIDEO'
        if stream_type == 0x0F:
            return 'AAC AUDIO'
        if stream_type == self.STREAM_TYPE_DSMCC:
            return 'DATA'
        if stream_type == self.STREAM_TYPE_PRIVATE_PES and component_tag is not None:
            if component_tag in self.CAPTION_COMPONENT_TAG_RANGE:
                return 'CAPTION'
            if component_tag in self.DATA_BROADCASTING_COMPONENT_TAG_RANGE:
                return 'DATA'
        return f'stream_type 0x{stream_type:02X}'


    def __packetizeSection(self, pid: int, section: bytes) -> bytes:
        """
        PSI セクションを TS パケット列に分割する (余りは 0xFF で埋める)。

        Args:
            pid (int): 出力するパケットの PID
            section (bytes): PSI セクション

        Returns:
            bytes: TS パケット列
        """

        packets = bytearray()
        # 先頭パケットは pointer_field (0x00) を付けてセクションを格納する
        remaining = b'\x00' + section
        is_first_packet = True
        while remaining:
            payload = remaining[:TS_PACKET_SIZE - 4]
            remaining = remaining[TS_PACKET_SIZE - 4:]
            continuity_counter = self._pmt_output_continuity_counters.get(pid, 0)
            self._pmt_output_continuity_counters[pid] = (continuity_counter + 1) & 0x0F
            header = bytes((
                TS_SYNC_BYTE,
                (0x40 if is_first_packet else 0x00) | ((pid >> 8) & 0x1F),
                pid & 0xFF,
                0x10 | continuity_counter,  # ペイロードのみ・スクランブルなし
            ))
            packets += header + payload + b'\xFF' * (TS_PACKET_SIZE - 4 - len(payload))
            is_first_packet = False
        return bytes(packets)


    @staticmethod
    def __getPayload(data: bytes, offset: int, header3: int) -> bytes | None:
        """
        TS パケットのペイロード部分を取り出す。

        Args:
            data (bytes): パケットを含むバイト列
            offset (int): パケットの先頭位置
            header3 (int): TS ヘッダーの 4 バイト目

        Returns:
            bytes | None: ペイロード (ペイロードを持たないパケットの場合は None)
        """

        adaptation_field_control = (header3 >> 4) & 0x03
        if adaptation_field_control & 0x01 == 0:
            return None
        payload_start = offset + 4
        if adaptation_field_control & 0x02:
            payload_start += 1 + data[offset + 4]
        packet_end = offset + TS_PACKET_SIZE
        if payload_start >= packet_end:
            return None
        return data[payload_start:packet_end]


# EDCB 互換の .err ファイルの PID ごとの行
## 例: PID: 0x0100  Total:  1234567  Drop:        0  Scramble:         0  MPEG2 VIDEO
ERROR_LOG_PID_LINE_PATTERN = re.compile(r'PID:\s*0x[0-9A-Fa-f]+\s+Total:\s*\d+\s+Drop:\s*(\d+)\s+Scramble:\s*(\d+)')
# KonomiTV が独自に追記するエラーパケット数の行
ERROR_LOG_TRANSPORT_ERROR_LINE_PATTERN = re.compile(r'^TransportError:\s*(\d+)', re.MULTILINE)
# KonomiTV が独自に追記する、同期バイトを見失って読み飛ばしたバイト数の行
ERROR_LOG_RESYNC_SKIPPED_BYTES_LINE_PATTERN = re.compile(r'^ResyncSkippedBytes:\s*(\d+)', re.MULTILINE)
# .err ファイルの PID ごとの行を、PID・パケット総数・ドロップ数・スクランブル数・ストリームの説明に分解する正規表現
## 説明 (例: "MPEG2 VIDEO", "ECM") は行末までの任意の文字列で、ない場合もある
ERROR_LOG_PID_DETAIL_LINE_PATTERN = re.compile(
    r'^PID:\s*0x([0-9A-Fa-f]+)\s+Total:\s*(\d+)\s+Drop:\s*(\d+)\s+Scramble:\s*(\d+)[ \t]*(.*?)\s*$',
    re.MULTILINE,
)


@dataclass(frozen=True, slots=True)
class RecordingErrorLogPID:
    """
    .err ファイルに記録された、1 つの PID のドロップ・スクランブルの集計値。
    """

    # PID
    pid: int
    # 受信したパケットの総数
    total: int
    # 連続性指標の不連続から検出したドロップ数
    drop: int
    # スクランブルが解除されていなかったパケット数
    scramble: int
    # ストリームの説明 (例: "MPEG2 VIDEO", "ECM"。記録されていない場合は空文字列)
    description: str


@dataclass(frozen=True, slots=True)
class RecordingErrorLogDetails:
    """
    .err ファイルに記録された、録画全体の集計値と PID ごとの内訳。
    """

    # 録画全体の集計値
    summary: RecordingErrorSummary
    # 同期バイトを見失って読み飛ばしたバイト数 (KonomiTV が出力した .err 以外では None)
    resync_skipped_bytes: int | None
    # PID ごとの内訳 (PID の昇順)
    pids: list[RecordingErrorLogPID]


def GetErrorLogPath(recorded_file_path: Path) -> Path:
    """
    録画ファイルに対応する .err ファイルのパスを返す (録画ファイルが hoge.ts なら hoge.ts.err)。

    Args:
        recorded_file_path (Path): 録画ファイルのパス

    Returns:
        Path: .err ファイルのパス
    """

    return recorded_file_path.with_name(recorded_file_path.name + '.err')


def ReadErrorLog(recorded_file_path: Path) -> RecordingErrorSummary | None:
    """
    録画ファイルに対応する .err ファイル (EDCB または KonomiTV が出力したもの) を読み、ドロップ数などの合計を返す。

    Args:
        recorded_file_path (Path): 録画ファイルのパス

    Returns:
        RecordingErrorSummary | None: 集計値 (.err ファイルがない・読めない・形式が異なる場合は None)
    """

    error_log_path = GetErrorLogPath(recorded_file_path)
    try:
        # EDCB の .err は Shift_JIS で書かれていることがあるが、集計に使う行は ASCII のみなので置換して読む
        text = error_log_path.read_bytes().decode('utf-8', errors='replace')
    except OSError:
        return None

    drop_count = 0
    scramble_count = 0
    matched_line_count = 0
    for match in ERROR_LOG_PID_LINE_PATTERN.finditer(text):
        drop_count += int(match.group(1))
        scramble_count += int(match.group(2))
        matched_line_count += 1

    # PID ごとの行が 1 行もない場合は、想定外の形式のファイルとみなす
    if matched_line_count == 0:
        return None

    transport_error_match = ERROR_LOG_TRANSPORT_ERROR_LINE_PATTERN.search(text)
    return RecordingErrorSummary(
        drop_count = drop_count,
        error_count = int(transport_error_match.group(1)) if transport_error_match is not None else None,
        scramble_count = scramble_count,
    )


def ReadErrorLogDetails(recorded_file_path: Path) -> RecordingErrorLogDetails | None:
    """
    録画ファイルに対応する .err ファイル (EDCB または KonomiTV が出力したもの) を読み、録画全体の集計値と PID ごとの内訳を返す。
    録画ファイル情報のダイアログで、どのストリームでドロップが発生したかを表示するために使う。

    Args:
        recorded_file_path (Path): 録画ファイルのパス

    Returns:
        RecordingErrorLogDetails | None: 集計値と内訳 (.err ファイルがない・読めない・形式が異なる場合は None)
    """

    error_log_path = GetErrorLogPath(recorded_file_path)
    try:
        # EDCB の .err は Shift_JIS で書かれていることがあるため、UTF-8 として読めない場合は Shift_JIS (CP932) として読む
        raw = error_log_path.read_bytes()
    except OSError:
        return None
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        text = raw.decode('cp932', errors='replace')

    # PID ごとの行を分解する
    pids: list[RecordingErrorLogPID] = []
    for match in ERROR_LOG_PID_DETAIL_LINE_PATTERN.finditer(text):
        pids.append(RecordingErrorLogPID(
            pid = int(match.group(1), 16),
            total = int(match.group(2)),
            drop = int(match.group(3)),
            scramble = int(match.group(4)),
            description = match.group(5),
        ))

    # PID ごとの行が 1 行もない場合は、想定外の形式のファイルとみなす
    if len(pids) == 0:
        return None

    transport_error_match = ERROR_LOG_TRANSPORT_ERROR_LINE_PATTERN.search(text)
    resync_skipped_bytes_match = ERROR_LOG_RESYNC_SKIPPED_BYTES_LINE_PATTERN.search(text)
    return RecordingErrorLogDetails(
        summary = RecordingErrorSummary(
            drop_count = sum(pid.drop for pid in pids),
            error_count = int(transport_error_match.group(1)) if transport_error_match is not None else None,
            scramble_count = sum(pid.scramble for pid in pids),
        ),
        resync_skipped_bytes = int(resync_skipped_bytes_match.group(1)) if resync_skipped_bytes_match is not None else None,
        pids = sorted(pids, key=lambda pid: pid.pid),
    )
