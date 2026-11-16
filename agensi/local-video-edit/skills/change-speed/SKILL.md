---
name: change-speed
description: >-
  Writes a faster or slower copy of a whole local video and keeps the audio
  pitch. Use when the user asks to speed up, slow down, or change playback
  rate for the entire file.
---

# Change speed

```bash
python scripts/change_speed.py path/to/video.mp4 --speed 1.5
python scripts/change_speed.py path/to/video.mp4 --speed 0.5 --output path/to/slow.mp4
```

`speed` must be from 0.25 to 4. Pitch stays the same. For a faster section inside a longer edit, put `speed` on that segment and use `render-edl`.
