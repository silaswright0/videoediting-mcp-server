#!/usr/bin/env python3
"""Energy-flux onsets and a simple tempo estimate. Stdlib only. No network."""

from __future__ import annotations

import argparse
import array
import json
import shutil
import subprocess
import sys
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def duration_of(path: Path) -> float:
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
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace")[-800:] or "ffprobe failed")
    payload = json.loads(completed.stdout.decode("utf-8"))
    return float((payload.get("format") or {}).get("duration") or 0)


def main() -> int:
    parser = argparse.ArgumentParser(description="Find audio onsets in a local file.")
    parser.add_argument("path")
    parser.add_argument("--max-seconds", type=float, default=None)
    args = parser.parse_args()
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    try:
        duration = duration_of(source)
    except (RuntimeError, json.JSONDecodeError, ValueError) as exc:
        return fail(str(exc))
    if args.max_seconds is None and duration > 600:
        return fail("This audio is longer than 10 minutes. Pass --max-seconds.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    command = [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", str(source)]
    if args.max_seconds is not None:
        command += ["-t", f"{args.max_seconds:.3f}"]
    command += ["-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"]
    completed = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        return fail(completed.stderr.decode("utf-8", errors="replace")[-800:] or "audio decode failed")
    samples = array.array("h")
    raw = completed.stdout
    if len(raw) % 2:
        raw = raw[:-1]
    samples.frombytes(raw)
    window = 1024
    hop = 512
    sample_rate = 16000
    energies: list[float] = []
    for start in range(0, len(samples) - window, hop):
        total = 0.0
        for index in range(start, start + window, 4):
            value = samples[index] / 32768.0
            total += value * value
        energies.append(total / (window / 4))
    flux = [max(0.0, energies[i] - energies[i - 1]) for i in range(1, len(energies))]
    onsets: list[float] = []
    if flux:
        peak = max(flux)
        threshold = 0.35 * peak
        hop_sec = hop / sample_rate
        for index in range(1, len(flux) - 1):
            if flux[index] < threshold or flux[index] < flux[index - 1] or flux[index] <= flux[index + 1]:
                continue
            moment = (index + 1) * hop_sec
            if onsets and moment - onsets[-1] < 0.08:
                continue
            onsets.append(moment)
    tempo = None
    if len(onsets) >= 4:
        gaps = [onsets[i] - onsets[i - 1] for i in range(1, len(onsets))]
        gaps = [gap for gap in gaps if 60 / 180 <= gap <= 60 / 60]
        if gaps:
            gaps.sort()
            period = gaps[len(gaps) // 2]
            tempo = round(60.0 / period, 1) if period else None
    json.dump(
        {
            "path": str(source),
            "onset_count": len(onsets),
            "onsets": [round(item, 3) for item in onsets[:400]],
            "tempo_bpm": tempo,
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
