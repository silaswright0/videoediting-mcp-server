---
name: concat-media
description: >-
  Joins two or more local videos, in order, into one new file. Use when the
  user asks to concatenate, append, combine clips, or place a simple
  transition between them.
---

# Concatenate clips

```bash
python scripts/concat_media.py a.mp4 b.mp4
python scripts/concat_media.py a.mp4 b.mp4 --transition fade --transition-duration 0.5
```

`--transition` is `none`, `fade`, `dissolve`, `fadeblack`, `fadewhite`, `wipeleft`, `wiperight`, `slideleft`, or `slideright`. `none` is a hard cut. Each clip must be longer than the transition. Audio crossfades with the picture.

Every input needs video, or every input is audio-only. Audio must be on all of them or on none. The sources are not modified.
