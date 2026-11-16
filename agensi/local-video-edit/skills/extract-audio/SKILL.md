---
name: extract-audio
description: >-
  Copies the audio track out of a local video. Use when the user asks to
  extract audio, make a WAV, or save the soundtrack without the picture.
---

# Extract audio

```bash
python scripts/extract_audio.py path/to/video.mp4
python scripts/extract_audio.py path/to/video.mp4 --wav --output path/to/audio.wav
```

The default file is AAC in an m4a. `--wav` writes PCM. The video is not modified.
