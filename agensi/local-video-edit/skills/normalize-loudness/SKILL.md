---
name: normalize-loudness
description: >-
  Levels the loudness of a local video or audio file to a broadcast-style
  target. Use when the user asks to normalize audio, match loudness, or set
  LUFS. Picture is copied when the file has video.
---

# Normalize loudness

```bash
python scripts/normalize_loudness.py path/to/video.mp4
python scripts/normalize_loudness.py path/to/video.mp4 --lufs -16 --output path/to/leveled.mp4
```

This is two-pass EBU R128. `--lufs` must be from -30 to -8. The default is -16. The source is not overwritten.
