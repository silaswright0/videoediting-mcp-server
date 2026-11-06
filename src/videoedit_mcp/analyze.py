"""File-level analysis. Each detector decodes with FFmpeg and measures with dsp.py."""

from __future__ import annotations

import logging

import numpy as np

from videoedit_mcp.dsp import (
    color_histogram,
    cuts_from_distances,
    detect_onsets_samples,
    detect_silence_samples,
    histogram_distance,
    luminance,
    motion_ranges,
    ranges_from_cuts,
    thumbnail_score,
)
from videoedit_mcp.errors import MediaError
from videoedit_mcp.media import iter_sampled_frames, probe, read_mono_pcm, save_jpg
from videoedit_mcp.paths import allocate_output

log = logging.getLogger("videoedit")

LONG_ANALYSIS_SEC = 20 * 60
PCM_RATE = 16000


def guard_duration(info: dict, max_seconds: float | None) -> None:
    """Stop an accidental full-picture decode of a very long file.

    Audio measurements stay available: a two-hour dialogue track is a small
    PCM buffer, while sampling every frame of the picture is not.
    """

    if not info.get("has_video"):
        return
    duration = info.get("duration_sec") or 0
    if max_seconds is None and duration > LONG_ANALYSIS_SEC:
        raise MediaError(
            "Picture analysis of a file longer than 20 minutes needs a bound. "
            "Pass max_seconds to analyze the opening, or call make_proxy and analyze the proxy. "
            "render_edl and remove_silence can still use the original file."
        )


def clamp_sample_fps(sample_fps: float) -> tuple[float, list[str]]:
    notes: list[str] = []
    if sample_fps < 0.5:
        notes.append("sample_fps was raised to 0.5.")
        return 0.5, notes
    if sample_fps > 12:
        notes.append("sample_fps was capped at 12 so analysis stays on sampled frames.")
        return 12.0, notes
    return sample_fps, notes


def _analyzed_span(info: dict, max_seconds: float | None) -> tuple[float, bool]:
    duration = float(info.get("duration_sec") or 0)
    if max_seconds is None:
        return duration, False
    if max_seconds <= 0:
        raise MediaError("max_seconds must be positive.")
    truncated = bool(duration and max_seconds + 0.01 < duration)
    analyzed = min(duration, max_seconds) if duration else max_seconds
    return analyzed, truncated


def scan_video(path: str, sample_fps: float, max_seconds: float | None) -> dict:
    """One scaled decode that feeds scene, motion, and thumbnail scores."""

    distances: list[tuple[float, float]] = []
    motion: list[tuple[float, float]] = []
    best: dict | None = None
    previous_hist = None
    previous_gray = None
    frames = 0
    last_time = 0.0
    for time_sec, frame in iter_sampled_frames(path, sample_fps=sample_fps, max_seconds=max_seconds):
        frames += 1
        last_time = time_sec
        hist = color_histogram(frame)
        gray = luminance(frame)
        if previous_hist is not None and previous_gray is not None:
            distances.append((time_sec, histogram_distance(previous_hist, hist)))
            motion.append((time_sec, float(np.mean(np.abs(gray - previous_gray)))))
        score, detail, exposure = thumbnail_score(gray)
        if best is None or score > best["score"]:
            best = {
                "time": round(time_sec, 3),
                "score": round(score, 3),
                "sharpness": round(detail, 3),
                "exposure": round(exposure, 3),
            }
        previous_hist = hist
        previous_gray = gray
    return {
        "frames": frames,
        "last_time": last_time,
        "distances": distances,
        "motion": motion,
        "thumbnail": best,
    }


def _scene_payload(scan: dict, duration: float, min_scene_sec: float, sensitivity: float) -> dict:
    cuts = cuts_from_distances(scan["distances"], min_scene_sec=min_scene_sec, sensitivity=sensitivity)
    notes: list[str] = []
    if not cuts:
        notes.append(
            "No hard cut stood out. The clip reads as one shot. "
            "Raise scene_sensitivity (try 2) when a dissolve or a small change should count."
        )
    return {
        "sample_frames": scan["frames"],
        "cuts": cuts,
        "scenes": ranges_from_cuts(cuts, duration),
        "notes": notes,
    }


def _motion_payload(scan: dict, sensitivity: float, sample_fps: float) -> dict:
    measured = motion_ranges(scan["motion"], sensitivity=sensitivity)
    notes: list[str] = []
    hop = 1.0 / sample_fps if sample_fps else 0.25
    ranges = measured["active_ranges"]
    if ranges and all(item["duration"] <= hop * 1.6 for item in ranges):
        notes.append("Active ranges are a single sample wide. That pattern is usually a hard cut, which scene detection describes better.")
    elif not ranges:
        notes.append("Frame-to-frame change stays near the noise floor. The picture is steady.")
    measured["notes"] = notes
    return measured


def detect_silence(
    path: str,
    threshold_db: float = -40.0,
    min_silence_sec: float = 0.45,
    max_seconds: float | None = None,
) -> dict:
    info = probe(path)
    if not info["has_audio"]:
        raise MediaError("This file has no audio stream, so there is no silence to measure.")
    log.info("detect_silence %s", info["path"])
    samples, sample_rate = read_mono_pcm(info["path"], PCM_RATE, max_seconds=max_seconds)
    measured = detect_silence_samples(
        samples,
        sample_rate,
        threshold_db=threshold_db,
        min_silence_sec=min_silence_sec,
    )
    analyzed, truncated = _analyzed_span(info, max_seconds)
    measured["path"] = info["path"]
    measured["source_duration_sec"] = info["duration_sec"]
    measured["analyzed_duration_sec"] = round(analyzed, 3)
    measured["truncated"] = truncated
    return measured


def detect_scenes(
    path: str,
    sample_fps: float = 4.0,
    min_scene_sec: float = 0.6,
    sensitivity: float = 1.0,
    max_seconds: float | None = None,
) -> dict:
    info = probe(path)
    guard_duration(info, max_seconds)
    if not info["has_video"]:
        raise MediaError("This file has no video stream, so there are no shots to detect.")
    sample_fps, notes = clamp_sample_fps(sample_fps)
    log.info("detect_scenes %s", info["path"])
    scan = scan_video(info["path"], sample_fps, max_seconds)
    analyzed, truncated = _analyzed_span(info, max_seconds)
    duration = analyzed or scan["last_time"]
    payload = _scene_payload(scan, duration, min_scene_sec, sensitivity)
    payload["notes"] = notes + payload["notes"]
    payload.update(
        {
            "path": info["path"],
            "sample_fps": sample_fps,
            "source_duration_sec": info["duration_sec"],
            "analyzed_duration_sec": round(duration, 3),
            "truncated": truncated,
        }
    )
    return payload


def analyze_motion(
    path: str,
    sample_fps: float = 4.0,
    sensitivity: float = 1.0,
    max_seconds: float | None = None,
) -> dict:
    info = probe(path)
    guard_duration(info, max_seconds)
    if not info["has_video"]:
        raise MediaError("This file has no video stream, so there is no motion to measure.")
    sample_fps, notes = clamp_sample_fps(sample_fps)
    log.info("analyze_motion %s", info["path"])
    scan = scan_video(info["path"], sample_fps, max_seconds)
    measured = _motion_payload(scan, sensitivity, sample_fps)
    analyzed, truncated = _analyzed_span(info, max_seconds)
    measured["notes"] = notes + measured["notes"]
    measured.update(
        {
            "path": info["path"],
            "sample_fps": sample_fps,
            "source_duration_sec": info["duration_sec"],
            "analyzed_duration_sec": round(analyzed or scan["last_time"], 3),
            "truncated": truncated,
        }
    )
    return measured


def detect_onsets(path: str, sensitivity: float = 1.0, max_seconds: float | None = None) -> dict:
    info = probe(path)
    if not info["has_audio"]:
        raise MediaError("This file has no audio stream, so there are no onsets to detect.")
    log.info("detect_onsets %s", info["path"])
    samples, sample_rate = read_mono_pcm(info["path"], PCM_RATE, max_seconds=max_seconds)
    measured = detect_onsets_samples(samples, sample_rate, sensitivity=sensitivity)
    analyzed, truncated = _analyzed_span(info, max_seconds)
    measured.update(
        {
            "path": info["path"],
            "source_duration_sec": info["duration_sec"],
            "analyzed_duration_sec": round(analyzed, 3),
            "truncated": truncated,
        }
    )
    return measured


def suggest_thumbnail(
    path: str,
    sample_fps: float = 2.0,
    max_seconds: float | None = None,
    output: str | None = None,
) -> dict:
    """Pick a sharp, well-exposed frame and write it as a JPEG."""

    info = probe(path)
    guard_duration(info, max_seconds)
    if not info["has_video"]:
        raise MediaError("This file has no video stream to thumbnail.")
    sample_fps, notes = clamp_sample_fps(sample_fps)
    log.info("suggest_thumbnail %s", info["path"])
    scan = scan_video(info["path"], sample_fps, max_seconds)
    choice = scan["thumbnail"]
    if choice is None:
        raise MediaError("No frames were decoded, so no thumbnail could be chosen.")
    dest = allocate_output(probe_path(info), "thumb", ".jpg", output)
    save_jpg(info["path"], choice["time"], dest)
    return {
        "path": info["path"],
        "time": choice["time"],
        "score": choice["score"],
        "sharpness": choice["sharpness"],
        "exposure": choice["exposure"],
        "output": str(dest),
        "notes": notes
        + [
            "The winner maximizes Laplacian sharpness, with a penalty for frames that are very dark or very bright."
        ],
    }


def probe_path(info: dict):
    from pathlib import Path

    return Path(info["path"])


def analyze_timeline(
    path: str,
    sample_fps: float = 4.0,
    max_seconds: float | None = None,
    silence_threshold_db: float = -40.0,
    min_silence_sec: float = 0.45,
    scene_sensitivity: float = 1.0,
    min_scene_sec: float = 0.6,
    write_thumbnail: bool = True,
) -> dict:
    """Decode audio once and video once, then return the measurements an edit needs."""

    info = probe(path)
    guard_duration(info, max_seconds)
    sample_fps, notes = clamp_sample_fps(sample_fps)
    log.info("analyze_timeline %s", info["path"])
    analyzed, truncated = _analyzed_span(info, max_seconds)
    if truncated:
        notes.append("Analysis covered the opening of the file. Times are on the source timeline.")

    silence = None
    onsets = None
    if info["has_audio"]:
        samples, sample_rate = read_mono_pcm(info["path"], PCM_RATE, max_seconds=max_seconds)
        silence = detect_silence_samples(
            samples,
            sample_rate,
            threshold_db=silence_threshold_db,
            min_silence_sec=min_silence_sec,
        )
        onsets = detect_onsets_samples(samples, sample_rate)
        notes.extend(silence["notes"])
        notes.extend(onsets["notes"])
    else:
        notes.append("No audio stream. Silence and onset measurements were skipped.")

    scenes = None
    motion = None
    thumbnail = None
    if info["has_video"]:
        scan = scan_video(info["path"], sample_fps, max_seconds)
        duration = analyzed or scan["last_time"]
        scenes = _scene_payload(scan, duration, min_scene_sec, scene_sensitivity)
        motion = _motion_payload(scan, sensitivity=1.0, sample_fps=sample_fps)
        notes.extend(scenes["notes"])
        notes.extend(motion["notes"])
        if write_thumbnail and scan["thumbnail"] is not None:
            dest = allocate_output(probe_path(info), "thumb", ".jpg", None)
            save_jpg(info["path"], scan["thumbnail"]["time"], dest)
            thumbnail = {**scan["thumbnail"], "output": str(dest)}
    else:
        notes.append("No video stream. Scene, motion, and thumbnail measurements were skipped.")

    # Preserve order while dropping repeated hints.
    unique_notes: list[str] = []
    for note in notes:
        if note not in unique_notes:
            unique_notes.append(note)

    return {
        "media": info,
        "sample_fps": sample_fps,
        "analyzed_duration_sec": round(analyzed, 3),
        "truncated": truncated,
        "silence": silence,
        "onsets": onsets,
        "scenes": scenes,
        "motion": motion,
        "thumbnail": thumbnail,
        "notes": unique_notes,
    }
