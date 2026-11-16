---
name: check-ffmpeg
description: >-
  Checks that ffmpeg and ffprobe are installed. Use when the user asks to edit
  a video, set up local video tools, or a media command failed because FFmpeg
  was missing.
---

# Check FFmpeg

Run this before any other video skill.

```bash
python scripts/check_ffmpeg.py
```

Read the JSON. `ok` is true only when both programs are on `PATH`. If it is false, ask the user to install FFmpeg and stop. Do not try to download it.
