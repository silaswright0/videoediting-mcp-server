"""MCP entrypoint. Tools call local FFmpeg and the measurements in dsp.py."""

from __future__ import annotations

import logging
import platform
import sys
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from videoedit_mcp import __version__
from videoedit_mcp.analyze import (
    analyze_motion,
    analyze_timeline,
    detect_onsets,
    detect_scenes,
    detect_silence,
    suggest_thumbnail,
)
from videoedit_mcp.edit import (
    burn_captions,
    change_speed,
    clip_section,
    concat_media,
    extract_audio,
    extract_frame,
    fade_video,
    make_proxy,
    normalize_loudness,
    remove_silence,
    render_edl,
    trim,
)
from videoedit_mcp.media import FFMPEG, FFPROBE, probe, version_line
from videoedit_mcp.models import CaptionCue, EditSegment
from videoedit_mcp.paths import output_dir

INSTRUCTIONS = """
Local video editing. Decoding, measuring, and rendering stay on this machine.
FFmpeg handles media. Analysis is classical signal processing: RMS energy for
silence, color-histogram distance for hard cuts, frame differencing for motion,
spectral flux plus autocorrelation for musical onsets, and Laplacian sharpness
for thumbnails. There is no cloud model and no API key.

The source file is never overwritten. Renders land in the output directory
reported by health, unless the caller passes an output path.

Workflow:
1. Call health, then probe_media.
2. For picture analysis of a file longer than about 10 minutes, make_proxy
   or pass max_seconds. Run render_edl and remove_silence on the original
   path; proxy times match it.
3. Prefer analyze_timeline once. It decodes audio once and video once.
4. Propose an edit decision list and show the in and out points before rendering.
5. render_edl performs the cut. Pass transition when kept ranges should blend.
   remove_silence is the automatic version that drops quiet gaps and keeps a
   short pad so word edges survive.
6. clip_section copies one moment. concat_media joins finished files, with an
   optional transition. fade_video fades a single clip in or out.
7. Report the output path and duration.

Silence detection is for speech gaps. Onset detection is a beat tracker for
music. A null tempo means the audio has no stable pulse.
""".strip()

mcp = MCPServer(
    "video-edit",
    instructions=INSTRUCTIONS,
    version=__version__,
)


@mcp.tool()
def health() -> dict[str, Any]:
    """Check local FFmpeg and report the directory where new files are written."""

    ready = bool(FFMPEG and FFPROBE)
    payload: dict[str, Any] = {
        "ok": ready,
        "version": __version__,
        "python": platform.python_version(),
        "ffmpeg": version_line(FFMPEG) if FFMPEG else None,
        "ffprobe": version_line(FFPROBE) if FFPROBE else None,
        "output_dir": str(output_dir()),
    }
    if not ready:
        payload["detail"] = "Install FFmpeg so both ffmpeg and ffprobe are on PATH, then restart the server."
    return payload


@mcp.tool()
def probe_media(path: str) -> dict[str, Any]:
    """Read duration, size, codecs, frame rate, and whether the file has picture and sound."""

    return probe(path)


@mcp.tool(name="analyze_timeline")
def analyze_timeline_tool(
    path: str,
    sample_fps: Annotated[float, Field(description="Frames per second to sample for picture measurements.")] = 4,
    max_seconds: Annotated[float | None, Field(description="Measure only the first N seconds.")] = None,
    silence_threshold_db: Annotated[
        float,
        Field(description="RMS level in dB. Quieter audio counts as silence.", ge=-80, le=-5),
    ] = -40,
    min_silence_sec: Annotated[float, Field(description="Ignore quiet gaps shorter than this.", gt=0)] = 0.45,
    scene_sensitivity: Annotated[float, Field(description="Higher values report more shot changes.", gt=0, le=4)] = 1,
    write_thumbnail: Annotated[bool, Field(description="Write a JPEG of the sharpest well-exposed frame.")] = True,
) -> dict[str, Any]:
    """Measure silence, onsets, shots, motion, and a thumbnail candidate in one pass.

    Use this before planning an edit. For a long file, pass max_seconds or analyze a proxy from make_proxy.
    """

    return analyze_timeline(
        path,
        sample_fps=sample_fps,
        max_seconds=max_seconds,
        silence_threshold_db=silence_threshold_db,
        min_silence_sec=min_silence_sec,
        scene_sensitivity=scene_sensitivity,
        write_thumbnail=write_thumbnail,
    )


@mcp.tool(name="detect_silence")
def detect_silence_tool(
    path: str,
    threshold_db: Annotated[float, Field(description="RMS level in dB. Quieter audio counts as silence.", ge=-80, le=-5)] = -40,
    min_silence_sec: Annotated[float, Field(description="Ignore quiet gaps shorter than this.", gt=0)] = 0.45,
    max_seconds: Annotated[float | None, Field(description="Measure only the first N seconds.")] = None,
) -> dict[str, Any]:
    """Find quiet gaps with a short-window RMS energy threshold.

    Returns silence ranges and the complementary speech ranges. Built for dialogue, not a music bed.
    """

    return detect_silence(path, threshold_db=threshold_db, min_silence_sec=min_silence_sec, max_seconds=max_seconds)


@mcp.tool(name="detect_scenes")
def detect_scenes_tool(
    path: str,
    sample_fps: Annotated[float, Field(description="Frames per second to compare.")] = 4,
    min_scene_sec: Annotated[float, Field(description="Minimum time between reported cuts.", gt=0)] = 0.6,
    sensitivity: Annotated[float, Field(description="Higher values report more shot changes.", gt=0, le=4)] = 1,
    max_seconds: Annotated[float | None, Field(description="Measure only the first N seconds.")] = None,
) -> dict[str, Any]:
    """Find hard cuts by color-histogram distance between sampled frames.

    A dissolve or a wipe produces a weaker score than a cut.
    """

    return detect_scenes(
        path,
        sample_fps=sample_fps,
        min_scene_sec=min_scene_sec,
        sensitivity=sensitivity,
        max_seconds=max_seconds,
    )


@mcp.tool(name="analyze_motion")
def analyze_motion_tool(
    path: str,
    sample_fps: Annotated[float, Field(description="Frames per second to compare.")] = 4,
    sensitivity: Annotated[float, Field(description="Higher values mark more of the timeline as moving.", gt=0, le=4)] = 1,
    max_seconds: Annotated[float | None, Field(description="Measure only the first N seconds.")] = None,
) -> dict[str, Any]:
    """Score motion as the mean absolute luminance change between sampled frames.

    A hard cut shows up as a one-sample spike. Camera and subject motion stay high across samples.
    """

    return analyze_motion(path, sample_fps=sample_fps, sensitivity=sensitivity, max_seconds=max_seconds)


@mcp.tool(name="detect_onsets")
def detect_onsets_tool(
    path: str,
    sensitivity: Annotated[float, Field(description="Higher values report more transients.", gt=0, le=4)] = 1,
    max_seconds: Annotated[float | None, Field(description="Measure only the first N seconds.")] = None,
) -> dict[str, Any]:
    """Find percussive onsets and estimate tempo with spectral flux and autocorrelation.

    Use the tempo for music. A null tempo means there is no stable pulse; use silence detection for speech.
    """

    return detect_onsets(path, sensitivity=sensitivity, max_seconds=max_seconds)


@mcp.tool(name="suggest_thumbnail")
def suggest_thumbnail_tool(
    path: str,
    sample_fps: Annotated[float, Field(description="Frames per second to score.")] = 2,
    max_seconds: Annotated[float | None, Field(description="Search only the first N seconds.")] = None,
    output: Annotated[str | None, Field(description="JPEG path to write. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Pick a sharp, mid-exposed frame and save it as a JPEG.

    The score is Laplacian variance, reduced when the frame is very dark or very bright.
    """

    return suggest_thumbnail(path, sample_fps=sample_fps, max_seconds=max_seconds, output=output)


@mcp.tool(name="make_proxy")
def make_proxy_tool(
    path: str,
    width: Annotated[int, Field(description="Proxy picture width. Height follows the aspect ratio.", ge=160, le=1920)] = 640,
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Write a small H.264 proxy so later analysis decodes less data.

    Shot times match the original. Pass the original path to render_edl, trim, and remove_silence.
    """

    return make_proxy(path, output=output, width=width)


@mcp.tool(name="render_edl")
def render_edl_tool(
    path: str,
    segments: list[EditSegment],
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
    fade_sec: Annotated[float, Field(description="Audio fade at each segment edge, in seconds, to avoid clicks.", ge=0, le=0.2)] = 0.01,
    normalize_audio: Annotated[bool, Field(description="Apply two-pass EBU R128 loudness normalization after the cut.")] = False,
    target_lufs: Annotated[float, Field(description="Integrated loudness target when normalize_audio is set.", ge=-30, le=-8)] = -16,
    transition: Annotated[
        str,
        Field(
            description="Blend between ranges: none, fade, dissolve, fadeblack, fadewhite, wipeleft, wiperight, slideleft, or slideright."
        ),
    ] = "none",
    transition_sec: Annotated[float, Field(description="Blend length in seconds. Each range must be longer.", ge=0.1, le=2)] = 0.5,
) -> dict[str, Any]:
    """Render an edit decision list: keep each source range, in order, at its playback speed.

    Pitch is preserved when speed is not 1. transition none keeps hard cuts. The source file is left untouched.
    """

    return render_edl(
        path,
        segments,
        output=output,
        fade_sec=fade_sec,
        normalize_audio=normalize_audio,
        target_lufs=target_lufs,
        transition=transition,
        transition_sec=transition_sec,
    )


@mcp.tool(name="remove_silence")
def remove_silence_tool(
    path: str,
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
    threshold_db: Annotated[float, Field(description="RMS level in dB. Quieter audio is removed.", ge=-80, le=-5)] = -40,
    min_silence_sec: Annotated[float, Field(description="Only gaps at least this long are removed.", gt=0)] = 0.45,
    pad_sec: Annotated[float, Field(description="Seconds of audio kept on each side of a sounding region.", ge=0, le=1)] = 0.12,
    min_keep_sec: Annotated[float, Field(description="Drop sounding blips shorter than this.", ge=0)] = 0.2,
    normalize_audio: Annotated[bool, Field(description="Normalize loudness after the cut.")] = False,
) -> dict[str, Any]:
    """Cut quiet gaps and join what remains, leaving a short pad around each sounding region.

    Writes nothing when the file has no removable silence. Returns changed=false in that case.
    """

    return remove_silence(
        path,
        output=output,
        threshold_db=threshold_db,
        min_silence_sec=min_silence_sec,
        pad_sec=pad_sec,
        min_keep_sec=min_keep_sec,
        normalize_audio=normalize_audio,
    )


@mcp.tool(name="trim")
def trim_tool(
    path: str,
    start: Annotated[float, Field(description="In-point in seconds.", ge=0)],
    end: Annotated[float, Field(description="Out-point in seconds.", gt=0)],
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Write a new file containing one source range."""

    return trim(path, start, end, output=output)


@mcp.tool(name="clip_section")
def clip_section_tool(
    path: str,
    start: Annotated[float, Field(description="In-point in seconds.", ge=0)],
    end: Annotated[float | None, Field(description="Out-point in seconds. Pass this or duration.")] = None,
    duration: Annotated[float | None, Field(description="Length to keep, in seconds. Pass this or end.", gt=0)] = None,
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Copy one short section into its own file. Pass end or duration."""

    return clip_section(path, start, end=end, duration=duration, output=output)


@mcp.tool(name="change_speed")
def change_speed_tool(
    path: str,
    speed: Annotated[float, Field(description="Playback rate from 0.25 to 4. Pitch is preserved.", ge=0.25, le=4)],
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Write a faster or slower copy. Audio pitch stays put."""

    return change_speed(path, speed, output=output)


@mcp.tool(name="concat_media")
def concat_media_tool(
    paths: Annotated[list[str], Field(description="Files to join, in order. At least two.")],
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
    transition: Annotated[
        str,
        Field(
            description="Blend between files: none, fade, dissolve, fadeblack, fadewhite, wipeleft, wiperight, slideleft, or slideright."
        ),
    ] = "none",
    transition_sec: Annotated[float, Field(description="Blend length in seconds. Each file must be longer.", ge=0.1, le=2)] = 0.5,
) -> dict[str, Any]:
    """Join files in order into one new file.

    Every input needs video, or every input needs to be audio-only. Audio must be present on all of them or on none.
    transition none is a hard cut. Other values blend the picture and the audio.
    """

    return concat_media(paths, output=output, transition=transition, transition_sec=transition_sec)


@mcp.tool(name="fade_video")
def fade_video_tool(
    path: str,
    fade_in: Annotated[float, Field(description="Fade-in length in seconds.", ge=0)] = 0,
    fade_out: Annotated[float, Field(description="Fade-out length in seconds.", ge=0)] = 0,
    color: Annotated[str, Field(description="black or white.")] = "black",
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Fade one clip in, out, or both. Audio fades with the picture."""

    return fade_video(path, fade_in=fade_in, fade_out=fade_out, color=color, output=output)


@mcp.tool(name="extract_audio")
def extract_audio_tool(
    path: str,
    wav: Annotated[bool, Field(description="Write PCM WAV. Otherwise write AAC in an m4a.")] = False,
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Copy the audio track out of a media file."""

    return extract_audio(path, output=output, wav=wav)


@mcp.tool(name="extract_frame")
def extract_frame_tool(
    path: str,
    time_sec: Annotated[float, Field(description="Timestamp to grab, in seconds.", ge=0)],
    output: Annotated[str | None, Field(description="JPEG path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Save one video frame as a JPEG."""

    return extract_frame(path, time_sec, output=output)


@mcp.tool(name="normalize_loudness")
def normalize_loudness_tool(
    path: str,
    target_lufs: Annotated[float, Field(description="Integrated loudness target. -16 is a common web level.", ge=-30, le=-8)] = -16,
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Two-pass EBU R128 loudness normalization. Picture is copied when the source has video."""

    return normalize_loudness(path, output=output, target_lufs=target_lufs)


@mcp.tool(name="burn_captions")
def burn_captions_tool(
    path: str,
    cues: list[CaptionCue],
    output: Annotated[str | None, Field(description="Output path. A new file is chosen when omitted.")] = None,
) -> dict[str, Any]:
    """Burn short captions onto the picture. Each cue is one line with a start and end."""

    return burn_captions(path, cues, output=output)


@mcp.prompt()
def rough_cut(source: str, goal: str = "tight talking-head rough cut") -> str:
    """Plan a rough cut with the local video-edit tools."""

    return f"""Source: {source}
Goal: {goal}

Use only the video-edit tools. Processing stays on this machine.

1. health, then probe_media on the source.
2. If the file is longer than about 10 minutes, make_proxy and analyze the proxy. Keep the original path for the render.
3. analyze_timeline. Read silence, speech_regions, scene cuts, motion, and onsets.
4. Build an edit decision list. Keep ranges that contain speech or intentional sound. Split on hard cuts when the picture changes. Place music cuts near onsets. Leave about 0.1 seconds of pad around speech.
5. Show the list as start, end, speed, and why.
6. After the list is accepted, render_edl on the ORIGINAL source. Use remove_silence when the request is an automatic tight cut of quiet gaps.
7. Report the output path, duration, and what was dropped.
"""


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(name)s %(levelname)s %(message)s",
    )
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
