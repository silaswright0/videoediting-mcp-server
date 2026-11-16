#!/usr/bin/env python3
"""Write a small H.264 proxy. Stdlib only. No network. Does not overwrite the source."""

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


def allocate(source: Path, output: str | None) -> Path:
    if output:
        dest = Path(output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(f"{source.stem}-proxy.mp4")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-proxy-{number}.mp4")
            number += 1
    if dest.resolve() == source.resolve():
        raise RuntimeError("Refusing to overwrite the source file.")
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(description="Write a smaller analysis copy.")
    parser.add_argument("path")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.width < 160 or args.width > 1920:
        return fail("width must be between 160 and 1920.")
    width = args.width - 1 if args.width % 2 else args.width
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
            "-v",
            "error",
            "-i",
            str(source),
            "-vf",
            f"scale={width}:-2",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-c:a",
            "aac",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-b:a",
            "96k",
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
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "proxy encode failed")
    json.dump({"path": str(source), "output": str(dest), "proxy_width": width}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
