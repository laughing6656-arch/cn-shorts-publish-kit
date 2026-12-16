# cn-shorts-publish-kit

[![CI](https://github.com/laughing6656-arch/cn-shorts-publish-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/laughing6656-arch/cn-shorts-publish-kit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A local pre-publish QA and publish-package generator for Chinese short-video creators: checks vertical format, subtitle safe area, loudness, and cover size, then generates ready-to-paste copy and checklists for Douyin, Xiaohongshu, and YouTube Shorts.

No account login. No auto-posting. No API key. Everything runs locally with Python + FFmpeg only.

![Terminal demo: real cn-shorts check output](examples/demo-terminal.svg)

![Contact sheet example](examples/demo-output/contact-sheet.svg)

## Why

The things that ruin a short video right before publishing are usually small:

- Wide landscape subtitles get cropped at both ends when reframed to 9:16;
- Loudness too low to hear on a phone speaker, or peaks so high it sounds harsh;
- Cover size wrong, so the platform crops the title;
- Copy and tags rewritten three times for Douyin, Xiaohongshu, and Shorts;
- Forgetting to tick the platform's AI-generated content label.

`cn-shorts-publish-kit` folds all of these checks into one command.

## Features

- Reads video specs: duration, resolution, fps, codecs, bitrate, audio sample rate
- Checks 9:16 vertical format and resolution
- Measures loudness (LUFS) and true peak (dBTP) with FFmpeg `loudnorm`
- Extracts frames at 10% / 50% / 90% into `contact-sheet.jpg` to eyeball subtitle cropping
- Checks cover size (1080×1440 or 1080×1920 recommended)
- Subtitle safe-area checks: `--subtitles` validates SRT/ASS line width, reading speed, and margins; frame sampling heuristically flags burned-in subtitles hugging the edges
- Writes a machine-readable `qa-report.json`
- Generates `publish-package.md`: Douyin / Xiaohongshu / YouTube Shorts copy, tags, and a pre-publish checklist

## Install

Install FFmpeg first and make sure `ffmpeg` and `ffprobe` are on your PATH.

```bash
git clone https://github.com/laughing6656-arch/cn-shorts-publish-kit.git
cd cn-shorts-publish-kit
python -m pip install -e .
```

Or run straight from source without installing:

```bash
PYTHONPATH=src python -m cn_shorts check video.mp4
```

## Usage

QA only:

```bash
cn-shorts check video.mp4 --cover cover.jpg --subtitles subtitles.ass
```

Generate a publish package:

```bash
cn-shorts pack video.mp4 \
  --cover cover.jpg \
  --title "My video title" \
  --description "One-line summary" \
  --tags "AI creator tools" \
  --platform douyin,xiaohongshu,shorts
```

Default output directory is `cn-shorts-output/`:

```text
cn-shorts-output/
  qa-report.json
  publish-package.md
  contact-sheet.jpg
  frame-1.jpg
  frame-2.jpg
  frame-3.jpg
```

See [`examples/demo-output/`](examples/demo-output/) for sample output.

## QA rules

| Item | Rule |
|---|---|
| Aspect ratio | 9:16 vertical recommended; landscape is an error |
| Resolution | Below 720×1280 warns; 1080×1920 recommended |
| Duration | Under 3s or over 3min warns |
| Loudness | Roughly -20 to -10 LUFS is the usual range; ~-14 LUFS typical for shorts |
| True peak | Above -1.0 dBTP warns about clipping |
| Cover | 1080×1440 or 1080×1920 recommended |
| Subtitle file | Line width ≤18 CJK units suggested, >22 errors; reading speed >12 chars/s warns; small ASS margins warn about edge cropping / platform UI overlap |
| Burned-in subtitles | Frame sampling measures high-contrast density at subtitle-zone edges and reports low/medium/high edge risk; busy backgrounds can false-positive, confirm with the contact sheet |
| AI label | Reminds you to tick the AI-generated content label per platform rules |

## Roadmap

- [x] Subtitle safe-area checks: SRT/ASS line width, reading speed, margins + burned-in subtitle edge heuristic
- [ ] Cover title safe-area template
- [ ] Windows one-click bundle
- [ ] Publish-package format interop with AutoClip / Concat

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) (Chinese) for how to file issues and PRs.

## Notes

This project only does local QA and copy organization. It does not bypass platform rules, log in, or auto-post. Follow each platform's rules on AI-generated content labels, copyright, and marketing claims.

## License

MIT
