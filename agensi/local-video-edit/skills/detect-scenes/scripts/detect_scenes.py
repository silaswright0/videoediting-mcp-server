#!/usr/bin/env python3
"""Find hard cuts with FFmpeg's scene score. Stdlib only. No network, no output file."""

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
_SCORE = re.compile(r"lavfi\.scene_score=([0-9.]+)")


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description="Find hard cuts in a local video.")
    parser.add_argument("path")
    parser.add_argument("--threshold", type=float, default=0.3)
    parser.add_argument("--max-seconds", type=float, default=None)
    args = parser.parse_args()
    if not 0 < args.threshold < 1:
        return fail("threshold must be between 0 and 1.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    command = [ffmpeg, "-hide_banner", "-nostdin", "-i", str(source)]
    if args.max_seconds is not None:
        command += ["-t", f"{args.max_seconds:.3f}"]
    command += ["-vf", f"select='gt(scene,{args.threshold})',metadata=print", "-an", "-f", "null", "-"]
    completed = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    text = completed.stderr.decode("utf-8", errors="replace")
    if completed.returncode != 0:
        return fail(text[-1200:] or "scene detection failed")
    times = [float(item) for item in _TIME.findall(text)]
    scores = [float(item) for item in _SCORE.findall(text)]
    cuts = []
    last = -1.0
    for index, moment in enumerate(times):
        if moment - last < 0.4:
            continue
        score = scores[index] if index < len(scores) else None
        cuts.append({"time": round(moment, 3), "score": None if score is None else round(score, 3)})
        last = moment
    json.dump({"path": str(source), "threshold": args.threshold, "cuts": cuts}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
