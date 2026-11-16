#!/usr/bin/env python3
"""Save one video frame as a JPEG. Stdlib only. No network."""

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
    parser = argparse.ArgumentParser(description="Grab one frame from a local video.")
    parser.add_argument("path")
    parser.add_argument("--time", type=float, required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.time < 0:
        return fail("--time must be zero or positive.")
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
        dest = source.with_name(f"{source.stem}-frame.jpg")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-frame-{number}.jpg")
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
            "-ss",
            f"{args.time:.3f}",
            "-i",
            str(source),
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(dest),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0 or not dest.is_file():
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "frame extract failed")
    json.dump({"source": str(source), "time": round(args.time, 3), "output": str(dest)}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
