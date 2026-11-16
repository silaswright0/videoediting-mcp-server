---
name: extract-frame
description: >-
  Saves one frame from a local video as a JPEG at a chosen timestamp. Use when
  the user asks for a still, a frame at a specific time, or a picture from the video.
---

# Extract one frame

```bash
python scripts/extract_frame.py path/to/video.mp4 --time 2.5
python scripts/extract_frame.py path/to/video.mp4 --time 2.5 --output path/to/frame.jpg
```

`--time` is seconds on the source. The video is not modified.
