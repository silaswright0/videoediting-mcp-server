---
name: suggest-thumbnail
description: >-
  Picks one representative frame from a local video and saves it as a JPEG.
  Use when the user asks for a thumbnail, poster frame, or cover image.
---

# Suggest thumbnail

```bash
python scripts/suggest_thumbnail.py path/to/video.mp4
python scripts/suggest_thumbnail.py path/to/video.mp4 --output path/to/thumb.jpg
```

FFmpeg's thumbnail filter chooses the frame closest to the clip's average colors. The JSON includes `output` and, when FFmpeg reports it, `time`. The source video is not modified.
