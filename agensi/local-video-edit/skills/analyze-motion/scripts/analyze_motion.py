#!/usr/bin/env python3
"""Mean absolute frame difference on a scaled gray stream. Stdlib only. No network."""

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
    videos = [stream for stream in payload.get("streams") or [] if stream.get("codec_type") == "video"]
    if not videos:
        raise RuntimeError("This file has no video stream.")
    duration = float((payload.get("format") or {}).get("duration") or 0)
    return {"width": int(videos[0]["width"]), "height": int(videos[0]["height"]), "duration": duration}


def main() -> int:
    parser = argparse.ArgumentParser(description="Score motion in a local video.")
    parser.add_argument("path")
    parser.add_argument("--sample-fps", type=float, default=4.0)
    parser.add_argument("--max-seconds", type=float, default=None)
    args = parser.parse_args()
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    if not 0.5 <= args.sample_fps <= 12:
        return fail("sample-fps must be between 0.5 and 12.")
    try:
        info = probe(source)
    except (RuntimeError, json.JSONDecodeError, KeyError, ValueError) as exc:
        return fail(str(exc))
    if args.max_seconds is None and info["duration"] > 20 * 60:
        return fail("This video is longer than 20 minutes. Pass --max-seconds to score the opening.")
    width = 160 if info["width"] > 160 else info["width"]
    if width % 2:
        width -= 1
    height = max(2, int(round(width * info["height"] / info["width"])))
    if height % 2:
        height += 1
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    command = [ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-i", str(source)]
    if args.max_seconds is not None:
        command += ["-t", f"{args.max_seconds:.3f}"]
    command += [
        "-an",
        "-vf",
        f"fps={args.sample_fps},scale={width}:{height}:flags=bilinear",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "gray",
        "pipe:1",
    ]
    completed = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        return fail(completed.stderr.decode("utf-8", errors="replace")[-800:] or "frame sample failed")
    frame_bytes = width * height
    blob = completed.stdout
    count = len(blob) // frame_bytes
    scores: list[tuple[float, float]] = []
    previous = None
    for index in range(count):
        frame = blob[index * frame_bytes : (index + 1) * frame_bytes]
        if previous is not None:
            total = sum(abs(frame[i] - previous[i]) for i in range(frame_bytes))
            scores.append((index / args.sample_fps, total / frame_bytes))
        previous = frame
    if not scores:
        payload = {"path": str(source), "peak": None, "active_ranges": []}
    else:
        values = [score for _, score in scores]
        mean = sum(values) / len(values)
        variance = sum((item - mean) ** 2 for item in values) / len(values)
        threshold = max(4.0, mean + variance**0.5)
        ranges = []
        index = 0
        active = [score >= threshold for _, score in scores]
        while index < len(active):
            if not active[index]:
                index += 1
                continue
            end_index = index
            while end_index + 1 < len(active) and active[end_index + 1]:
                end_index += 1
            start = scores[index][0]
            end = scores[end_index + 1][0] if end_index + 1 < len(scores) else scores[end_index][0] + (1 / args.sample_fps)
            ranges.append({"start": round(start, 3), "end": round(end, 3), "duration": round(end - start, 3)})
            index = end_index + 1
        peak = max(scores, key=lambda item: item[1])
        payload = {
            "path": str(source),
            "threshold": round(threshold, 3),
            "peak": {"time": round(peak[0], 3), "score": round(peak[1], 3)},
            "active_ranges": ranges,
        }
    json.dump(payload, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
