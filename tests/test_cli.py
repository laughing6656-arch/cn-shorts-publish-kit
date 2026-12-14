import unittest

from cn_shorts.cli import Report, evaluate, normalize_tags, parse_fps, platform_copy


class TestHelpers(unittest.TestCase):
    def test_parse_fps(self):
        self.assertEqual(parse_fps("30000/1001"), 29.97)
        self.assertEqual(parse_fps("30/1"), 30.0)
        self.assertIsNone(parse_fps("0/0"))

    def test_normalize_tags(self):
        self.assertEqual(normalize_tags("AI工具, 短视频 #抖音"), ["AI工具", "短视频", "抖音"])

    def test_platform_copy(self):
        text = platform_copy("douyin", "标题", "一句话", ["AI", "短视频"])
        self.assertIn("一句话", text)
        self.assertIn("#AI", text)

    def test_evaluate_landscape_is_error(self):
        report = Report(video="x.mp4", width=1920, height=1080, duration_seconds=30, audio_codec="aac")
        evaluate(report)
        self.assertFalse(report.ok)

    def test_evaluate_vertical_ok(self):
        report = Report(
            video="x.mp4",
            width=1080,
            height=1920,
            duration_seconds=30,
            audio_codec="aac",
            loudness_lufs=-14.5,
            true_peak_dbtp=-1.5,
            cover="cover.jpg",
            cover_width=1080,
            cover_height=1440,
        )
        evaluate(report)
        self.assertTrue(report.ok)


if __name__ == "__main__":
    unittest.main()
