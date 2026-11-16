#!/usr/bin/env python3
"""Two-pass EBU R128 loudness normalization. Stdlib only. No network."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LOUDNESS = re.compile(r"\{\s*\"input_i\"\s*:.*?\}", re.DOTALL)


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description="Normalize integrated loudness.")
    parser.add_argument("path")
    parser.add_argument("--lufs", type=float, default=-16.0)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if not -30 <= args.lufs <= -8:
        return fail("--lufs must be between -30 and -8.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return fail("ffmpeg and ffprobe must both be on PATH.")
    probed = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-of", "json", str(source)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if probed.returncode != 0:
        return fail(probed.stderr.decode("utf-8", errors="replace")[-800:] or "ffprobe failed")
    streams = json.loads(probed.stdout.decode("utf-8")).get("streams") or []
    has_video = any(stream.get("codec_type") == "video" for stream in streams)
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    if not has_audio:
        return fail("This file has no audio stream to normalize.")
    if args.output:
        dest = Path(args.output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(f"{source.stem}-loudnorm.mp4")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-loudnorm-{number}.mp4")
            number += 1
    if dest.resolve() == source.resolve():
        return fail("Refusing to overwrite the source file.")
    measured_run = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-i",
            str(source),
            "-af",
            f"loudnorm=I={args.lufs}:TP=-1.5:LRA=11:print_format=json",
            "-f",
            "null",
            "-",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    text = measured_run.stderr.decode("utf-8", errors="replace")
    if measured_run.returncode != 0:
        return fail(text[-1200:] or "loudness measurement failed")
    matches = list(_LOUDNESS.finditer(text))
    if not matches:
        return fail("Audio is missing or silent, so loudness cannot be measured.")
    measured = json.loads(matches[-1].group(0))
    if str(measured.get("input_i")) in {"-inf", "inf", "nan", ""}:
        return fail("The audio is silent, so there is no loudness to normalize.")
    audio = (
        f"loudnorm=I={args.lufs}:TP=-1.5:LRA=11:"
        f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true"
    )
    command = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error", "-i", str(source), "-af", audio]
    command += ["-c:v", "copy"] if has_video else ["-vn"]
    command += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)]
    completed = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "loudness render failed")
    json.dump(
        {"source": str(source), "output": str(dest), "target_lufs": args.lufs, "measured_lufs": measured.get("input_i")},
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
