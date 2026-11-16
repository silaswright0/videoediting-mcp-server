---
name: burn-captions
description: >-
  Burns one line of text onto a local video for a start and end time. Use when
  the user asks to add a caption, subtitle, or on-screen title to a video.
---

# Burn one caption

```bash
python scripts/burn_captions.py path/to/video.mp4 --start 0.4 --end 2.5 --text "Hello"
```

The text is one line. Times are seconds on the file you pass, which should be the rendered cut when ranges were removed. The source is not overwritten. Run it again on the new file for another line.
