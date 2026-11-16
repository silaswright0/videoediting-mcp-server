---
name: clip-section
description: >-
  Copies a short section of a local video into its own file. Use when the user
  asks to clip a small section, grab a few seconds, pull one moment, or cut a
  single in and out point.
---

# Clip a section

```bash
python scripts/clip_section.py path/to/video.mp4 --start 12 --duration 3
python scripts/clip_section.py path/to/video.mp4 --start 12 --end 15 --output path/to/moment.mp4
```

Pass `--duration` or `--end`, not both. Times are seconds on the source. For several ranges, or a transition between them, use `render-edl`. The source is not overwritten.
