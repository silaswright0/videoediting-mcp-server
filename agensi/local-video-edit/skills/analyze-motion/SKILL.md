---
name: analyze-motion
description: >-
  Scores how much the picture changes over time by comparing sampled frames.
  Use when the user asks where a video is moving, which parts are static, or
  whether action is worth keeping.
---

# Analyze motion

```bash
python scripts/analyze_motion.py path/to/video.mp4
python scripts/analyze_motion.py path/to/video.mp4 --max-seconds 120
```

The JSON `peak` is the strongest frame-to-frame change. A single short spike is usually a cut. `active_ranges` are stretches that stay above the noise floor. This skill does not write a video. Files longer than 20 minutes need `--max-seconds`.
