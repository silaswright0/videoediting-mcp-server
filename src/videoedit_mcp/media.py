"""FFmpeg and ffprobe process wrappers. Commands are argument lists, never a shell."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np

from videoedit_mcp.errors import MediaError
from videoedit_mcp.paths import resolve_input

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def require_ffmpeg() -> tuple[str, str]:
    if not FFMPEG or not FFPROBE:
        raise MediaError(
            "ffmpeg and ffprobe must both be on PATH. Install the FFmpeg binaries "
            "and restart the MCP server."
        )
    return FFMPEG, FFPROBE


def version_line(binary: str) -> str:
    completed = subprocess.run(
        [binary, "-version"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
        check=False,
    )
    line = (completed.stdout or completed.stderr or "").splitlines()
    return line[0] if line else binary


def run_ffmpeg(args: list[str], *, quiet: bool = True) -> subprocess.CompletedProcess[bytes]:
    """Run a finished FFmpeg/ffprobe command and raise MediaError on failure."""

    require_ffmpeg()
    completed = subprocess.run(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
        check=False,
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        if quiet:
            detail = detail[-1800:]
        raise MediaError(f"FFmpeg failed ({completed.returncode}): {detail or 'no stderr'}")
    return completed


def _as_float(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return number


def _as_int(value: object) -> int | None:
    number = _as_float(value)
    if number is None:
        return None
    return int(number)


def parse_rate(rate: object) -> float | None:
    if rate is None:
        return None
    text = str(rate)
    if text in {"0/0", "N/A", ""}:
        return None
    if "/" in text:
        numerator, _, denominator = text.partition("/")
        den = _as_float(denominator)
        num = _as_float(numerator)
        if num is None or not den:
            return None
        return num / den
    return _as_float(text)


def _channel_count(stream: dict) -> int | None:
    direct = _as_int(stream.get("channels"))
    if direct:
        return direct
    layout = stream.get("ch_layout")
    if isinstance(layout, dict):
        count = _as_int(layout.get("nb_channels"))
        if count:
            return count
    return None


def probe(path: str | Path) -> dict:
    """Compact container and stream description."""

    _, ffprobe = require_ffmpeg()
    source = resolve_input(path)
    completed = run_ffmpeg(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(source),
        ]
    )
    try:
        payload = json.loads(completed.stdout.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise MediaError(f"ffprobe returned data that is not JSON for {source}") from exc

    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}
    videos = [stream for stream in streams if stream.get("codec_type") == "video"]
    audios = [stream for stream in streams if stream.get("codec_type") == "audio"]
    video = videos[0] if videos else {}
    audio = audios[0] if audios else {}
    duration = _as_float(fmt.get("duration"))
    if duration is None:
        duration = _as_float(video.get("duration")) or _as_float(audio.get("duration"))
    return {
        "path": str(source),
        "format": fmt.get("format_name"),
        "duration_sec": None if duration is None else round(duration, 3),
        "size_bytes": _as_int(fmt.get("size")),
        "bit_rate": _as_int(fmt.get("bit_rate")),
        "has_video": bool(videos),
        "has_audio": bool(audios),
        "width": _as_int(video.get("width")),
        "height": _as_int(video.get("height")),
        "fps": None if not video else _round_optional(parse_rate(video.get("avg_frame_rate") or video.get("r_frame_rate"))),
        "video_codec": video.get("codec_name"),
        "audio_codec": audio.get("codec_name"),
        "sample_rate": _as_int(audio.get("sample_rate")),
        "channels": _channel_count(audio) if audio else None,
        "video_streams": len(videos),
        "audio_streams": len(audios),
    }


def _round_optional(value: float | None) -> float | None:
    if value is None:
        return None
    return round(value, 3)


def read_mono_pcm(
    path: str | Path,
    sample_rate: int = 16000,
    max_seconds: float | None = None,
) -> tuple[np.ndarray, int]:
    """Decode mono PCM into memory. One hour at 16 kHz is about 115 MB."""

    ffmpeg, _ = require_ffmpeg()
    source = resolve_input(path)
    args = [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", str(source)]
    if max_seconds is not None:
        args += ["-t", f"{max_seconds:.3f}"]
    args += ["-vn", "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"]
    completed = run_ffmpeg(args)
    raw = completed.stdout
    if len(raw) < 2:
        raise MediaError(f"No audio samples decoded from {source.name}. It may have no audio stream.")
    if len(raw) % 2:
        raw = raw[:-1]
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return samples, sample_rate


def analysis_size(width: int | None, height: int | None, target_width: int = 320) -> tuple[int, int]:
    if not width or not height:
        return 320, 180
    scaled_width = min(target_width, width)
    if scaled_width % 2:
        scaled_width -= 1
    scaled_width = max(2, scaled_width)
    scaled_height = int(round(scaled_width * height / width))
    if scaled_height % 2:
        scaled_height += 1
    return scaled_width, max(2, scaled_height)


def iter_sampled_frames(
    path: str | Path,
    sample_fps: float = 4.0,
    max_seconds: float | None = None,
    target_width: int = 320,
):
    """Yield ``(time_sec, bgr_frame)`` by asking FFmpeg to drop and scale frames."""

    ffmpeg, _ = require_ffmpeg()
    info = probe(path)
    if not info["has_video"]:
        raise MediaError(f"No video stream in {info['path']}.")
    if sample_fps <= 0:
        raise MediaError("sample_fps must be positive.")
    sample_fps = min(sample_fps, 12.0)
    width, height = analysis_size(info["width"], info["height"], target_width)
    args = [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", info["path"]]
    if max_seconds is not None:
        args += ["-t", f"{max_seconds:.3f}"]
    args += [
        "-an",
        "-vf",
        f"fps={sample_fps},scale={width}:{height}:flags=bilinear",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "pipe:1",
    ]
    process = subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
    )
    assert process.stdout is not None and process.stderr is not None
    errors: list[bytes] = []

    def _drain() -> None:
        errors.append(process.stderr.read())

    drainer = threading.Thread(target=_drain, daemon=True)
    drainer.start()
    frame_bytes = width * height * 3
    index = 0
    try:
        while True:
            blob = process.stdout.read(frame_bytes)
            if len(blob) < frame_bytes:
                break
            frame = np.frombuffer(blob, dtype=np.uint8).reshape((height, width, 3))
            yield index / sample_fps, frame
            index += 1
    except GeneratorExit:
        process.kill()
        raise
    finally:
        if process.stdout and not process.stdout.closed:
            process.stdout.close()
        try:
            process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)
        drainer.join(timeout=5)
    if process.returncode not in (0, None):
        detail = (errors[0] if errors else b"").decode("utf-8", errors="replace")[-1800:]
        raise MediaError(f"Could not sample frames: {detail or 'ffmpeg exited early'}")


def save_jpg(source: str | Path, time_sec: float, dest: Path) -> None:
    ffmpeg, _ = require_ffmpeg()
    source_path = resolve_input(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{max(0.0, time_sec):.3f}",
            "-i",
            str(source_path),
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(dest),
        ]
    )
