# Changelog

## Unreleased

- 仓库门面更新：GitHub Actions CI（Python 3.10/3.12 + FFmpeg 跑全部测试）、CONTRIBUTING 贡献指南、中文 Issue 模板（Bug 报告 / 功能建议）、README 增加 CI badge 与真实运行终端演示图、英文 README 扩充至与中文版基本对应。

## 0.2.0

- 新增字幕安全区自动检测：
  - `--subtitles file.srt/.ass` 检查单行宽度（汉字单位）、每条行数、阅读速度、过短显示时长；
  - ASS 样式检查左右边距和底部边距，提醒贴边和被平台文案区遮挡的风险；
  - 烧录字幕贴边启发式检测：抽帧分析字幕区左右/底部边缘的高对比内容密度，给出低/中/高风险提示（可用 `--no-burned-check` 跳过）。

## 0.1.0

- 首个版本：竖版规格、响度/真峰值、封面尺寸检查，抽帧 contact sheet，抖音/小红书/YouTube Shorts 发布包生成。
