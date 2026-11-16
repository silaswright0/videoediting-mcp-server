#!/usr/bin/env python3
"""Find quiet gaps with FFmpeg silencedetect. Stdlib only. No network, no output file."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_START = re.compile(r"silence_start:\s*([0-9.]+)")
_END = re.compile(r"silence_end:\s*([0-9.]+)")


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def probe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe is not on PATH. Install FFmpeg and try again.")
    completed = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace")[-800:]
        raise RuntimeError(detail or "ffprobe failed")
    payload = json.loads(completed.stdout.decode("utf-8"))
    return float((payload.get("format") or {}).get("duration") or 0)


def complement(silences: list[tuple[float, float]], duration: float) -> list[tuple[float, float]]:
    spans: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in silences:
        if start > cursor + 0.001:
            spans.append((cursor, start))
        cursor = max(cursor, end)
    if duration > cursor + 0.001:
        spans.append((cursor, duration))
    return spans


def main() -> int:
    parser = argparse.ArgumentParser(description="Find silence ranges in a local media file.")
    parser.add_argument("path")
    parser.add_argument("--threshold-db", type=float, default=-40.0)
    parser.add_argument("--min-silence", type=float, default=0.45)
    parser.add_argument("--max-seconds", type=float, default=None)
    args = parser.parse_args()
    if not -80 <= args.threshold_db <= -5:
        return fail("threshold-db must be between -80 and -5.")
    if args.min_silence <= 0:
        return fail("min-silence must be positive.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    try:
        duration = probe_duration(source)
    except (RuntimeError, json.JSONDecodeError, ValueError) as exc:
        return fail(str(exc))
    command = [ffmpeg, "-hide_banner", "-nostdin", "-i", str(source)]
    if args.max_seconds is not None:
        command += ["-t", f"{args.max_seconds:.3f}"]
    command += ["-af", f"silencedetect=noise={args.threshold_db}dB:d={args.min_silence}", "-f", "null", "-"]
    completed = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    text = completed.stderr.decode("utf-8", errors="replace")
    if completed.returncode != 0:
        return fail(text[-1200:] or "silencedetect failed")
    starts = [float(item) for item in _START.findall(text)]
    ends = [float(item) for item in _END.findall(text)]
    silences: list[tuple[float, float]] = []
    for index, start in enumerate(starts):
        end = ends[index] if index < len(ends) else duration
        end = min(end, duration) if duration else end
        if end - start >= args.min_silence:
            silences.append((max(0.0, start), end))
    analyzed = min(duration, args.max_seconds) if args.max_seconds else duration
    speech = complement(silences, analyzed)

    def rows(items: list[tuple[float, float]]) -> list[dict]:
        return [{"start": round(a, 3), "end": round(b, 3), "duration": round(b - a, 3)} for a, b in items]

    silence_sec = sum(end - start for start, end in silences)
    json.dump(
        {
            "path": str(source),
            "duration_sec": round(duration, 3),
            "analyzed_duration_sec": round(analyzed, 3),
            "threshold_db": args.threshold_db,
            "min_silence_sec": args.min_silence,
            "silence_sec": round(silence_sec, 3),
            "silences": rows(silences),
            "speech_regions": rows(speech),
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
