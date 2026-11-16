---
name: render-edl
description: >-
  Renders an accepted edit decision list to a new video with FFmpeg. Use when
  the user has approved keep ranges and wants the finished cut, a trim of
  several ranges, or a speed change inside a planned edit.
---

# Render the edit

This is the skill that writes the finished video. Run it only after the user accepts the keep-list.

Write a JSON plan. `source` is the original file, even if measurements used a proxy. `output` is optional. Each segment needs `start` and `end`. `speed` is optional, from 0.25 to 4, and pitch is preserved. `transition` is optional. Leave it as `none` for hard cuts. Set it to `fade`, `dissolve`, `fadeblack`, `fadewhite`, `wipeleft`, `wiperight`, `slideleft`, or `slideright` to blend between ranges. `transition_sec` defaults to 0.5.

```bash
python scripts/render_edl.py path/to/edit-plan.json
```

```json
{
  "source": "path/to/source.mp4",
  "segments": [
    {"start": 1.2, "end": 18.4, "speed": 1},
    {"start": 22.0, "end": 40.5, "speed": 1}
  ],
  "normalize_audio": false,
  "transition": "fade",
  "transition_sec": 0.5
}
```

Read `output` and `duration_sec` from the script JSON. The source is never overwritten.
