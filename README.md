# cn-shorts-publish-kit · 短视频发布包助手

[![CI](https://github.com/laughing6656-arch/cn-shorts-publish-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/laughing6656-arch/cn-shorts-publish-kit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

给中文创作者的本地短视频发布前质检工具：检查竖版规格、字幕安全区抽帧、响度、封面尺寸，一键生成抖音、小红书、YouTube Shorts 发布包。

它不登录账号、不自动发布、不需要 API Key。所有检查都在本机完成，只依赖 Python 和 FFmpeg。

![终端演示：cn-shorts check 真实运行输出](examples/demo-terminal.svg)

![抽帧检查图示例](examples/demo-output/contact-sheet.svg)

## 为什么做这个

短视频发布前最容易翻车的，往往不是内容本身，而是这些小事：

- 横版字幕太宽，裁成 9:16 后长句两端被切掉；
- 响度太小，手机外放听不清；或峰值太高，听起来刺耳；
- 封面尺寸不对，标题被平台裁掉；
- 发抖音、小红书、Shorts 时文案和标签要改三遍；
- AI 生成内容忘了勾选平台标识。

`cn-shorts-publish-kit` 把这些检查和整理动作收进一条命令。

## 功能

- 读取视频规格：时长、分辨率、帧率、编码、码率、音频采样率
- 检查 9:16 竖版规格和分辨率
- 用 FFmpeg `loudnorm` 分析响度（LUFS）和真峰值（dBTP）
- 在 10%、50%、90% 位置抽帧，生成 `contact-sheet.jpg` 检查字幕是否贴边或被裁
- 检查封面尺寸，推荐 1080×1440 或 1080×1920
- 字幕安全区自动检测：`--subtitles` 检查 SRT/ASS 单行宽度、阅读速度、边距；抽帧启发式检测烧录字幕是否贴边
- 生成 `qa-report.json` 机器可读质检报告
- 生成 `publish-package.md`：抖音 / 小红书 / YouTube Shorts 文案、标签和发布勾选清单

## 安装

先安装 FFmpeg，并确保 `ffmpeg`、`ffprobe` 在 PATH 中。

```bash
git clone https://github.com/laughing6656-arch/cn-shorts-publish-kit.git
cd cn-shorts-publish-kit
python -m pip install -e .
```

也可以不安装，直接从源码运行：

```bash
PYTHONPATH=src python -m cn_shorts check video.mp4
```

## 使用

只做质检：

```bash
cn-shorts check video.mp4 --cover cover.jpg --subtitles subtitles.ass
```

生成发布包：

```bash
cn-shorts pack video.mp4 \
  --cover cover.jpg \
  --title "AI训练接活，先别急着报名" \
  --description "先确认收款链路，再做一次性测评，别被时薪数字冲昏头。" \
  --tags "AI训练 数据标注 副业 短视频" \
  --platform douyin,xiaohongshu,shorts
```

输出目录默认是 `cn-shorts-output/`：

```text
cn-shorts-output/
  qa-report.json
  publish-package.md
  contact-sheet.jpg
  frame-1.jpg
  frame-2.jpg
  frame-3.jpg
```

示例输出见 [`examples/demo-output/`](examples/demo-output/)。

## 质检规则

| 项目 | 规则 |
|---|---|
| 画面比例 | 推荐 9:16 竖版；横版会报错 |
| 分辨率 | 低于 720×1280 会提醒；推荐 1080×1920 |
| 时长 | 短于 3 秒或超过 3 分钟会提醒确认 |
| 响度 | 约 -20 到 -10 LUFS 为常用区间；短视频常用约 -14 LUFS |
| 真峰值 | 高于 -1.0 dBTP 会提醒接近爆音 |
| 封面 | 推荐 1080×1440 或 1080×1920 |
| 字幕文件 | 单行建议 ≤18 个汉字单位，>22 报错；阅读速度 >12 字/秒提醒；ASS 边距太小提醒贴边/遮挡 |
| 烧录字幕 | 抽帧检测字幕区边缘高对比内容密度，给低/中/高贴边风险；繁忙背景可能误报，最终以抽帧图人工确认 |
| AI 标识 | 提醒按平台规则勾选 AI 生成标识 |

## 路线图

- [x] 字幕安全区自动检测：SRT/ASS 行宽、阅读速度、边距 + 烧录字幕贴边启发式检测
- [ ] 封面标题安全区模板
- [ ] Windows 一键运行包
- [ ] 与 AutoClip / Concat 的发布包格式互通

## 开发

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

## 说明

本项目只做本地质检和文案整理，不绕过平台规则，不自动登录或发布。请遵守各平台关于 AI 生成内容标识、版权和营销宣传的规则。

## License

MIT
