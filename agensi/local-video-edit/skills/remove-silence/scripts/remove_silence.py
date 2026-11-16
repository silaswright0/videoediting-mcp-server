#!/usr/bin/env python3
"""Drop quiet gaps and write a new file. Stdlib only. No network."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_START = re.compile(r"silence_start:\s*([0-9.]+)")
_END = re.compile(r"silence_end:\s*([0-9.]+)")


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


def probe_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe is not on PATH.")
    completed = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
        creationflags=_NO_WINDOW,
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.decode("utf-8", errors="replace")[-800:] or "ffprobe failed")
    return float((json.loads(completed.stdout.decode("utf-8")).get("format") or {}).get("duration") or 0)


def merge(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not spans:
        return []
    spans = sorted(spans)
    out = [list(spans[0])]
    for start, end in spans[1:]:
        if start <= out[-1][1] + 0.001:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return [(start, end) for start, end in out]


def main() -> int:
    parser = argparse.ArgumentParser(description="Cut quiet gaps from a local file.")
    parser.add_argument("path")
    parser.add_argument("--threshold-db", type=float, default=-40.0)
    parser.add_argument("--min-silence", type=float, default=0.45)
    parser.add_argument("--pad", type=float, default=0.12)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()
    if not -80 <= args.threshold_db <= -5:
        return fail("threshold-db must be between -80 and -5.")
    source = Path(args.path).expanduser().resolve()
    if not source.is_file():
        return fail(f"File not found: {source}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return fail("ffmpeg is not on PATH. Install FFmpeg and try again.")
    try:
        duration = probe_duration(source)
        detected = subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-nostdin",
                "-i",
                str(source),
                "-af",
                f"silencedetect=noise={args.threshold_db}dB:d={args.min_silence}",
                "-f",
                "null",
                "-",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            creationflags=_NO_WINDOW,
        )
        text = detected.stderr.decode("utf-8", errors="replace")
        if detected.returncode != 0:
            raise RuntimeError(text[-1200:] or "silencedetect failed")
        starts = [float(item) for item in _START.findall(text)]
        ends = [float(item) for item in _END.findall(text)]
        silences = []
        for index, start in enumerate(starts):
            end = ends[index] if index < len(ends) else duration
            if end - start >= args.min_silence:
                silences.append((max(0.0, start), min(duration, end)))
        cursor = 0.0
        speech: list[tuple[float, float]] = []
        for start, end in silences:
            if start > cursor + 0.001:
                speech.append((cursor, start))
            cursor = max(cursor, end)
        if duration > cursor + 0.001:
            speech.append((cursor, duration))
        padded = [(max(0.0, start - args.pad), min(duration, end + args.pad)) for start, end in speech if end - start >= 0.2]
        keep = merge(padded)
        if not keep:
            raise RuntimeError("Nothing is left to keep at this threshold.")
        covered = sum(end - start for start, end in keep)
        rows = [{"start": round(a, 3), "end": round(b, 3)} for a, b in keep]
        if len(keep) == 1 and abs(covered - duration) < 0.08:
            json.dump({"changed": False, "output": None, "keep_regions": rows, "source": str(source)}, sys.stdout, indent=2)
            sys.stdout.write("\n")
            return 0
        if args.output:
            dest = Path(args.output).expanduser().resolve()
            dest.parent.mkdir(parents=True, exist_ok=True)
        else:
            dest = source.with_name(f"{source.stem}-tight.mp4")
            number = 2
            while dest.exists():
                dest = source.with_name(f"{source.stem}-tight-{number}.mp4")
                number += 1
        if dest.resolve() == source.resolve():
            raise RuntimeError("Refusing to overwrite the source file.")
        with tempfile.TemporaryDirectory(prefix="videoedit-") as temp_name:
            temp = Path(temp_name)
            parts = []
            for index, (start, end) in enumerate(keep):
                part = temp / f"seg-{index:03d}.mp4"
                fast = max(0.0, start - 5.0)
                local = start - fast
                local_end = local + (end - start)
                run(
                    [
                        "-ss",
                        f"{fast:.3f}",
                        "-i",
                        str(source),
                        "-vf",
                        f"trim=start={local:.3f}:end={local_end:.3f},setpts=PTS-STARTPTS,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
                        "-af",
                        f"atrim=start={local:.3f}:end={local_end:.3f},asetpts=PTS-STARTPTS",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "veryfast",
                        "-crf",
                        "20",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "160k",
                        str(part),
                    ]
                )
                parts.append(part)
            listing = temp / "concat.txt"
            listing.write_text(
                "".join(f"file '{part.resolve().as_posix()}'\n" for part in parts),
                encoding="utf-8",
            )
            if len(parts) == 1:
                shutil.move(str(parts[0]), str(dest))
            else:
                run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(dest)])
        result_duration = probe_duration(dest)
    except (OSError, json.JSONDecodeError, RuntimeError, ValueError) as exc:
        return fail(str(exc))
    json.dump(
        {
            "changed": True,
            "source": str(source),
            "output": str(dest),
            "duration_sec": round(result_duration, 3),
            "keep_regions": rows,
        },
        sys.stdout,
        indent=2,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
