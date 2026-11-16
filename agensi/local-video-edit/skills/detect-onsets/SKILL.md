---
name: detect-onsets
description: >-
  Finds percussive hits in local audio and estimates a tempo from their
  spacing. Use when the user asks for beats, musical cuts, or where to cut
  on the rhythm. A null tempo means the audio has no stable pulse.
---

# Detect onsets

```bash
python scripts/detect_onsets.py path/to/video.mp4
python scripts/detect_onsets.py path/to/audio.wav --max-seconds 180
```

This is an energy-flux measurement, meant for music with clear hits. Use `detect-silence` for speech. The script prints JSON and does not write a file. Audio longer than 10 minutes needs `--max-seconds`.
