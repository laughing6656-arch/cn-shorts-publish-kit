# 贡献指南

欢迎提 Issue 和 PR。这个工具的定位很窄：**本地**短视频发布前质检 + 发布包生成。不登录账号、不自动发布、不需要 API Key——请不要提交绕过平台规则、自动登录或自动发布相关的功能。

## 本地开发

依赖：Python ≥ 3.10、FFmpeg（`ffmpeg`、`ffprobe` 在 PATH 中）。

```bash
git clone https://github.com/laughing6656-arch/cn-shorts-publish-kit.git
cd cn-shorts-publish-kit
python -m pip install -e .   # 或不安装，运行时加 PYTHONPATH=src
```

## 跑测试

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

提交 PR 前请确保全部测试通过。新增检查规则或修复 bug 时，请在 `tests/test_cli.py` 里补对应的单元测试。

## 提 Issue

- Bug：用 Bug 报告模板，写清操作系统、Python/FFmpeg 版本、完整命令和输出。视频文件不用上传，描述规格（分辨率、时长、编码）即可；能复现的最小命令最有帮助。
- 功能建议：用功能建议模板，说明你发布前实际踩过的坑，以及希望工具怎么查。真实场景比功能清单更有说服力。

## 提 PR

1. Fork 后从 `main` 切分支，一个 PR 只做一件事。
2. 代码风格：跟现有 `src/cn_shorts/cli.py` 保持一致——标准库优先、不引入新依赖（确需引入先在 Issue 里讨论）、函数小而直白、中文提示信息面向创作者说人话。
3. 质检规则类改动请在 PR 描述里写明阈值依据（平台规则、实测经验等），不要凭空定数字。
4. 更新 `CHANGELOG.md` 的 Unreleased 段，记一条你的改动。

## 说明

启发式检测（如烧录字幕贴边风险）会有误报，提示文案请保持「提醒人工确认」的口径，不要写成确定结论。
