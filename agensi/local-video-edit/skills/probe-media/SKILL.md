---
name: probe-media
description: >-
  Reads duration, codecs, frame size, and whether a local file has picture and
  audio. Use when the user asks to probe a video, inspect a media file, or
  before planning an edit.
---

# Probe media

```bash
python scripts/probe_media.py path/to/video.mp4
```

The script writes JSON and does not create a file. Use `duration_sec` to decide whether a later measurement should be limited, and `has_audio` / `has_video` to choose the next skill.
