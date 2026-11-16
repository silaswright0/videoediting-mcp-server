---
name: fade-video
description: >-
  Fades a local video in at the start, out at the end, or both. Use when the
  user asks for a fade in, fade out, fade to black, or a simple fade on one
  clip. For a blend between two clips, use concat-media.
---

# Fade one clip

```bash
python scripts/fade_video.py path/to/clip.mp4 --fade-in 0.4 --fade-out 0.6
python scripts/fade_video.py path/to/clip.mp4 --fade-out 1 --color black
```

`--color` is `black` or `white`. Give at least one of `--fade-in` and `--fade-out`. Each fade must be shorter than the clip. Audio fades with the picture. The source is not overwritten.
