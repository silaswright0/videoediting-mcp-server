---
name: remove-silence
description: >-
  Cuts quiet gaps out of a local video and writes the tight result immediately.
  Use only when the user explicitly wants an automatic silence removal with no
  review of the keep-list. Otherwise use detect-silence and then render-edl.
---

# Remove silence automatically

```bash
python scripts/remove_silence.py path/to/video.mp4
python scripts/remove_silence.py path/to/video.mp4 --threshold-db -40 --min-silence 0.45 --pad 0.12
```

The script keeps about `--pad` seconds around each sounding region. If nothing qualifies, it writes no file and returns `changed: false`. Prefer showing `detect-silence` ranges and rendering with `render-edl` when the user should approve the cut.
