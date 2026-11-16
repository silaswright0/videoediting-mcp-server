#!/usr/bin/env python3
"""Print a compact probe of one local media file.

Standard library only. Runs ffprobe on the given path and writes JSON to
stdout. No network access and no writes.

Usage:
    python probe_media.py path/to/video.mp4
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return number


def _int(value: object) -> int | None:
    number = _float(value)
    return None if number is None else int(number)


def _rate(value: object) -> float | None:
    if value is None:
        return None
    text = str(value)
    if text in {"", "0/0", "N/A"}:
        return None
    if "/" in text:
        numerator, _, denominator = text.partition("/")
        den = _float(denominator)
        num = _float(numerator)
        if num is None or not den:
            return None
        return num / den
    return _float(text)


def _channels(stream: dict) -> int | None:
    direct = _int(stream.get("channels"))
    if direct:
        return direct
    layout = stream.get("ch_layout")
    if isinstance(layout, dict):
        return _int(layout.get("nb_channels"))
    return None


def summarize(payload: dict, path: Path) -> dict:
    streams = payload.get("streams") or []
    container = payload.get("format") or {}
    videos = [stream for stream in streams if stream.get("codec_type") == "video"]
    audios = [stream for stream in streams if stream.get("codec_type") == "audio"]
    video = videos[0] if videos else {}
    audio = audios[0] if audios else {}
    duration = _float(container.get("duration"))
    if duration is None:
        duration = _float(video.get("duration")) or _float(audio.get("duration"))
    fps = _rate(video.get("avg_frame_rate") or video.get("r_frame_rate")) if video else None
    return {
        "path": str(path),
        "format": container.get("format_name"),
        "duration_sec": None if duration is None else round(duration, 3),
        "size_bytes": _int(container.get("size")),
        "bit_rate": _int(container.get("bit_rate")),
        "has_video": bool(videos),
        "has_audio": bool(audios),
        "width": _int(video.get("width")),
        "height": _int(video.get("height")),
        "fps": None if fps is None else round(fps, 3),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "sample_rate": _int(audio.get("sample_rate")),
        "channels": _channels(audio) if audio else None,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python probe_media.py <media-file>", file=sys.stderr)
        return 2
    source = Path(sys.argv[1]).expanduser().resolve()
    if not source.is_file():
        print(f"File not found: {source}", file=sys.stderr)
        return 1
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        print("ffprobe is not on PATH. Install FFmpeg and try again.", file=sys.stderr)
        return 1
    completed = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(source),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        print(detail[-1000:] or "ffprobe failed", file=sys.stderr)
        return completed.returncode
    try:
        payload = json.loads(completed.stdout.decode("utf-8"))
    except json.JSONDecodeError:
        print("ffprobe returned data that is not JSON.", file=sys.stderr)
        return 1
    json.dump(summarize(payload, source), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
