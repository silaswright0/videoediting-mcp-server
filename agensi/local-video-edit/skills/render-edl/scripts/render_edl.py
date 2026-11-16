#!/usr/bin/env python3
"""Render a JSON edit decision list with FFmpeg. Stdlib only. No network."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_LOUDNESS = re.compile(r"\{\s*\"input_i\"\s*:.*?\}", re.DOTALL)
_TRANSITIONS = {
    "fade",
    "dissolve",
    "fadeblack",
    "fadewhite",
    "wipeleft",
    "wiperight",
    "slideleft",
    "slideright",
}


def fail(message: str, code: int = 1) -> int:
    print(message, file=sys.stderr)
    return code


def run(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not on PATH. Install FFmpeg and try again.")
    completed = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-y", *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace")[-1500:]
        raise RuntimeError(detail or "ffmpeg failed")


def probe(path: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe is not on PATH. Install FFmpeg and try again.")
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
    videos = [stream for stream in streams if stream.get("codec_type") == "video"]
    audios = [stream for stream in streams if stream.get("codec_type") == "audio"]
    duration = float((payload.get("format") or {}).get("duration") or 0)
    return {
        "path": str(path),
        "duration": duration,
        "has_video": bool(videos),
        "has_audio": bool(audios),
        "size": int((payload.get("format") or {}).get("size") or 0),
    }


def atempo(speed: float) -> str:
    factors: list[float] = []
    remaining = speed
    while remaining > 2.000001:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.499999:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={factor:.6f}" for factor in factors)


def cut(info: dict, start: float, end: float, dest: Path, speed: float) -> None:
    if not 0.25 <= speed <= 4:
        raise RuntimeError("speed must be between 0.25 and 4.")
    if end <= start:
        raise RuntimeError("A segment end must be later than its start.")
    if info["duration"] and start >= info["duration"]:
        raise RuntimeError(f"Segment starts at {start:.3f}s, past the end of the file.")
    if info["duration"]:
        end = min(end, info["duration"])
    fast = max(0.0, start - 5.0)
    local = start - fast
    local_end = local + (end - start)
    span = (end - start) / speed
    video = [f"trim=start={local:.3f}:end={local_end:.3f}", "setpts=PTS-STARTPTS"]
    audio = [f"atrim=start={local:.3f}:end={local_end:.3f}", "asetpts=PTS-STARTPTS"]
    if abs(speed - 1) > 0.001:
        video.append(f"setpts=PTS/{speed:.6f}")
        audio.append(atempo(speed))
    video += ["scale=trunc(iw/2)*2:trunc(ih/2)*2", "format=yuv420p"]
    if info["has_audio"] and span > 0.08:
        audio += [f"afade=t=in:st=0:d=0.010", f"afade=t=out:st={max(0.0, span - 0.01):.3f}:d=0.010"]
    args = ["-v", "error", "-ss", f"{fast:.3f}", "-i", info["path"]]
    if info["has_video"] and info["has_audio"]:
        args += ["-map", "0:v:0", "-map", "0:a:0"]
    elif info["has_video"]:
        args += ["-map", "0:v:0"]
    else:
        args += ["-map", "0:a:0"]
    if info["has_video"]:
        args += ["-vf", ",".join(video), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    else:
        args += ["-vn"]
    if info["has_audio"]:
        args += ["-af", ",".join(audio), "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]
    else:
        args += ["-an"]
    args += ["-movflags", "+faststart", str(dest)]
    run(args)


def concat(parts: list[Path], dest: Path) -> None:
    if dest.exists():
        dest.unlink()
    if len(parts) == 1:
        shutil.move(str(parts[0]), str(dest))
        return
    listing = dest.with_name(dest.stem + "-concat.txt")
    lines = [f"file '{part.resolve().as_posix().replace(chr(39), chr(39) + '\\' + chr(39) + chr(39))}'" for part in parts]
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        try:
            run(["-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(dest)])
        except RuntimeError:
            if dest.exists():
                dest.unlink()
            run(
                [
                    "-v",
                    "error",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(listing),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "20",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "160k",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(dest),
                ]
            )
    finally:
        listing.unlink(missing_ok=True)


def crossfade(parts: list[Path], dest: Path, kind: str, duration: float, has_audio: bool) -> None:
    durations = [probe(part)["duration"] for part in parts]
    if any(item <= duration + 0.05 for item in durations):
        raise RuntimeError("Each kept range must be longer than the transition.")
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


def loudness(source: Path, dest: Path, has_video: bool) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not on PATH.")
    measured_run = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-i",
            str(source),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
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
        raise RuntimeError(text[-1200:] or "loudness measurement failed")
    matches = list(_LOUDNESS.finditer(text))
    if not matches:
        raise RuntimeError("Audio is missing or silent, so loudness cannot be measured.")
    measured = json.loads(matches[-1].group(0))
    if str(measured.get("input_i")) in {"-inf", "inf", "nan", ""}:
        raise RuntimeError("The audio is silent, so there is no loudness to normalize.")
    audio = (
        "loudnorm=I=-16:TP=-1.5:LRA=11:"
        f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true"
    )
    args = ["-v", "error", "-i", str(source), "-af", audio]
    args += ["-c:v", "copy"] if has_video else ["-vn"]
    args += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)]
    run(args)


def main() -> int:
    if len(sys.argv) != 2:
        return fail("Usage: python render_edl.py <edit-plan.json>")
    plan_path = Path(sys.argv[1]).expanduser().resolve()
    if not plan_path.is_file():
        return fail(f"Plan not found: {plan_path}")
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
        source = Path(plan["source"]).expanduser().resolve()
        segments = plan["segments"]
        if not source.is_file():
            raise RuntimeError(f"File not found: {source}")
        if not segments:
            raise RuntimeError("The plan has no segments.")
        info = probe(source)
        output = plan.get("output")
        if output:
            dest = Path(output).expanduser().resolve()
            dest.parent.mkdir(parents=True, exist_ok=True)
        else:
            dest = source.with_name(f"{source.stem}-edit.mp4")
            number = 2
            while dest.exists():
                dest = source.with_name(f"{source.stem}-edit-{number}.mp4")
                number += 1
        if dest.resolve() == source.resolve():
            raise RuntimeError("Refusing to overwrite the source file.")
        transition = str(plan.get("transition") or "none")
        transition_sec = float(plan.get("transition_sec") or 0.5)
        if transition != "none" and transition not in _TRANSITIONS:
            raise RuntimeError(
                "transition must be none, fade, dissolve, fadeblack, fadewhite, wipeleft, wiperight, slideleft, or slideright."
            )
        if transition != "none" and not 0.1 <= transition_sec <= 2:
            raise RuntimeError("transition_sec must be between 0.1 and 2 seconds.")
        with tempfile.TemporaryDirectory(prefix="videoedit-") as temp_name:
            temp = Path(temp_name)
            parts: list[Path] = []
            for index, segment in enumerate(segments):
                start = float(segment["start"])
                end = float(segment["end"])
                speed = float(segment.get("speed", 1))
                part = temp / f"seg-{index:03d}.mp4"
                cut(info, start, end, part, speed)
                parts.append(part)
            joined = temp / "assembled.mp4" if plan.get("normalize_audio") else dest
            if transition != "none" and len(parts) > 1:
                if not info["has_video"]:
                    raise RuntimeError("A picture transition needs video in the source.")
                crossfade(parts, joined, transition, transition_sec, info["has_audio"])
            else:
                concat(parts, joined)
            if plan.get("normalize_audio"):
                if not info["has_audio"]:
                    raise RuntimeError("normalize_audio was set, but the source has no audio stream.")
                loudness(joined, dest, info["has_video"])
        result = probe(dest)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        return fail(str(exc))
    json.dump({"source": str(source), "output": result["path"], "duration_sec": round(result["duration"], 3)}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
