# cn-shorts-publish-kit

A local pre-publish QA and publish-package generator for Chinese short-video creators.

It checks vertical format, loudness, true peak, cover size, and subtitle-safe-area frames, then generates ready-to-paste copy and checklists for Douyin, Xiaohongshu, and YouTube Shorts.

No account login. No auto-posting. No API key. Python + FFmpeg only.

```bash
cn-shorts pack video.mp4 \
  --cover cover.jpg \
  --title "My video title" \
  --description "One-line summary" \
  --tags "AI creator tools" \
  --platform douyin,xiaohongshu,shorts
```

See the Chinese README for full documentation.

## License

MIT
