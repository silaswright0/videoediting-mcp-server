---
name: detect-silence
description: >-
  Finds quiet gaps and the sounding ranges in a local video or audio file.
  Use when the user asks to cut silence, tighten dialogue, or find where
  someone is speaking.
---

# Detect silence

```bash
python scripts/detect_silence.py path/to/video.mp4
python scripts/detect_silence.py path/to/video.mp4 --threshold-db -40 --min-silence 0.45
```

`threshold-db` must be from -80 to -5. The JSON field `speech_regions` is what a keep-list starts from. Add about 0.12 seconds of pad on each side before rendering, then show that list to the user.

This skill does not write a video. Rendering is `render-edl`.
