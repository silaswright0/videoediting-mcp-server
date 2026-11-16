#!/usr/bin/env python3
"""Join media files in order. Stdlib only. No network. Does not overwrite a source."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def run(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not on PATH. Install FFmpeg and try again.")
    completed = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-y", "-v", "error", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace")[-1200:] or "ffmpeg failed")


def probe(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe is not on PATH.")
    completed = subprocess.run(
        [ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace")[-800:] or "ffprobe failed")
    payload = json.loads(completed.stdout.decode("utf-8"))
    streams = payload.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = any(stream.get("codec_type") == "audio" for stream in streams)
    duration = float((payload.get("format") or {}).get("duration") or 0)
    return {
        "path": str(path),
        "has_video": video is not None,
        "has_audio": audio,
        "width": None if video is None else int(video["width"]),
        "height": None if video is None else int(video["height"]),
        "duration": duration,
    }


TRANSITIONS = {
    "fade",
    "dissolve",
    "fadeblack",
    "fadewhite",
    "wipeleft",
    "wiperight",
    "slideleft",
    "slideright",
}


def crossfade(parts: list[Path], dest: Path, kind: str, duration: float, has_audio: bool) -> None:
    durations = [probe(part)["duration"] for part in parts]
    if any(item <= duration + 0.05 for item in durations):
        raise RuntimeError("Each clip must be longer than the transition.")
    filters = []
    for index in range(len(parts)):
        filters.append(f"[{index}:v]fps=30,format=yuv420p,setsar=1[v{index}]")
        if has_audio:
            filters.append(f"[{index}:a]aformat=sample_rates=48000:channel_layouts=stereo[a{index}]")
    offset = durations[0] - duration
    previous = "v0"
    for index in range(1, len(parts)):
        label = "vout" if index == len(parts) - 1 else f"vx{index}"
        filters.append(
            f"[{previous}][v{index}]xfade=transition={kind}:duration={duration:.3f}:offset={offset:.3f}[{label}]"
        )
        previous = label
        offset += durations[index] - duration
    if has_audio:
        previous_audio = "a0"
        for index in range(1, len(parts)):
            label = "aout" if index == len(parts) - 1 else f"ax{index}"
            filters.append(f"[{previous_audio}][a{index}]acrossfade=d={duration:.3f}[{label}]")
            previous_audio = label
    args: list[str] = []
    for part in parts:
        args += ["-i", str(part)]
    args += ["-filter_complex", ";".join(filters), "-map", "[vout]"]
    if has_audio:
        args += ["-map", "[aout]", "-c:a", "aac", "-b:a", "160k"]
    else:
        args += ["-an"]
    args += [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(dest),
    ]
    run(args)


def main() -> int:
    parser = argparse.ArgumentParser(description="Join local media files in order.")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--output", default=None)
    parser.add_argument("--transition", default="none")
    parser.add_argument("--transition-duration", type=float, default=0.5)
    args = parser.parse_args()
    if args.transition != "none" and args.transition not in TRANSITIONS:
        return fail("transition must be none, fade, dissolve, fadeblack, fadewhite, wipeleft, wiperight, slideleft, or slideright.")
    if args.transition != "none" and not 0.1 <= args.transition_duration <= 2:
        return fail("transition-duration must be between 0.1 and 2 seconds.")
    if len(args.paths) < 2:
        return fail("concat needs at least two files.")
    try:
        infos = [probe(Path(path).expanduser().resolve()) for path in args.paths]
        if any(info["has_video"] for info in infos) and not all(info["has_video"] for info in infos):
            raise RuntimeError("Every file needs video, or every file needs to be audio-only.")
        if any(info["has_audio"] for info in infos) and not all(info["has_audio"] for info in infos):
            raise RuntimeError("Every file needs audio, or none of them.")
        first = Path(infos[0]["path"])
        if args.output:
            dest = Path(args.output).expanduser().resolve()
            dest.parent.mkdir(parents=True, exist_ok=True)
        else:
            dest = first.with_name(f"{first.stem}-concat.mp4")
            number = 2
            while dest.exists():
                dest = first.with_name(f"{first.stem}-concat-{number}.mp4")
                number += 1
        if any(dest.resolve() == Path(info["path"]).resolve() for info in infos):
            raise RuntimeError("Refusing to overwrite a source file.")
        width = infos[0]["width"] or 2
        height = infos[0]["height"] or 2
        if width % 2:
            width -= 1
        if height % 2:
            height -= 1
        with tempfile.TemporaryDirectory(prefix="videoedit-") as temp_name:
            temp = Path(temp_name)
            parts: list[Path] = []
            for index, info in enumerate(infos):
                part = temp / f"part-{index:03d}.mp4"
                filters = []
                if info["has_video"]:
                    filters = [
                        "-vf",
                        f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "veryfast",
                        "-crf",
                        "20",
                    ]
                else:
                    filters = ["-vn"]
                if info["has_audio"]:
                    filters += ["-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "160k"]
                else:
                    filters += ["-an"]
                run(["-i", info["path"], *filters, str(part)])
                parts.append(part)
            if args.transition != "none":
                if not all(info["has_video"] for info in infos):
                    raise RuntimeError("A picture transition needs video in every file.")
                crossfade(parts, dest, args.transition, args.transition_duration, all(info["has_audio"] for info in infos))
            else:
                listing = temp / "concat.txt"
                lines = []
                for part in parts:
                    escaped = part.resolve().as_posix().replace("'", "'\\''")
                    lines.append(f"file '{escaped}'")
                listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
                run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(dest)])
        result = probe(dest)
    except (OSError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        return fail(str(exc))
    json.dump(
        {
            "output": result["path"],
            "duration_sec": round(result["duration"], 3),
            "sources": [info["path"] for info in infos],
            "transition": args.transition,
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
