#!/usr/bin/env python3
"""Burn one caption line onto a video. Stdlib only. No network."""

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


def font_file() -> Path:
    candidates = [
        Path(r"C:\Windows\Fonts\arial.ttf"),
        Path(r"C:\Windows\Fonts\segoeui.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
        Path("/Library/Fonts/Arial.ttf"),
        Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RuntimeError("No sans-serif TTF font was found for captions.")


def escape_path(path: Path) -> str:
    return path.resolve().as_posix().replace("\\", "\\\\").replace(":", "\\:").replace("'", r"\'")


def escape_text(text: str) -> str:
    collapsed = " ".join(text.replace("\r", " ").split())
    return (
        collapsed.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", r"\'")
        .replace("%", r"\%")
        .replace(",", r"\,")
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Draw one caption line on a video.")
    parser.add_argument("path")
    parser.add_argument("--start", type=float, required=True)
    parser.add_argument("--end", type=float, required=True)
    parser.add_argument("--text", required=True)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if args.end <= args.start:
        return fail("--end must be later than --start.")
    if not args.text.strip():
        return fail("Caption text is empty.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    try:
        font = font_file()
    except RuntimeError as exc:
        return fail(str(exc))
    if args.output:
        dest = Path(args.output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        dest = source.with_name(f"{source.stem}-caption.mp4")
        number = 2
        while dest.exists():
            dest = source.with_name(f"{source.stem}-caption-{number}.mp4")
            number += 1
    if dest.resolve() == source.resolve():
        return fail("Refusing to overwrite the source file.")
    enable = f"between(t\\,{args.start:.3f}\\,{args.end:.3f})"
    draw = (
        "drawtext="
        f"fontfile='{escape_path(font)}':text='{escape_text(args.text)}':"
        "fontsize=28:fontcolor=white:borderw=2:bordercolor=black:"
        f"x=(w-text_w)/2:y=h-th-36:enable='{enable}'"
    )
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
            draw,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "copy",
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
        return fail(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "caption burn failed")
    json.dump({"source": str(source), "output": str(dest), "text": " ".join(args.text.split())}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
