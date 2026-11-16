#!/usr/bin/env python3
"""Write one source range to a new file. Stdlib only. No network."""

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


def main() -> int:
    parser = argparse.ArgumentParser(description="Trim one range from a local file.")
    parser.add_argument("path")
    parser.add_argument("--start", type=float, required=True)
    parser.add_argument("--end", type=float, required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.end <= args.start:
        return fail("--end must be later than --start.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return fail("ffmpeg and ffprobe must both be on PATH.")
    probed = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-of", "json", str(source)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if probed.returncode != 0:
        return fail(probed.stderr.decode("utf-8", errors="replace")[-800:] or "ffprobe failed")
    duration = float((json.loads(probed.stdout.decode("utf-8")).get("format") or {}).get("duration") or 0)
    end = min(args.end, duration) if duration else args.end
    if duration and args.start >= duration:
        return fail(f"Start {args.start:.3f}s is past the end of a {duration:.3f}s file.")
    if args.output:
        dest = Path(args.output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(f"{source.stem}-trim.mp4")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-trim-{number}.mp4")
            number += 1
    if dest.resolve() == source.resolve():
        return fail("Refusing to overwrite the source file.")
    fast = max(0.0, args.start - 5.0)
    local = args.start - fast
    local_end = local + (end - args.start)
    completed = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{fast:.3f}",
            "-i",
            str(source),
            "-vf",
            f"trim=start={local:.3f}:end={local_end:.3f},setpts=PTS-STARTPTS,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
            "-af",
            f"atrim=start={local:.3f}:end={local_end:.3f},asetpts=PTS-STARTPTS",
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
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "trim failed")
    json.dump({"source": str(source), "output": str(dest), "start": args.start, "end": round(end, 3)}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
