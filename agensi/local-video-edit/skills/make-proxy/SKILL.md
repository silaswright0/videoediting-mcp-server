---
name: make-proxy
description: >-
  Writes a smaller H.264 copy of a local video so later measurements decode
  less data. Use when the user has a long or large video and wants to analyze
  it before editing. Times on the proxy match the original.
---

# Make proxy

```bash
python scripts/make_proxy.py path/to/video.mp4
python scripts/make_proxy.py path/to/video.mp4 --width 640 --output path/to/proxy.mp4
```

Measure the proxy with the preparation skills. Pass the original path to `render-edl`. The source is not modified.
