"""Render new media files from measurements. The source file is never replaced."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from videoedit_mcp.analyze import detect_silence
from videoedit_mcp.dsp import build_keep_regions
from videoedit_mcp.errors import MediaError
from videoedit_mcp.media import _NO_WINDOW, probe, require_ffmpeg, run_ffmpeg, save_jpg
from videoedit_mcp.models import CaptionCue, EditSegment
from videoedit_mcp.paths import allocate_output, resolve_input

log = logging.getLogger("videoedit")

_LOUDNESS_JSON = re.compile(r"\{\s*\"input_i\"\s*:.*?\}", re.DOTALL)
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


def atempo_chain(speed: float) -> str:
    """Split a speed into FFmpeg ``atempo`` stages, each limited to 0.5x–2x."""

    if speed <= 0:
        raise MediaError("speed must be positive.")
    factors: list[float] = []
    remaining = speed
    while remaining > 2.0 + 1e-6:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5 - 1e-6:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={factor:.6f}" for factor in factors)


def _ffmpeg_prefix() -> list[str]:
    ffmpeg, _ = require_ffmpeg()
    return [ffmpeg, "-hide_banner", "-nostdin", "-y"]


def cut_segment(
    source: str | Path,
    start: float,
    end: float,
    dest: Path,
    speed: float = 1.0,
    fade_sec: float = 0.01,
    info: dict | None = None,
    crf: int = 20,
) -> None:
    """Accurate trim via a short preroll seek plus trim filters, then optional speed change."""

    info = info or probe(source)
    if speed < 0.25 or speed > 4:
        raise MediaError("speed must be between 0.25 and 4.")
    if end <= start:
        raise MediaError("A segment's end must be later than its start.")
    duration = info.get("duration_sec")
    if duration is not None:
        if start >= duration:
            raise MediaError(
                f"Segment starts at {start:.3f}s, past the end of a {duration:.3f}s file."
            )
        end = min(end, float(duration))
    preroll = 5.0
    fast_seek = max(0.0, start - preroll)
    local_start = start - fast_seek
    local_end = local_start + (end - start)
    output_span = (end - start) / speed

    video_filters = [
        f"trim=start={local_start:.3f}:end={local_end:.3f}",
        "setpts=PTS-STARTPTS",
    ]
    if abs(speed - 1.0) > 1e-3:
        video_filters.append(f"setpts=PTS/{speed:.6f}")
    video_filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")
    video_filters.append("format=yuv420p")

    audio_filters = [
        f"atrim=start={local_start:.3f}:end={local_end:.3f}",
        "asetpts=PTS-STARTPTS",
    ]
    if abs(speed - 1.0) > 1e-3:
        audio_filters.append(atempo_chain(speed))
    if info["has_audio"] and fade_sec > 0 and output_span > fade_sec * 4:
        audio_filters.append(f"afade=t=in:st=0:d={fade_sec:.3f}")
        audio_filters.append(f"afade=t=out:st={max(0.0, output_span - fade_sec):.3f}:d={fade_sec:.3f}")

    args = _ffmpeg_prefix() + ["-v", "error", "-ss", f"{fast_seek:.3f}", "-i", info["path"]]
    if info["has_video"] and info["has_audio"]:
        args += ["-map", "0:v:0", "-map", "0:a:0"]
    elif info["has_video"]:
        args += ["-map", "0:v:0"]
    elif info["has_audio"]:
        args += ["-map", "0:a:0"]
    else:
        raise MediaError("The file has neither a video nor an audio stream.")
    if info["has_video"]:
        args += ["-vf", ",".join(video_filters), "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf)]
    else:
        args += ["-vn"]
    if info["has_audio"]:
        args += ["-af", ",".join(audio_filters), "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]
    else:
        args += ["-an"]
    args += ["-movflags", "+faststart", str(dest)]
    dest.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(args)


def concat_parts(parts: list[Path], dest: Path) -> None:
    if not parts:
        raise MediaError("There are no segments to join.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    if len(parts) == 1:
        shutil.move(str(parts[0]), str(dest))
        return
    list_path = dest.with_name(dest.stem + "-concat.txt")
    lines = []
    for part in parts:
        escaped = part.resolve().as_posix().replace("'", r"'\''")
        lines.append(f"file '{escaped}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        try:
            run_ffmpeg(
                _ffmpeg_prefix()
                + ["-v", "error", "-f", "concat", "-safe", "0", "-i", str(list_path), "-c", "copy", str(dest)]
            )
        except MediaError:
            if dest.exists():
                dest.unlink()
            run_ffmpeg(
                _ffmpeg_prefix()
                + [
                    "-v",
                    "error",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(list_path),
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
        list_path.unlink(missing_ok=True)


def crossfade_parts(parts: list[Path], dest: Path, kind: str, duration: float, has_audio: bool) -> None:
    """Blend clips with FFmpeg xfade. Each clip must outlast the blend."""

    if kind not in TRANSITIONS:
        names = ", ".join(sorted(TRANSITIONS))
        raise MediaError(f"transition must be one of: {names}.")
    if not 0.1 <= duration <= 2:
        raise MediaError("transition_sec must be between 0.1 and 2 seconds.")
    if len(parts) < 2:
        concat_parts(parts, dest)
        return
    infos = [probe(part) for part in parts]
    durations = [float(item["duration_sec"] or 0) for item in infos]
    if any(item <= duration + 0.05 for item in durations):
        raise MediaError("Each clip must be longer than the transition.")
    width = int(infos[0]["width"] or 0)
    height = int(infos[0]["height"] or 0)
    if width < 2 or height < 2:
        raise MediaError("A picture transition needs a video frame size.")
    width -= width % 2
    height -= height % 2
    filters: list[str] = []
    for index in range(len(parts)):
        filters.append(
            f"[{index}:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p,setsar=1[v{index}]"
        )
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
    args = _ffmpeg_prefix() + ["-v", "error"]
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
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    run_ffmpeg(args)


def _measure_loudness(path: Path, target_i: float, target_tp: float, target_lra: float) -> dict:
    ffmpeg, _ = require_ffmpeg()
    completed = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-i",
            str(path),
            "-af",
            f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:print_format=json",
            "-f",
            "null",
            "-",
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
        check=False,
    )
    text = completed.stderr.decode("utf-8", errors="replace")
    if completed.returncode != 0:
        raise MediaError(f"Loudness measurement failed: {text[-1800:]}")
    matches = list(_LOUDNESS_JSON.finditer(text))
    if not matches:
        raise MediaError("FFmpeg loudnorm did not report a measurement. The audio may be silent or missing.")
    try:
        return json.loads(matches[-1].group(0))
    except json.JSONDecodeError as exc:
        raise MediaError("FFmpeg loudnorm reported a measurement that could not be read.") from exc


def loudness_normalize(
    source: Path,
    dest: Path,
    has_video: bool,
    target_i: float = -16.0,
    target_tp: float = -1.5,
    target_lra: float = 11.0,
) -> dict:
    """Two-pass EBU R128 loudness normalization. Video is copied when present."""

    measured = _measure_loudness(source, target_i, target_tp, target_lra)
    integrated = str(measured.get("input_i", ""))
    if integrated in {"-inf", "inf", "nan", ""}:
        raise MediaError("The audio is silent, so there is no loudness to normalize.")
    audio_filter = (
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}:"
        f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
        f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
        f"offset={measured['target_offset']}:linear=true"
    )
    args = _ffmpeg_prefix() + ["-v", "error", "-i", str(source), "-af", audio_filter]
    if has_video:
        args += ["-c:v", "copy"]
    else:
        args += ["-vn"]
    args += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(dest)]
    if dest.exists():
        dest.unlink()
    run_ffmpeg(args)
    return {
        "target_lufs": target_i,
        "measured_lufs": integrated,
        "measured_true_peak": measured.get("input_tp"),
    }


def describe_output(path: Path, extra: dict | None = None) -> dict:
    info = probe(path)
    payload = {
        "output": info["path"],
        "duration_sec": info["duration_sec"],
        "size_bytes": info["size_bytes"],
        "has_video": info["has_video"],
        "has_audio": info["has_audio"],
    }
    if extra:
        payload.update(extra)
    return payload


def _render_segments(
    info: dict,
    segments: list[tuple[float, float, float]],
    dest: Path,
    fade_sec: float,
    normalize_audio: bool,
    target_lufs: float,
    transition: str = "none",
    transition_sec: float = 0.5,
) -> None:
    with tempfile.TemporaryDirectory(prefix="videoedit-") as temp_name:
        temp = Path(temp_name)
        parts: list[Path] = []
        for index, (start, end, speed) in enumerate(segments):
            part = temp / f"seg-{index:03d}.mp4"
            cut_segment(info["path"], start, end, part, speed=speed, fade_sec=fade_sec, info=info)
            parts.append(part)
        joined = temp / "assembled.mp4" if normalize_audio else dest
        if transition != "none" and len(parts) > 1:
            if not info["has_video"]:
                raise MediaError("A picture transition needs video in the source.")
            crossfade_parts(parts, joined, transition, transition_sec, info["has_audio"])
        else:
            concat_parts(parts, joined)
        if normalize_audio:
            if not info["has_audio"]:
                raise MediaError("normalize_audio was set, but the source has no audio stream.")
            loudness_normalize(joined, dest, has_video=info["has_video"], target_i=target_lufs)


def render_edl(
    source: str,
    segments: list[EditSegment],
    output: str | None = None,
    fade_sec: float = 0.01,
    normalize_audio: bool = False,
    target_lufs: float = -16.0,
    transition: str = "none",
    transition_sec: float = 0.5,
) -> dict:
    if not segments:
        raise MediaError("The edit decision list has no segments.")
    info = probe(source)
    log.info("render_edl %s segments=%s", info["path"], len(segments))
    resolved: list[tuple[float, float, float]] = []
    echoed = []
    for index, segment in enumerate(segments, start=1):
        if segment.end <= segment.start:
            raise MediaError(f"Segment {index} ends at or before it starts.")
        resolved.append((segment.start, segment.end, segment.speed))
        echoed.append(
            {
                "start": round(segment.start, 3),
                "end": round(segment.end, 3),
                "speed": segment.speed,
                "output_duration": round((segment.end - segment.start) / segment.speed, 3),
            }
        )
    dest = allocate_output(Path(info["path"]), "edl", ".mp4", output)
    _render_segments(
        info,
        resolved,
        dest,
        fade_sec,
        normalize_audio,
        target_lufs,
        transition=transition,
        transition_sec=transition_sec,
    )
    return describe_output(
        dest,
        {
            "source": info["path"],
            "segments": echoed,
            "normalized_audio": normalize_audio,
            "transition": transition,
        },
    )


def remove_silence(
    source: str,
    output: str | None = None,
    threshold_db: float = -40.0,
    min_silence_sec: float = 0.45,
    pad_sec: float = 0.12,
    min_keep_sec: float = 0.2,
    normalize_audio: bool = False,
) -> dict:
    """Drop quiet gaps and join the remaining ranges, with a little pad so words stay intact."""

    info = probe(source)
    if not info["has_audio"]:
        raise MediaError("Silence removal needs an audio stream.")
    log.info("remove_silence %s", info["path"])
    detected = detect_silence(
        info["path"],
        threshold_db=threshold_db,
        min_silence_sec=min_silence_sec,
    )
    duration = float(info["duration_sec"] or detected["duration_sec"])
    speech = [(item["start"], item["end"]) for item in detected["speech_regions"]]
    keep = build_keep_regions(speech, duration, pad_sec, min_keep_sec)
    keep_payload = [{"start": round(a, 3), "end": round(b, 3), "duration": round(b - a, 3)} for a, b in keep]
    if not keep:
        raise MediaError(
            "Nothing is left to keep. The file is below the silence threshold, "
            "or every sounding region is shorter than min_keep_sec."
        )
    covered = sum(end - start for start, end in keep)
    base = {
        "source": info["path"],
        "threshold_db": threshold_db,
        "pad_sec": pad_sec,
        "silences": detected["silences"],
        "keep_regions": keep_payload,
        "notes": detected["notes"],
    }
    if len(keep) == 1 and abs(covered - duration) < 0.08:
        base.update({"changed": False, "output": None, "duration_sec": info["duration_sec"]})
        base["notes"] = base["notes"] + ["No silence long enough to remove, so no file was written."]
        return base
    dest = allocate_output(Path(info["path"]), "tight", ".mp4", output)
    _render_segments(
        info,
        [(start, end, 1.0) for start, end in keep],
        dest,
        fade_sec=0.01,
        normalize_audio=normalize_audio,
        target_lufs=-16.0,
    )
    described = describe_output(dest, base)
    described["changed"] = True
    return described


def trim(source: str, start: float, end: float, output: str | None = None) -> dict:
    info = probe(source)
    log.info("trim %s", info["path"])
    dest = allocate_output(Path(info["path"]), "trim", ".mp4", output)
    _render_segments(info, [(start, end, 1.0)], dest, fade_sec=0.01, normalize_audio=False, target_lufs=-16)
    return describe_output(dest, {"source": info["path"], "start": start, "end": end})


def change_speed(source: str, speed: float, output: str | None = None) -> dict:
    info = probe(source)
    if not info["duration_sec"]:
        raise MediaError("Could not read a duration, so the speed change has no out-point.")
    log.info("change_speed %s x%s", info["path"], speed)
    dest = allocate_output(Path(info["path"]), f"x{speed:g}", ".mp4", output)
    _render_segments(
        info,
        [(0.0, float(info["duration_sec"]), speed)],
        dest,
        fade_sec=0.0,
        normalize_audio=False,
        target_lufs=-16,
    )
    return describe_output(dest, {"source": info["path"], "speed": speed})


def clip_section(
    source: str,
    start: float,
    end: float | None = None,
    duration: float | None = None,
    output: str | None = None,
) -> dict:
    """Copy one short range. Pass end or duration."""

    if (end is None) == (duration is None):
        raise MediaError("Pass end or duration, not both.")
    if duration is not None and duration <= 0:
        raise MediaError("duration must be greater than zero.")
    out_point = end if end is not None else start + float(duration)
    info = probe(source)
    log.info("clip_section %s", info["path"])
    dest = allocate_output(Path(info["path"]), "clip", ".mp4", output)
    _render_segments(info, [(start, out_point, 1.0)], dest, fade_sec=0.0, normalize_audio=False, target_lufs=-16)
    return describe_output(dest, {"source": info["path"], "start": start, "end": round(min(out_point, float(info["duration_sec"] or out_point)), 3)})


def fade_video(
    source: str,
    fade_in: float = 0.0,
    fade_out: float = 0.0,
    color: str = "black",
    output: str | None = None,
) -> dict:
    """Fade one clip in, out, or both. Audio follows the picture."""

    if color not in {"black", "white"}:
        raise MediaError("color must be black or white.")
    if fade_in < 0 or fade_out < 0:
        raise MediaError("Fade times cannot be negative.")
    if fade_in == 0 and fade_out == 0:
        raise MediaError("Pass fade_in, fade_out, or both.")
    info = probe(source)
    if not info["has_video"]:
        raise MediaError("A fade needs a video stream.")
    duration = float(info["duration_sec"] or 0)
    if duration and (fade_in + fade_out) >= duration:
        raise MediaError(f"The fades are longer than the {duration:.3f}s clip.")
    log.info("fade_video %s", info["path"])
    video = "format=yuv420p"
    if fade_in:
        video += f",fade=t=in:st=0:d={fade_in:.3f}:color={color}"
    if fade_out:
        video += f",fade=t=out:st={max(0.0, duration - fade_out):.3f}:d={fade_out:.3f}:color={color}"
    dest = allocate_output(Path(info["path"]), "fade", ".mp4", output)
    args = _ffmpeg_prefix() + ["-v", "error", "-i", info["path"], "-vf", video, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
    if info["has_audio"]:
        audio = "aformat=sample_rates=48000:channel_layouts=stereo"
        if fade_in:
            audio += f",afade=t=in:st=0:d={fade_in:.3f}"
        if fade_out:
            audio += f",afade=t=out:st={max(0.0, duration - fade_out):.3f}:d={fade_out:.3f}"
        args += ["-af", audio, "-c:a", "aac", "-b:a", "160k"]
    else:
        args += ["-an"]
    args += ["-movflags", "+faststart", str(dest)]
    run_ffmpeg(args)
    return describe_output(dest, {"source": info["path"], "fade_in": fade_in, "fade_out": fade_out, "color": color})


def concat_media(
    paths: list[str],
    output: str | None = None,
    transition: str = "none",
    transition_sec: float = 0.5,
) -> dict:
    if len(paths) < 2:
        raise MediaError("concat_media needs at least two files.")
    infos = [probe(path) for path in paths]
    if any(info["has_video"] for info in infos) and not all(info["has_video"] for info in infos):
        raise MediaError("Every file needs video, or every file needs to be audio-only.")
    if any(info["has_audio"] for info in infos) and not all(info["has_audio"] for info in infos):
        raise MediaError(
            "Every file needs audio, or none of them. Add a silent audio track before joining a mute clip to one that has sound."
        )
    for info in infos:
        if not info["duration_sec"]:
            raise MediaError(f"Could not read a duration for {info['path']}.")
    log.info("concat_media %s files", len(infos))
    dest = allocate_output(Path(infos[0]["path"]), "concat", ".mp4", output)
    with tempfile.TemporaryDirectory(prefix="videoedit-") as temp_name:
        temp = Path(temp_name)
        parts: list[Path] = []
        for index, info in enumerate(infos):
            part = temp / f"part-{index:03d}.mp4"
            cut_segment(info["path"], 0.0, float(info["duration_sec"]), part, fade_sec=0.0, info=info)
            parts.append(part)
        if transition != "none":
            if not all(item["has_video"] for item in infos):
                raise MediaError("A picture transition needs video in every file.")
            crossfade_parts(parts, dest, transition, transition_sec, all(item["has_audio"] for item in infos))
        else:
            concat_parts(parts, dest)
    return describe_output(dest, {"sources": [info["path"] for info in infos], "transition": transition})


def extract_audio(source: str, output: str | None = None, wav: bool = False) -> dict:
    info = probe(source)
    if not info["has_audio"]:
        raise MediaError("This file has no audio stream to extract.")
    log.info("extract_audio %s", info["path"])
    ext = ".wav" if wav else ".m4a"
    dest = allocate_output(Path(info["path"]), "audio", ext, output)
    codec = ["-c:a", "pcm_s16le"] if wav else ["-c:a", "aac", "-b:a", "192k"]
    run_ffmpeg(_ffmpeg_prefix() + ["-v", "error", "-i", info["path"], "-vn", *codec, str(dest)])
    return describe_output(dest, {"source": info["path"], "wav": wav})


def extract_frame(source: str, time_sec: float, output: str | None = None) -> dict:
    info = probe(source)
    if not info["has_video"]:
        raise MediaError("This file has no video stream to grab a frame from.")
    if time_sec < 0:
        raise MediaError("time_sec must be zero or positive.")
    if info["duration_sec"] is not None:
        time_sec = min(time_sec, max(0.0, float(info["duration_sec"]) - 0.05))
    dest = allocate_output(Path(info["path"]), "frame", ".jpg", output)
    save_jpg(info["path"], time_sec, dest)
    return {"source": info["path"], "time": round(time_sec, 3), "output": str(dest)}


def make_proxy(source: str, output: str | None = None, width: int = 640) -> dict:
    """A small H.264 proxy for analysis. Keep the original path for the final render."""

    info = probe(source)
    if not info["has_video"]:
        raise MediaError("A proxy is a picture file. This source has no video stream.")
    if width < 160 or width > 1920:
        raise MediaError("Proxy width must be between 160 and 1920.")
    if width % 2:
        width -= 1
    log.info("make_proxy %s", info["path"])
    source_width = info["width"] or width
    target = width if source_width > width else source_width
    dest = allocate_output(Path(info["path"]), "proxy", ".mp4", output)
    args = _ffmpeg_prefix() + [
        "-v",
        "error",
        "-i",
        info["path"],
        "-vf",
        f"scale={target}:-2",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "28",
    ]
    if info["has_audio"]:
        args += ["-c:a", "aac", "-ac", "2", "-ar", "48000", "-b:a", "96k"]
    else:
        args += ["-an"]
    args += ["-movflags", "+faststart", str(dest)]
    run_ffmpeg(args)
    described = describe_output(dest, {"source": info["path"], "proxy_width": target})
    described["notes"] = [
        "Analyze this proxy, then pass the original path to render_edl, remove_silence, or trim. Times match the original."
    ]
    return described


def _default_font() -> Path:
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
    raise MediaError(
        "No sans-serif TTF font was found for burned captions. "
        "On Windows, Arial or Segoe UI is normally in C:\\Windows\\Fonts."
    )


def _escape_filter_path(path: Path) -> str:
    return path.resolve().as_posix().replace("\\", "\\\\").replace(":", "\\:").replace("'", r"\'")


def _escape_drawtext(text: str) -> str:
    collapsed = " ".join(text.replace("\r", " ").splitlines()).strip()
    return (
        collapsed.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", r"\'")
        .replace("%", r"\%")
        .replace(",", r"\,")
    )


def burn_captions(source: str, cues: list[CaptionCue], output: str | None = None) -> dict:
    if not cues:
        raise MediaError("burn_captions needs at least one cue.")
    info = probe(source)
    if not info["has_video"]:
        raise MediaError("Captions need a video stream to draw onto.")
    font = _default_font()
    filters = []
    echoed = []
    for index, cue in enumerate(cues, start=1):
        if cue.end <= cue.start:
            raise MediaError(f"Caption {index} ends at or before it starts.")
        text = _escape_drawtext(cue.text)
        if not text:
            raise MediaError(f"Caption {index} has no visible text.")
        enable = f"between(t\\,{cue.start:.3f}\\,{cue.end:.3f})"
        filters.append(
            "drawtext="
            f"fontfile='{_escape_filter_path(font)}':"
            f"text='{text}':fontsize=28:fontcolor=white:borderw=2:bordercolor=black:"
            f"x=(w-text_w)/2:y=h-th-36:enable='{enable}'"
        )
        echoed.append({"start": cue.start, "end": cue.end, "text": " ".join(cue.text.split())})
    log.info("burn_captions %s cues=%s", info["path"], len(cues))
    dest = allocate_output(Path(info["path"]), "captions", ".mp4", output)
    args = _ffmpeg_prefix() + [
        "-v",
        "error",
        "-i",
        info["path"],
        "-vf",
        ",".join(filters),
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
    ]
    if info["has_audio"]:
        args += ["-c:a", "copy"]
    else:
        args += ["-an"]
    args.append(str(dest))
    run_ffmpeg(args)
    return describe_output(dest, {"source": info["path"], "cues": echoed, "font": str(font)})


def normalize_loudness(source: str, output: str | None = None, target_lufs: float = -16.0) -> dict:
    info = probe(source)
    if not info["has_audio"]:
        raise MediaError("Loudness normalization needs an audio stream.")
    if not -30 <= target_lufs <= -8:
        raise MediaError("target_lufs must be between -30 and -8.")
    log.info("normalize_loudness %s", info["path"])
    source_path = resolve_input(info["path"])
    dest = allocate_output(source_path, "loudnorm", ".mp4", output)
    stats = loudness_normalize(source_path, dest, has_video=info["has_video"], target_i=target_lufs)
    return describe_output(dest, {"source": info["path"], **stats})
