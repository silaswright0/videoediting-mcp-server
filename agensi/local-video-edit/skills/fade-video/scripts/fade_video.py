#!/usr/bin/env python3
"""Fade one local clip in, out, or both. Stdlib only. No network."""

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
    parser = argparse.ArgumentParser(description="Fade a local video in or out.")
    parser.add_argument("path")
    parser.add_argument("--fade-in", type=float, default=0.0)
    parser.add_argument("--fade-out", type=float, default=0.0)
    parser.add_argument("--color", choices=("black", "white"), default="black")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.fade_in < 0 or args.fade_out < 0:
        return fail("Fade times cannot be negative.")
    if args.fade_in == 0 and args.fade_out == 0:
        return fail("Pass --fade-in, --fade-out, or both.")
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
    has_video = any(stream.get("codec_type") == "video" for stream in streams)
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    duration = float((payload.get("format") or {}).get("duration") or 0)
    if not has_video:
        return fail("A fade needs a video stream.")
    if duration and (args.fade_in + args.fade_out) >= duration:
        return fail(f"The fades are longer than the {duration:.3f}s clip.")
    if args.output:
        dest = Path(args.output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(f"{source.stem}-fade.mp4")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-fade-{number}.mp4")
            number += 1
    if dest.resolve() == source.resolve():
        return fail("Refusing to overwrite the source file.")
    video = "format=yuv420p"
    if args.fade_in:
        video += f",fade=t=in:st=0:d={args.fade_in:.3f}:color={args.color}"
    if args.fade_out:
        start = max(0.0, duration - args.fade_out)
        video += f",fade=t=out:st={start:.3f}:d={args.fade_out:.3f}:color={args.color}"
    command = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-y",
        "-v",
        "error",
        "-i",
        str(source),
        "-vf",
        video,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
    ]
    if has_audio:
        audio = "aformat=sample_rates=48000:channel_layouts=stereo"
        if args.fade_in:
            audio += f",afade=t=in:st=0:d={args.fade_in:.3f}"
        if args.fade_out:
            start = max(0.0, duration - args.fade_out)
            audio += f",afade=t=out:st={start:.3f}:d={args.fade_out:.3f}"
        command += ["-af", audio, "-c:a", "aac", "-b:a", "160k"]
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
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "fade failed")
    json.dump(
        {
            "source": str(source),
            "output": str(dest),
            "fade_in": args.fade_in,
            "fade_out": args.fade_out,
            "color": args.color,
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
