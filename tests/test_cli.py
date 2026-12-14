import unittest

from cn_shorts.cli import (
    Report,
    evaluate,
    normalize_tags,
    parse_ass,
    parse_fps,
    parse_srt,
    platform_copy,
    text_width_units,
)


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

    def test_text_width_units(self):
        self.assertEqual(text_width_units("你好世界"), 4.0)
        self.assertEqual(text_width_units("hello"), 2.5)

    def test_parse_srt(self):
        cues = parse_srt("1\n00:00:00,000 --> 00:00:02,000\n你好世界\n\n2\n00:00:02,000 --> 00:00:04,500\n第二句\n")
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].duration, 2.0)
        self.assertEqual(cues[1].text, "第二句")

    def test_parse_ass(self):
        content = """[Script Info]
PlayResX: 1080
PlayResY: 1920

[V4+ Styles]
Format: Name, Fontname, Fontsize, Alignment, MarginL, MarginR, MarginV
Style: Main,Noto Sans CJK SC,58,2,70,70,150

[Events]
Format: Layer, Start, End, Style, Text
Dialogue: 0,0:00:00.00,0:00:02.00,Main,你好，世界
"""
        cues, meta = parse_ass(content)
        self.assertEqual(len(cues), 1)
        self.assertEqual(cues[0].text, "你好，世界")
        self.assertEqual(meta["play_res_x"], 1080)
        self.assertEqual(meta["styles"]["Main"]["MarginL"], "70")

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
