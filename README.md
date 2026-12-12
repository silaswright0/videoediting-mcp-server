[![M8ven Score](https://m8ven.ai/badge/mcp/silaswright0-videoediting-mcp-server-fqz0jx?v=90c0b329370c03e3034a3ee8c31f0bd3)](https://m8ven.ai/mcp/silaswright0-videoediting-mcp-server-fqz0jx?s=readme)
# video-edit

A local [MCP](https://modelcontextprotocol.io) server for video editing. FFmpeg decodes and encodes. Measurements are classical signal processing, so the server needs no API key and does not call a hosted model.

## Design

An edit is an **edit decision list**: ordered source ranges, each with an in-point, an out-point, and a playback speed. Analysis proposes that list. Rendering writes a new file and leaves the source alone.

```
MCP client
    │  probe / analyze_timeline / render_edl
    ▼
video-edit server
    ├── FFmpeg    decode, trim, encode, loudness, captions
    └── NumPy     silence, shots, motion, onsets, thumbnail score
```

| Question | Method | What it is good at |
| --- | --- | --- |
| Where is the dialogue? | Short-window RMS energy, threshold in dB | Speech gaps |
| Where does the shot change? | Bhattacharyya distance between 8×8×8 color histograms | Hard cuts |
| Is the picture moving? | Mean absolute luminance difference | Action, camera moves, and one-frame cut spikes |
| Where is the beat? | Spectral flux, then autocorrelation between 60 and 180 BPM | Percussive music |
| Which frame represents the clip? | Laplacian variance, reduced when the frame is crushed black or white | Thumbnails |

Long files: `make_proxy` writes a 640px H.264 proxy. Analyze the proxy, then `render_edl` against the original. Times match. Picture tools refuse an unbounded pass on a video longer than 20 minutes and ask for `max_seconds` or a proxy. Silence removal and the final render still run on the original, including a long dialogue track.

## Tools

`health` · `probe_media` · `analyze_timeline` · `detect_silence` · `detect_scenes` · `analyze_motion` · `detect_onsets` · `suggest_thumbnail` · `make_proxy` · `render_edl` · `remove_silence` · `trim` · `clip_section` · `change_speed` · `concat_media` · `fade_video` · `extract_audio` · `extract_frame` · `normalize_loudness` · `burn_captions`

`analyze_timeline` is the planning call: one audio decode and one scaled video decode. The `rough_cut` prompt walks a client through probe → timeline → edit decision list → render.

`remove_silence` is the automatic version of that list. It drops gaps under the energy threshold (default −40 dB, at least 0.45 s) and keeps `pad_sec` (default 0.12 s) on each side so word edges stay.

Loudness uses FFmpeg's two-pass `loudnorm` (EBU R128). The default target is −16 LUFS.

## Requirements

- Python 3.11+
- FFmpeg, with `ffmpeg` and `ffprobe` on `PATH` (this machine already has both)
- No GPU, account, or model download

## Run

From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
```

Cursor launches the server over stdio. Project config is in `.cursor/mcp.json` (same contents as `examples/cursor.mcp.json`). New files go to `outputs/` unless a tool is given an `output` path. `health` reports the directory it is actually using.

Restart the MCP server in Cursor after the first install so it picks up the config. Then ask it to probe a local file and plan a rough cut.

## Layout

```
src/videoedit_mcp/
  server.py    MCP tools and the rough_cut prompt
  dsp.py       NumPy measurements, no FFmpeg
  analyze.py   decode a file and measure it
  edit.py      trim, join, speed, loudness, captions, EDL render
  media.py     FFmpeg and ffprobe subprocess wrappers
  paths.py     input checks and output paths
```

FFmpeg is always invoked as an argument list with stdin detached, so a filename cannot become a shell command.

## Limits

- Shot detection is tuned for hard cuts. Dissolves need a higher `scene_sensitivity` and can still be missed.
- Speech is not transcribed. A later local speech model can sit beside these tools; this version does not download one.
- Exports are re-encoded to H.264 + AAC so segments can be joined exactly. Picture is copied only for loudness normalization.
- Picture analysis refuses an unbounded pass once a video is longer than 20 minutes. Audio measurements and renders still run on that file.
- Analysis audio is loaded as 16 kHz mono. One hour is about 115 MB of samples.
- Burned captions need a system TTF (Arial or Segoe UI on Windows) and draw one line per cue.
