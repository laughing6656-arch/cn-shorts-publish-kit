from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import subprocess
import sys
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

    issues.append(Issue("warn", "subtitle_safe_area", "请打开 contact-sheet.jpg 人工确认：字幕不要贴边，长句不要被左右裁切，底部不要被平台文案区挡住。"))
    issues.append(Issue("warn", "ai_label", "如果是 AI 生成或 AI 辅助内容，发布时记得按平台规则勾选 AI 生成标识。"))


def build_report(video: Path, cover: Path | None, out_dir: Path, make_frames: bool = True) -> Report:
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

    evaluate(report)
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

    report = build_report(args.video, args.cover, out_dir, make_frames=not args.no_frames)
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
