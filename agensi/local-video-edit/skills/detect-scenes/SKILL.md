---
name: detect-scenes
description: >-
  Finds hard visual cuts in a local video with FFmpeg's scene score. Use when
  the user asks where the shot changes, wants to split on cuts, or is planning
  a rough cut.
---

# Detect scenes

```bash
python scripts/detect_scenes.py path/to/video.mp4
python scripts/detect_scenes.py path/to/video.mp4 --threshold 0.3
```

`threshold` is FFmpeg's scene score from 0 to 1. Hard cuts land higher than dissolves. The JSON `cuts` list is times on the source. This skill does not write a video.
