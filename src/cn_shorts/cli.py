from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

PLATFORMS = ("douyin", "xiaohongshu", "shorts")
PLATFORM_NAMES = {
    "douyin": "抖音",
    "xiaohongshu": "小红书",
    "shorts": "YouTube Shorts",
}


@dataclass
class Issue:
    level: str  # ok | warn | error
    code: str
    message: str


@dataclass
class Report:
    video: str
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    audio_sample_rate: int | None = None
    bitrate_kbps: float | None = None
    loudness_lufs: float | None = None
    true_peak_dbtp: float | None = None
    cover: str | None = None
    cover_width: int | None = None
    cover_height: int | None = None
    contact_sheet: str | None = None
    subtitle_file: str | None = None
    subtitle_cues: int | None = None
    subtitle_max_line_units: float | None = None
    subtitle_max_chars_per_second: float | None = None
    burned_subtitle_edge_risk: str | None = None
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(issue.level == "error" for issue in self.issues)


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise SystemExit(f"缺少 {name}，请先安装 FFmpeg 并确保 {name} 在 PATH 中。")
    return path


def parse_fps(value: str | None) -> float | None:
    if not value or value == "0/0":
        return None
    if "/" in value:
        num, den = value.split("/", 1)
        try:
            den_f = float(den)
            return round(float(num) / den_f, 3) if den_f else None
        except ValueError:
            return None
    try:
        return round(float(value), 3)
    except ValueError:
        return None


def probe_media(path: Path) -> dict[str, Any]:
    require_tool("ffprobe")
    result = run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            str(path),
        ]
    )
    if result.returncode != 0:
        raise SystemExit(f"ffprobe 读取失败：{path}\n{result.stderr.strip()}")
    return json.loads(result.stdout)


def measure_loudness(path: Path) -> tuple[float | None, float | None]:
    """Measure integrated loudness and true peak with FFmpeg loudnorm analysis."""
    require_tool("ffmpeg")
    result = run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-vn",
            "-af",
            "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ]
    )
    text = result.stderr
    match = re.search(r"\{\s*\"input_i\".*?\n\}", text, flags=re.S)
    if not match:
        return None, None
    try:
        data = json.loads(match.group(0))
        return float(data["input_i"]), float(data["input_tp"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None, None


def make_contact_sheet(video: Path, duration: float | None, out_dir: Path) -> Path | None:
    """Extract frames at 10%, 50%, 90% and stack them horizontally."""
    if not duration or duration <= 0:
        return None
    require_tool("ffmpeg")
    out_dir.mkdir(parents=True, exist_ok=True)
    frames: list[Path] = []
    for idx, ratio in enumerate((0.1, 0.5, 0.9), start=1):
        frame = out_dir / f"frame-{idx}.jpg"
        ts = max(0.1, duration * ratio)
        result = run(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(video),
                "-frames:v",
                "1",
                "-vf",
                "scale=360:-2",
                str(frame),
            ]
        )
        if result.returncode == 0 and frame.exists():
            frames.append(frame)
    if len(frames) < 2:
        return frames[0] if frames else None

    sheet = out_dir / "contact-sheet.jpg"
    inputs: list[str] = []
    for frame in frames:
        inputs.extend(["-i", str(frame)])
    filter_complex = "".join(f"[{i}:v]" for i in range(len(frames))) + f"hstack=inputs={len(frames)}[v]"
    result = run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            *inputs,
            "-filter_complex",
            filter_complex,
            "-map",
            "[v]",
            str(sheet),
        ]
    )
    return sheet if result.returncode == 0 and sheet.exists() else frames[0]


@dataclass
class Cue:
    start: float
    end: float
    lines: list[str]

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    @property
    def text(self) -> str:
        return "".join(self.lines)


def text_width_units(text: str) -> float:
    """Estimate rendered line width: CJK/fullwidth = 1 unit, ASCII = 0.5."""
    units = 0.0
    for char in text:
        if char.isspace():
            units += 0.3
        elif unicodedata.east_asian_width(char) in {"W", "F"}:
            units += 1.0
        else:
            units += 0.5
    return round(units, 2)


def parse_timestamp(value: str) -> float:
    value = value.strip().replace(",", ".")
    parts = value.split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
    except ValueError:
        return 0.0
    return 0.0


def strip_subtitle_markup(text: str) -> str:
    text = re.sub(r"\{[^}]*\}", "", text)
    text = re.sub(r"<[^>]+>", "", text)
    return text.replace("\\N", "\n").replace("\\n", "\n").strip()


def parse_srt(content: str) -> list[Cue]:
    cues: list[Cue] = []
    blocks = re.split(r"\n\s*\n", content.strip())
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        timing = next((line for line in lines if "-->" in line), None)
        if not timing:
            continue
        start_raw, end_raw = timing.split("-->", 1)
        text_lines = [strip_subtitle_markup(line) for line in lines if "-->" not in line and not line.isdigit()]
        text_lines = [line for line in text_lines if line]
        if text_lines:
            cues.append(Cue(parse_timestamp(start_raw), parse_timestamp(end_raw.split()[0]), text_lines))
    return cues


def parse_ass(content: str) -> tuple[list[Cue], dict[str, Any]]:
    cues: list[Cue] = []
    meta: dict[str, Any] = {"styles": {}}
    section = ""
    style_format: list[str] = []
    event_format: list[str] = []
    for raw in content.splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line.lower()
            continue
        if section == "[script info]":
            if line.lower().startswith("playresx:"):
                meta["play_res_x"] = int(line.split(":", 1)[1])
            elif line.lower().startswith("playresy:"):
                meta["play_res_y"] = int(line.split(":", 1)[1])
        elif section in {"[v4+ styles]", "[v4 styles]"}:
            if line.lower().startswith("format:"):
                style_format = [item.strip() for item in line.split(":", 1)[1].split(",")]
            elif line.lower().startswith("style:") and style_format:
                values = [item.strip() for item in line.split(":", 1)[1].split(",")]
                style = dict(zip(style_format, values))
                meta["styles"][style.get("Name", "")] = style
        elif section == "[events]":
            if line.lower().startswith("format:"):
                event_format = [item.strip() for item in line.split(":", 1)[1].split(",")]
            elif line.lower().startswith("dialogue:") and event_format:
                # Text is the last field and may contain commas.
                values = line.split(":", 1)[1].split(",", len(event_format) - 1)
                event = dict(zip(event_format, [v.strip() for v in values]))
                text = strip_subtitle_markup(event.get("Text", ""))
                if text:
                    cues.append(
                        Cue(
                            parse_timestamp(event.get("Start", "0")),
                            parse_timestamp(event.get("End", "0")),
                            [part for part in text.splitlines() if part.strip()],
                        )
                    )
    return cues, meta


def check_subtitle_file(path: Path, report: Report) -> None:
    if not path.exists():
        raise SystemExit(f"字幕文件不存在：{path}")
    content = path.read_text(encoding="utf-8-sig", errors="replace")
    suffix = path.suffix.lower()
    meta: dict[str, Any] = {}
    if suffix == ".ass" or suffix == ".ssa":
        cues, meta = parse_ass(content)
    elif suffix == ".srt":
        cues = parse_srt(content)
    else:
        raise SystemExit("字幕文件只支持 .srt 或 .ass")
    if not cues:
        report.issues.append(Issue("error", "subtitle_parse", "字幕文件里没有解析到有效字幕条目。"))
        return

    report.subtitle_file = str(path)
    report.subtitle_cues = len(cues)
    max_units = max(text_width_units(line) for cue in cues for line in cue.lines)
    report.subtitle_max_line_units = max_units
    cps_values = [len(cue.text) / cue.duration for cue in cues if cue.duration > 0]
    report.subtitle_max_chars_per_second = round(max(cps_values), 2) if cps_values else None

    long_lines = [(cue, line) for cue in cues for line in cue.lines if text_width_units(line) > 18]
    very_long = [(cue, line) for cue in cues for line in cue.lines if text_width_units(line) > 22]
    multi_line = [cue for cue in cues if len(cue.lines) > 2]
    fast = [cue for cue in cues if cue.duration > 0 and len(cue.text) / cue.duration > 12]
    too_short = [cue for cue in cues if 0 < cue.duration < 0.8]

    if very_long:
        example = very_long[0][1]
        report.issues.append(
            Issue("error", "subtitle_line_width", f"有 {len(very_long)} 行字幕过长（最宽 {max_units:.0f} 个汉字单位），竖版很容易被裁。例：{example}")
        )
    elif long_lines:
        report.issues.append(
            Issue("warn", "subtitle_line_width", f"有 {len(long_lines)} 行字幕偏长（最宽 {max_units:.0f} 个汉字单位），建议单行控制在 18 个汉字以内并断句。")
        )
    else:
        report.issues.append(Issue("ok", "subtitle_line_width", f"字幕单行宽度正常，最宽 {max_units:.0f} 个汉字单位。"))

    if multi_line:
        report.issues.append(Issue("warn", "subtitle_lines", f"有 {len(multi_line)} 条字幕超过 2 行，可能挡住画面主体。"))
    if fast:
        report.issues.append(
            Issue("warn", "subtitle_speed", f"有 {len(fast)} 条字幕阅读速度过快（最高 {report.subtitle_max_chars_per_second} 字/秒），建议拆分或延长显示。")
        )
    elif report.subtitle_max_chars_per_second is not None:
        report.issues.append(Issue("ok", "subtitle_speed", f"字幕阅读速度正常，最高 {report.subtitle_max_chars_per_second} 字/秒。"))
    if too_short:
        report.issues.append(Issue("warn", "subtitle_duration", f"有 {len(too_short)} 条字幕显示短于 0.8 秒，观众可能看不清。"))

    styles = meta.get("styles", {})
    for name, style in styles.items():
        try:
            margin_l = int(style.get("MarginL", 0))
            margin_r = int(style.get("MarginR", 0))
            margin_v = int(style.get("MarginV", 0))
            play_x = int(meta.get("play_res_x") or report.width or 1080)
            play_y = int(meta.get("play_res_y") or report.height or 1920)
        except (TypeError, ValueError):
            continue
        if margin_l < play_x * 0.04 or margin_r < play_x * 0.04:
            report.issues.append(
                Issue("warn", "subtitle_margin", f"ASS 样式 {name} 左右边距太小（{margin_l}/{margin_r}），字幕可能贴边；建议至少为画面宽度的 5%。")
            )
        # MarginV is a bottom margin only for bottom alignments (1/2/3);
        # for top alignments (7/8/9) it is the top margin, so skip the check.
        alignment = style.get("Alignment", "2")
        if alignment in {"1", "2", "3"} and margin_v < play_y * 0.05:
            report.issues.append(
                Issue("warn", "subtitle_margin_v", f"ASS 样式 {name} 底部边距太小（{margin_v}），可能被平台文案区挡住；建议至少为画面高度的 6%。")
            )


def burned_subtitle_edge_risk(video: Path, duration: float | None) -> str | None:
    """Heuristic: look for high-contrast detail touching the subtitle-zone edges.

    Samples three frames as small grayscale images and measures edge density in
    the left/right/bottom strips of the lower subtitle band. This is a warning
    signal only; busy backgrounds can trigger it.
    """
    if not duration or duration <= 0:
        return None
    require_tool("ffmpeg")
    width, height = 180, 320
    risky_frames = 0
    sampled = 0
    for ratio in (0.15, 0.5, 0.85):
        ts = max(0.1, duration * ratio)
        result = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.3f}", "-i", str(video),
                "-frames:v", "1", "-vf", f"scale={width}:{height},format=gray",
                "-f", "rawvideo", "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        data = result.stdout
        if len(data) < width * height:
            continue
        sampled += 1
        # Subtitle band: lower 28% of frame, excluding the very bottom 2%.
        band_top = int(height * 0.70)
        band_bottom = int(height * 0.98)
        left_edge = int(width * 0.045)
        right_edge = int(width * 0.955)
        bottom_edge = int(height * 0.94)

        def edge_density(x0: int, x1: int, y0: int, y1: int) -> float:
            hits = 0
            total = 0
            for y in range(y0, y1):
                row = y * width
                for x in range(x0, x1 - 1):
                    total += 1
                    if abs(data[row + x] - data[row + x + 1]) > 60:
                        hits += 1
            return hits / total if total else 0.0

        left = edge_density(0, left_edge, band_top, band_bottom)
        right = edge_density(right_edge, width, band_top, band_bottom)
        bottom = edge_density(int(width * 0.15), int(width * 0.85), bottom_edge, band_bottom)
        if left > 0.08 or right > 0.08 or bottom > 0.10:
            risky_frames += 1
    if sampled == 0:
        return None
    if risky_frames >= 2:
        return "high"
    if risky_frames == 1:
        return "medium"
    return "low"


def aspect_ratio(width: int, height: int) -> float:
    return width / height if height else 0


def evaluate(report: Report) -> None:
    issues = report.issues
    if report.width and report.height:
        ratio = aspect_ratio(report.width, report.height)
        if report.height > report.width and math.isclose(ratio, 9 / 16, rel_tol=0.03):
            issues.append(Issue("ok", "aspect", f"竖版规格正常：{report.width}×{report.height}，接近 9:16。"))
        elif report.height > report.width:
            issues.append(Issue("warn", "aspect", f"画面是竖版但不是标准 9:16：{report.width}×{report.height}，平台可能加边或裁切。"))
        else:
            issues.append(Issue("error", "aspect", f"画面不是竖版：{report.width}×{report.height}，短视频平台大概率裁切或加边。"))

        if report.width < 720 or report.height < 1280:
            issues.append(Issue("warn", "resolution", "分辨率低于 720×1280，清晰度可能吃亏；推荐 1080×1920。"))
        else:
            issues.append(Issue("ok", "resolution", "分辨率达到竖版短视频常用规格。"))

    if report.duration_seconds is not None:
        if report.duration_seconds < 3:
            issues.append(Issue("warn", "duration", "视频短于 3 秒，确认不是误导出。"))
        elif report.duration_seconds > 180:
            issues.append(Issue("warn", "duration", "视频超过 3 分钟，确认目标平台和账号是否支持该时长。"))
        else:
            issues.append(Issue("ok", "duration", f"时长 {report.duration_seconds:.1f} 秒。"))

    if not report.audio_codec:
        issues.append(Issue("warn", "audio", "没有检测到音频轨；如果准备在平台内加音乐可以忽略，否则请检查导出。"))
    else:
        issues.append(Issue("ok", "audio", f"音频轨正常：{report.audio_codec}。"))

    if report.loudness_lufs is not None:
        if report.loudness_lufs < -20:
            issues.append(Issue("warn", "loudness", f"响度偏小：{report.loudness_lufs:.1f} LUFS，手机外放可能听不清；短视频常用约 -14 LUFS。"))
        elif report.loudness_lufs > -10:
            issues.append(Issue("warn", "loudness", f"响度偏大：{report.loudness_lufs:.1f} LUFS，可能被平台压低或显得刺耳。"))
        else:
            issues.append(Issue("ok", "loudness", f"响度 {report.loudness_lufs:.1f} LUFS，处于常用区间。"))

    if report.true_peak_dbtp is not None and report.true_peak_dbtp > -1.0:
        issues.append(Issue("warn", "true_peak", f"真峰值 {report.true_peak_dbtp:.1f} dBTP，接近爆音；建议控制在 -1.5 dBTP 左右。"))

    if report.cover:
        if report.cover_width and report.cover_height:
            if (report.cover_width, report.cover_height) in {(1080, 1440), (1080, 1920), (720, 960), (720, 1280)}:
                issues.append(Issue("ok", "cover", f"封面尺寸正常：{report.cover_width}×{report.cover_height}。"))
            else:
                issues.append(Issue("warn", "cover", f"封面尺寸 {report.cover_width}×{report.cover_height}，推荐 1080×1440 或 1080×1920，避免平台裁掉标题。"))
    else:
        issues.append(Issue("warn", "cover", "未提供封面；建议单独准备 1080×1440 封面，不要只靠平台自动截帧。"))

    if report.burned_subtitle_edge_risk == "high":
        issues.append(Issue("warn", "subtitle_safe_area", "烧录字幕贴边风险高：抽帧检测到字幕区左右或底部边缘有高对比内容，可能已被裁切或会被平台文案区挡住，请打开 contact-sheet.jpg 确认。"))
    elif report.burned_subtitle_edge_risk == "medium":
        issues.append(Issue("warn", "subtitle_safe_area", "烧录字幕贴边风险中等：有一帧字幕区边缘内容密集，请打开 contact-sheet.jpg 人工确认。"))
    elif report.burned_subtitle_edge_risk == "low":
        issues.append(Issue("ok", "subtitle_safe_area", "烧录字幕贴边检测低风险：抽帧未发现字幕区边缘密集内容。"))
    else:
        issues.append(Issue("warn", "subtitle_safe_area", "请打开 contact-sheet.jpg 人工确认：字幕不要贴边，长句不要被左右裁切，底部不要被平台文案区挡住。"))
    issues.append(Issue("warn", "ai_label", "如果是 AI 生成或 AI 辅助内容，发布时记得按平台规则勾选 AI 生成标识。"))


def build_report(
    video: Path,
    cover: Path | None,
    out_dir: Path,
    make_frames: bool = True,
    subtitles: Path | None = None,
    check_burned: bool = True,
) -> Report:
    if not video.exists():
        raise SystemExit(f"视频不存在：{video}")
    data = probe_media(video)
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), {})

    duration = None
    try:
        duration = float(fmt.get("duration") or video_stream.get("duration"))
    except (TypeError, ValueError):
        duration = None

    bitrate = None
    try:
        bitrate = round(float(fmt.get("bit_rate")) / 1000, 1)
    except (TypeError, ValueError):
        bitrate = None

    report = Report(
        video=str(video),
        duration_seconds=round(duration, 3) if duration else None,
        width=video_stream.get("width"),
        height=video_stream.get("height"),
        fps=parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")),
        video_codec=video_stream.get("codec_name"),
        audio_codec=audio_stream.get("codec_name"),
        audio_sample_rate=int(audio_stream["sample_rate"]) if audio_stream.get("sample_rate") else None,
        bitrate_kbps=bitrate,
    )

    if report.audio_codec:
        report.loudness_lufs, report.true_peak_dbtp = measure_loudness(video)

    if cover:
        if not cover.exists():
            raise SystemExit(f"封面不存在：{cover}")
        cover_data = probe_media(cover)
        cover_stream = next((s for s in cover_data.get("streams", []) if s.get("codec_type") == "video"), {})
        report.cover = str(cover)
        report.cover_width = cover_stream.get("width")
        report.cover_height = cover_stream.get("height")

    if make_frames:
        sheet = make_contact_sheet(video, report.duration_seconds, out_dir)
        report.contact_sheet = str(sheet) if sheet else None

    if check_burned:
        report.burned_subtitle_edge_risk = burned_subtitle_edge_risk(video, report.duration_seconds)

    evaluate(report)
    if subtitles:
        check_subtitle_file(subtitles, report)
    return report


def normalize_tags(tags: str) -> list[str]:
    raw = re.split(r"[\s,，#]+", tags.strip())
    return [tag.strip() for tag in raw if tag.strip()]


def platform_copy(platform: str, title: str, description: str, tags: list[str]) -> str:
    hashtags = " ".join(f"#{tag}" for tag in tags)
    if platform == "douyin":
        body = description or title
        return f"{body}\n{hashtags}".strip()
    if platform == "xiaohongshu":
        body = description or title
        return f"{title}\n\n{body}\n\n{hashtags}".strip()
    # YouTube Shorts: title is separate; description carries context and tags.
    body = description or title
    return f"{body}\n\n{hashtags}\n#Shorts".strip()


def render_package(report: Report, title: str, description: str, tags: list[str], platforms: list[str]) -> str:
    lines: list[str] = []
    lines.append(f"# 发布包：{title}")
    lines.append("")
    lines.append("## 文件")
    lines.append("")
    lines.append(f"- 视频：`{report.video}`")
    if report.cover:
        lines.append(f"- 封面：`{report.cover}`（{report.cover_width}×{report.cover_height}）")
    if report.contact_sheet:
        lines.append(f"- 抽帧检查图：`{report.contact_sheet}`")
    lines.append(f"- 规格：{report.width}×{report.height}，{report.duration_seconds:.1f} 秒，{report.fps} fps" if report.duration_seconds else f"- 规格：{report.width}×{report.height}")
    if report.loudness_lufs is not None:
        lines.append(f"- 响度：{report.loudness_lufs:.1f} LUFS，真峰值 {report.true_peak_dbtp:.1f} dBTP" if report.true_peak_dbtp is not None else f"- 响度：{report.loudness_lufs:.1f} LUFS")
    lines.append("")
    lines.append("## 发布前质检")
    lines.append("")
    icon = {"ok": "✅", "warn": "⚠️", "error": "❌"}
    for issue in report.issues:
        lines.append(f"- {icon.get(issue.level, '•')} {issue.message}")
    lines.append("")
    for platform in platforms:
        lines.append(f"## {PLATFORM_NAMES[platform]}")
        lines.append("")
        if platform == "shorts":
            lines.append(f"标题：{title}")
            lines.append("")
            lines.append("简介：")
        else:
            lines.append("文案：")
        lines.append("")
        lines.append("```text")
        lines.append(platform_copy(platform, title, description, tags))
        lines.append("```")
        lines.append("")
        lines.append("发布勾选：")
        lines.append("")
        lines.append("- [ ] 标题和文案已人工读一遍，没有错字和夸大承诺")
        lines.append("- [ ] 封面标题没有被裁切")
        lines.append("- [ ] 字幕没有贴边，长句完整可见")
        lines.append("- [ ] 如为 AI 生成/辅助内容，已勾选平台 AI 标识")
        lines.append("- [ ] 发布时间、可见范围、是否允许下载/合拍已确认")
        lines.append("")
    lines.append("## 备注")
    lines.append("")
    lines.append("本发布包由 cn-shorts-publish-kit 生成。它只做本地质检和文案整理，不登录账号、不自动发布。")
    lines.append("")
    return "\n".join(lines)


def print_report(report: Report) -> None:
    icon = {"ok": "✅", "warn": "⚠️", "error": "❌"}
    print(f"视频：{report.video}")
    print(f"规格：{report.width}×{report.height}，时长 {report.duration_seconds} 秒，帧率 {report.fps} fps")
    if report.loudness_lufs is not None:
        print(f"响度：{report.loudness_lufs:.1f} LUFS，真峰值 {report.true_peak_dbtp} dBTP")
    if report.contact_sheet:
        print(f"抽帧检查图：{report.contact_sheet}")
    print("")
    for issue in report.issues:
        print(f"{icon.get(issue.level, '•')} {issue.message}")


def parse_platforms(value: str) -> list[str]:
    platforms = [item.strip().lower() for item in value.split(",") if item.strip()]
    invalid = [item for item in platforms if item not in PLATFORMS]
    if invalid:
        raise SystemExit(f"不支持的平台：{', '.join(invalid)}。可选：douyin,xiaohongshu,shorts")
    return platforms or list(PLATFORMS)


def add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("video", type=Path, help="要检查的 MP4/MOV 视频")
    parser.add_argument("--cover", type=Path, help="封面图片，可选")
    parser.add_argument("--subtitles", type=Path, help="字幕文件 .srt/.ass，可选；检查行宽、阅读速度和边距")
    parser.add_argument("--no-burned-check", action="store_true", help="跳过烧录字幕贴边启发式检测")
    parser.add_argument("--out", type=Path, default=Path("cn-shorts-output"), help="输出目录，默认 cn-shorts-output")
    parser.add_argument("--no-frames", action="store_true", help="不生成抽帧检查图")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cn-shorts", description="中文短视频发布前质检与发布包生成工具")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="只做质检，输出 qa-report.json")
    add_common_args(check)

    pack = sub.add_parser("pack", help="质检并生成 publish-package.md")
    add_common_args(pack)
    pack.add_argument("--title", required=True, help="视频标题")
    pack.add_argument("--description", default="", help="一句话简介，可选")
    pack.add_argument("--tags", default="", help="话题标签，用空格或逗号分隔，不用写 #")
    pack.add_argument("--platform", default="douyin,xiaohongshu,shorts", help="平台：douyin,xiaohongshu,shorts")

    args = parser.parse_args(argv)
    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    report = build_report(
        args.video,
        args.cover,
        out_dir,
        make_frames=not args.no_frames,
        subtitles=args.subtitles,
        check_burned=not args.no_burned_check,
    )
    report_path = out_dir / "qa-report.json"
    report_path.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8")

    print_report(report)
    print(f"\n质检报告：{report_path}")

    if args.command == "pack":
        platforms = parse_platforms(args.platform)
        tags = normalize_tags(args.tags)
        package = render_package(report, args.title, args.description, tags, platforms)
        package_path = out_dir / "publish-package.md"
        package_path.write_text(package, encoding="utf-8")
        print(f"发布包：{package_path}")

    return 0 if report.ok else 2


if __name__ == "__main__":
    sys.exit(main())
