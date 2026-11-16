#!/usr/bin/env python3
"""Save FFmpeg's representative thumbnail. Stdlib only. No network."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TIME = re.compile(r"pts_time:([0-9.]+)")


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def allocate(source: Path, output: str | None) -> Path:
    if output:
        dest = Path(output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(f"{source.stem}-thumb.jpg")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-thumb-{number}.jpg")
            number += 1
    if dest.resolve() == source.resolve():
        raise RuntimeError("Refusing to overwrite the source file.")
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(description="Write a representative JPEG frame.")
    parser.add_argument("path")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    try:
        dest = allocate(source, args.output)
    except RuntimeError as exc:
        return fail(str(exc))
    completed = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-i",
            str(source),
            "-vf",
            "thumbnail=100,showinfo",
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
    text = completed.stderr.decode("utf-8", errors="replace")
    if completed.returncode != 0 or not dest.is_file():
        return fail(text[-1200:] or "thumbnail failed")
    times = _TIME.findall(text)
    json.dump(
        {"path": str(source), "output": str(dest), "time": None if not times else round(float(times[-1]), 3)},
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
