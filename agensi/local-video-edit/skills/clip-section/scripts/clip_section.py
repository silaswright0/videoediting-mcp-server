#!/usr/bin/env python3
"""Copy one short section to a new file. Stdlib only. No network."""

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
    parser = argparse.ArgumentParser(description="Copy one section of a local file.")
    parser.add_argument("path")
    parser.add_argument("--start", type=float, required=True)
    parser.add_argument("--end", type=float, default=None)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if (args.end is None) == (args.duration is None):
        return fail("Pass --end or --duration, not both.")
    if args.duration is not None and args.duration <= 0:
        return fail("--duration must be greater than zero.")
    end_time = args.end if args.end is not None else args.start + args.duration
    if end_time <= args.start:
        return fail("The section end must be later than --start.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return fail("ffmpeg and ffprobe must both be on PATH.")
    probed = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if probed.returncode != 0:
        return fail(probed.stderr.decode("utf-8", errors="replace")[-800:] or "ffprobe failed")
    payload = json.loads(probed.stdout.decode("utf-8"))
    streams = payload.get("streams") or []
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    duration = float((payload.get("format") or {}).get("duration") or 0)
    end = min(end_time, duration) if duration else end_time
    if duration and args.start >= duration:
        return fail(f"Start {args.start:.3f}s is past the end of a {duration:.3f}s file.")
    if args.output:
        dest = Path(args.output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(f"{source.stem}-clip.mp4")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-clip-{number}.mp4")
            number += 1
    if dest.resolve() == source.resolve():
        return fail("Refusing to overwrite the source file.")
    fast = max(0.0, args.start - 5.0)
    local = args.start - fast
    local_end = local + (end - args.start)
    command = [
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
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
    ]
    if has_audio:
        command += [
            "-af",
            f"atrim=start={local:.3f}:end={local_end:.3f},asetpts=PTS-STARTPTS",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
        ]
    else:
        command += ["-an"]
    command += ["-movflags", "+faststart", str(dest)]
    completed = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "clip failed")
    json.dump({"source": str(source), "output": str(dest), "start": args.start, "end": round(end, 3)}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
