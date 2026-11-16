---
name: trim-clip
description: >-
  Writes one time range from a local video to a new file. Use when the user
  asks to trim, clip, or keep a single in and out point, and not a multi-range edit.
---

# Trim one range

```bash
python scripts/trim_clip.py path/to/video.mp4 --start 1.5 --end 8
python scripts/trim_clip.py path/to/video.mp4 --start 1.5 --end 8 --output path/to/clip.mp4
```

Times are seconds on the source. For more than one range, build a plan and use `render-edl` instead. The source is not overwritten.
