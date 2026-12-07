import tempfile
import unittest
from pathlib import Path

from app.recording.TSRecordingProcessor import (
    TS_PACKET_SIZE,
    CalculateCRC32MPEG2,
    ReadErrorLog,
    ReadErrorLogDetails,
    TSRecordingProcessor,
)


PMT_PID = 0x01F0
VIDEO_PID = 0x0100
AUDIO_PID = 0x0110
CAPTION_PID = 0x0130
DATA_PID = 0x0140


def build_section(body: bytes) -> bytes:
    """
    CRC32 を付けた PSI セクションを組み立てる。

    Args:
        body (bytes): CRC32 を除くセクション (section_length は自動で設定する)。

    Returns:
        bytes: CRC32 付きのセクション。
    """

    section = bytearray(body)
    section_length = len(section) - 3 + 4
    section[1] = (section[1] & 0xF0) | ((section_length >> 8) & 0x0F)
    section[2] = section_length & 0xFF
    return bytes(section) + CalculateCRC32MPEG2(bytes(section)).to_bytes(4, 'big')


def build_packet(pid: int, payload: bytes, continuity_counter: int, payload_unit_start: bool = False,
                 scrambled: bool = False, transport_error: bool = False) -> bytes:
    """
    テスト用の TS パケットを組み立てる (余りは 0xFF で埋める)。

    Args:
        pid (int): PID。
        payload (bytes): ペイロード。
        continuity_counter (int): 連続性指標。
        payload_unit_start (bool): payload_unit_start_indicator を立てるか。
        scrambled (bool): スクランブル状態にするか。
        transport_error (bool): transport_error_indicator を立てるか。

    Returns:
        bytes: 188 バイトの TS パケット。
    """

    header1 = (0x80 if transport_error else 0) | (0x40 if payload_unit_start else 0) | ((pid >> 8) & 0x1F)
    header3 = (0x80 if scrambled else 0) | 0x10 | (continuity_counter & 0x0F)
    packet = bytes((0x47, header1, pid & 0xFF, header3)) + payload
    return packet + b'\xFF' * (TS_PACKET_SIZE - len(packet))


def build_pat() -> bytes:
    """サービス 1 つ (PMT PID = PMT_PID) の PAT パケットを組み立てる。"""

    section = build_section(bytes((
        0x00, 0xB0, 0x00,  # table_id, section_length (後で設定)
        0x7F, 0xE1,  # transport_stream_id
        0xC1, 0x00, 0x00,  # version / section_number / last_section_number
        0x04, 0x00,  # program_number 1024
        0xE0 | (PMT_PID >> 8), PMT_PID & 0xFF,
    )))
    return build_packet(0x0000, b'\x00' + section, 0, payload_unit_start=True)


def es_entry(stream_type: int, pid: int, component_tag: int) -> bytes:
    """ストリーム識別記述子付きの PMT の ES エントリを組み立てる。"""

    return bytes((stream_type, 0xE0 | (pid >> 8), pid & 0xFF, 0xF0, 0x03, 0x52, 0x01, component_tag))


def build_pmt_section() -> bytes:
    """映像・音声・字幕・データ放送を含む PMT セクションを組み立てる。"""

    body = bytes((
        0x02, 0xB0, 0x00,  # table_id, section_length (後で設定)
        0x04, 0x00,  # program_number
        0xC1, 0x00, 0x00,
        0xE0 | (VIDEO_PID >> 8), VIDEO_PID & 0xFF,  # PCR_PID
        0xF0, 0x00,  # program_info_length
    ))
    body += es_entry(0x02, VIDEO_PID, 0x00)
    body += es_entry(0x0F, AUDIO_PID, 0x10)
    body += es_entry(0x06, CAPTION_PID, 0x30)
    body += es_entry(0x0D, DATA_PID, 0x40)
    return build_section(body)


def build_stream() -> bytes:
    """PAT・PMT と、各ストリームのパケットを 2 つずつ並べたストリームを組み立てる。"""

    stream = build_pat() + build_packet(PMT_PID, b'\x00' + build_pmt_section(), 0, payload_unit_start=True)
    for continuity_counter in range(2):
        for pid in (VIDEO_PID, AUDIO_PID, CAPTION_PID, DATA_PID):
            stream += build_packet(pid, b'\x00' * 4, continuity_counter)
    return stream


def packet_pids(data: bytes) -> list[int]:
    """バイト列に含まれる TS パケットの PID を順に返す。"""

    return [((data[offset + 1] & 0x1F) << 8) | data[offset + 2] for offset in range(0, len(data), TS_PACKET_SIZE)]


class TSRecordingProcessorTest(unittest.TestCase):
    """TSRecordingProcessor の集計・ストリーム除去・.err ファイル出力を検証する。"""

    def test_passthrough_keeps_bytes_identical(self) -> None:
        """取り除くストリームがない場合、チャンク境界がずれていても出力が入力と完全に一致することを検証する。"""

        stream = build_stream()
        processor = TSRecordingProcessor()
        output = b''
        for start in range(0, len(stream), 100):  # パケット境界に揃わない 100 バイトずつ入力する
            output += processor.process(stream[start:start + 100])
        output += processor.flush()
        self.assertEqual(output, stream)
        self.assertEqual(processor.getErrorSummary().drop_count, 0)

    def test_removes_data_broadcasting_and_rewrites_pmt(self) -> None:
        """データ放送のパケットが取り除かれ、PMT からも該当エントリが消えて CRC が正しいことを検証する。"""

        processor = TSRecordingProcessor(remove_data_broadcasting=True)
        output = processor.process(build_stream()) + processor.flush()

        pids = packet_pids(output)
        self.assertNotIn(DATA_PID, pids)
        self.assertEqual(pids.count(CAPTION_PID), 2)
        self.assertEqual(pids.count(VIDEO_PID), 2)

        # 書き換えた PMT のセクションを取り出して検証する
        pmt_packet = output[pids.index(PMT_PID) * TS_PACKET_SIZE:][:TS_PACKET_SIZE]
        section_start = 5 + pmt_packet[4]
        section_length = ((pmt_packet[section_start + 1] & 0x0F) << 8) | pmt_packet[section_start + 2]
        section = pmt_packet[section_start:section_start + 3 + section_length]
        self.assertEqual(CalculateCRC32MPEG2(section), 0)
        self.assertNotIn(bytes((0x0D, 0xE0 | (DATA_PID >> 8), DATA_PID & 0xFF)), section)
        self.assertIn(bytes((0x06, 0xE0 | (CAPTION_PID >> 8), CAPTION_PID & 0xFF)), section)

    def test_removes_caption_and_data_broadcasting(self) -> None:
        """字幕とデータ放送の両方を取り除く設定で、映像・音声だけが残ることを検証する。"""

        processor = TSRecordingProcessor(remove_caption=True, remove_data_broadcasting=True)
        output = processor.process(build_stream()) + processor.flush()
        pids = set(packet_pids(output))
        self.assertEqual(pids, {0x0000, PMT_PID, VIDEO_PID, AUDIO_PID})

    def test_counts_drop_error_and_scramble(self) -> None:
        """連続性指標の不連続・重複パケット・エラーパケット・スクランブルパケットの集計を検証する。"""

        stream = b''.join([
            build_packet(VIDEO_PID, b'', 0),
            build_packet(VIDEO_PID, b'', 1),
            build_packet(VIDEO_PID, b'', 1),  # 重複パケット: ドロップではない
            build_packet(VIDEO_PID, b'', 4),  # 2, 3 が欠落: ドロップ 1 回
            build_packet(VIDEO_PID, b'', 5, transport_error=True),  # エラーパケット
            build_packet(AUDIO_PID, b'', 0, scrambled=True),  # スクランブルパケット
        ])
        processor = TSRecordingProcessor()
        processor.process(stream)
        summary = processor.getErrorSummary()
        self.assertEqual(summary.drop_count, 1)
        self.assertEqual(summary.error_count, 1)
        self.assertEqual(summary.scramble_count, 1)

    def test_error_log_round_trip(self) -> None:
        """書き出した .err ファイルを ReadErrorLog() で読み戻せることを検証する。"""

        processor = TSRecordingProcessor()
        processor.process(build_packet(VIDEO_PID, b'', 0) + build_packet(VIDEO_PID, b'', 3))
        with tempfile.TemporaryDirectory() as temp_dir:
            recorded_file_path = Path(temp_dir) / 'test.m2ts'
            processor.writeErrorLog(Path(temp_dir) / 'test.m2ts.err')
            summary = ReadErrorLog(recorded_file_path)
        assert summary is not None
        self.assertEqual(summary.drop_count, 1)
        self.assertEqual(summary.error_count, 0)
        self.assertEqual(summary.scramble_count, 0)

    def test_reads_edcb_error_log(self) -> None:
        """EDCB が出力した .err ファイル (TransportError 行なし) を読めることを検証する。"""

        edcb_error_log = (
            'PID: 0x0000  Total:     4590  Drop:         0  Scramble:         0  PAT\r\n'
            'PID: 0x0100  Total:  9876543  Drop:        12  Scramble:         3  MPEG2 VIDEO\r\n'
            'PID: 0x0110  Total:   123456  Drop:         2  Scramble:         0  AAC\r\n'
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            recorded_file_path = Path(temp_dir) / 'edcb.ts'
            (Path(temp_dir) / 'edcb.ts.err').write_text(edcb_error_log, encoding='utf-8')
            summary = ReadErrorLog(recorded_file_path)
            self.assertIsNone(ReadErrorLog(Path(temp_dir) / 'missing.ts'))
        assert summary is not None
        self.assertEqual(summary.drop_count, 14)
        self.assertIsNone(summary.error_count)
        self.assertEqual(summary.scramble_count, 3)


    def test_error_log_details_round_trip(self) -> None:
        """書き出した .err ファイルから、PID ごとの内訳と KonomiTV 独自の行を読み戻せることを検証する。"""

        processor = TSRecordingProcessor()
        processor.process(
            build_packet(VIDEO_PID, b'', 0) + build_packet(VIDEO_PID, b'', 3) +
            build_packet(AUDIO_PID, b'', 0, scrambled=True),
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            recorded_file_path = Path(temp_dir) / 'test.m2ts'
            processor.writeErrorLog(Path(temp_dir) / 'test.m2ts.err')
            details = ReadErrorLogDetails(recorded_file_path)
            self.assertIsNone(ReadErrorLogDetails(Path(temp_dir) / 'missing.m2ts'))
        assert details is not None
        self.assertEqual(details.summary.drop_count, 1)
        self.assertEqual(details.summary.error_count, 0)
        self.assertEqual(details.summary.scramble_count, 1)
        self.assertEqual(details.resync_skipped_bytes, 0)
        self.assertEqual([(pid.pid, pid.total, pid.drop, pid.scramble) for pid in details.pids], [
            (VIDEO_PID, 2, 1, 0),
            (AUDIO_PID, 1, 0, 1),
        ])

    def test_error_log_details_reads_shift_jis_edcb_log(self) -> None:
        """Shift_JIS で書かれた EDCB の .err ファイルから、PID ごとの説明を含めて読めることを検証する。"""

        edcb_error_log = (
            'PID: 0x0110  Total:   123456  Drop:         2  Scramble:         0  MPEG2 AAC\r\n'
            'PID: 0x0100  Total:  9876543  Drop:        12  Scramble:         3  MPEG2 VIDEO\r\n'
            'PID: 0x0130  Total:      120  Drop:         0  Scramble:         0  字幕\r\n'
            'PID: 0x0000  Total:     4590  Drop:         0  Scramble:         0\r\n'
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            recorded_file_path = Path(temp_dir) / 'edcb.ts'
            (Path(temp_dir) / 'edcb.ts.err').write_bytes(edcb_error_log.encode('cp932'))
            details = ReadErrorLogDetails(recorded_file_path)
        assert details is not None
        self.assertEqual(details.summary.drop_count, 14)
        self.assertIsNone(details.summary.error_count)
        self.assertEqual(details.summary.scramble_count, 3)
        self.assertIsNone(details.resync_skipped_bytes)
        # PID の昇順に並び、説明のない行は空文字列になる
        self.assertEqual([(pid.pid, pid.description) for pid in details.pids], [
            (0x0000, ''),
            (0x0100, 'MPEG2 VIDEO'),
            (0x0110, 'MPEG2 AAC'),
            (0x0130, '字幕'),
        ])


if __name__ == '__main__':
    unittest.main()
