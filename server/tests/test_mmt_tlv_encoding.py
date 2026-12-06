import unittest
from types import SimpleNamespace
from typing import Any, cast

from app.metadata.CMSectionsDetector import CMSectionsDetector
from app.streams.VideoEncodingTask import VideoEncodingTask


def CreateEncodingTask(container_format: str, file_path: str) -> VideoEncodingTask:
    """ buildFFmpegOptions() が参照する属性だけを持つ VideoStream の代用品から VideoEncodingTask を作る """

    recorded_video = SimpleNamespace(
        container_format = container_format,
        file_path = file_path,
        video_codec = 'H.265',
        video_scan_type = 'Progressive',
        video_frame_rate = 59.94,
        video_resolution_width = 3840,
        video_resolution_height = 2160,
    )
    video_stream = SimpleNamespace(
        recorded_program = SimpleNamespace(recorded_video=recorded_video),
        encoding_options = SimpleNamespace(is_24fps_mode_enabled=False),
        log_prefix = '[Test]',
    )
    return VideoEncodingTask(cast(Any, video_stream))


class MMTTLVEncodingOptionsTest(unittest.TestCase):
    """ MMT/TLV 録画の HLS 変換で、libaribtlv 対応 FFmpeg に元ファイルを直接開かせることを確認する。 """

    def test_mmt_tlv_input_uses_libaribtlv_seek(self) -> None:
        # 空白を含むファイル名も 1 引数のまま渡し、-ss で input seek させる
        file_path = '/rec/NHK BS8K 2026-12-06.mmts'
        options = CreateEncodingTask('MMT/TLV', file_path).buildFFmpegOptions('1080p', 120.0, mmt_seek_seconds=120.0)
        input_index = options.index('-i')
        self.assertEqual(options[input_index - 4:input_index + 2], ['-f', 'libaribtlv', '-ss', '120.0', '-i', file_path])
        self.assertNotIn('pipe:0', options)
        # 副音声がなくても第 2 音声を確保するため、無音音声を加えて映像の終了に合わせて止める
        self.assertIn('anullsrc=channel_layout=stereo:sample_rate=48000', options)
        self.assertIn('0:a:1?', options)
        self.assertIn('-shortest', options)
        self.assertEqual(options[-1], 'pipe:1')

    def test_mpeg_ts_input_is_unchanged(self) -> None:
        # MPEG-TS 入力は従来どおり tsreadex からの標準入力を読む
        options = CreateEncodingTask('MPEG-TS', '/rec/a.ts').buildFFmpegOptions('1080p', 0.0)
        self.assertIn('pipe:0', options)
        self.assertNotIn('libaribtlv', options)
        self.assertNotIn('-shortest', options)

    def test_mmt_tlv_cm_analysis_is_opt_in(self) -> None:
        # MMT/TLV の CM 解析は設定で明示的に有効化された場合だけ行う
        self.assertFalse(CMSectionsDetector.shouldAnalyze('MMT/TLV', False))
        self.assertTrue(CMSectionsDetector.shouldAnalyze('MMT/TLV', True))
        self.assertTrue(CMSectionsDetector.shouldAnalyze('MPEG-TS', False))
        self.assertTrue(CMSectionsDetector.shouldAnalyze('MPEG-4', False))


if __name__ == '__main__':
    unittest.main()
