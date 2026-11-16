#!/usr/bin/env python3
"""Rewrite a whole file at a new speed. Pitch is preserved. Stdlib only. No network."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def atempo(speed: float) -> str:
    factors: list[float] = []
    remaining = speed
    while remaining > 2.000001:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.499999:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={item:.6f}" for item in factors)


def main() -> int:
    parser = argparse.ArgumentParser(description="Change the speed of a whole media file.")
    parser.add_argument("path")
    parser.add_argument("--speed", type=float, required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if not 0.25 <= args.speed <= 4:
        return fail("speed must be between 0.25 and 4.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    if args.output:
        dest = Path(args.output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        label = str(args.speed).replace(".", "p")
        dest = source.with_name(f"{source.stem}-x{label}.mp4")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-x{label}-{number}.mp4")
            number += 1
    if dest.resolve() == source.resolve():
        return fail("Refusing to overwrite the source file.")
    completed = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-i",
            str(source),
            "-vf",
            f"setpts=PTS/{args.speed:.6f},scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
            "-af",
            atempo(args.speed),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "speed change failed")
    json.dump({"source": str(source), "output": str(dest), "speed": args.speed}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
