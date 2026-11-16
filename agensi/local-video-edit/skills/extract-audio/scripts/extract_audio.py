#!/usr/bin/env python3
"""Extract an audio track. Stdlib only. No network. Does not overwrite the source."""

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
    parser = argparse.ArgumentParser(description="Copy audio out of a local media file.")
    parser.add_argument("path")
    parser.add_argument("--wav", action="store_true")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    ext = ".wav" if args.wav else ".m4a"
    if args.output:
        dest = Path(args.output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(source.stem + "-audio" + ext)
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-audio-{number}{ext}")
            number += 1
    if dest.resolve() == source.resolve():
        return fail("Refusing to overwrite the source file.")
    codec = ["-c:a", "pcm_s16le"] if args.wav else ["-c:a", "aac", "-b:a", "192k"]
    completed = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error", "-i", str(source), "-vn", *codec, str(dest)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "audio extract failed")
    json.dump({"source": str(source), "output": str(dest), "wav": args.wav}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
