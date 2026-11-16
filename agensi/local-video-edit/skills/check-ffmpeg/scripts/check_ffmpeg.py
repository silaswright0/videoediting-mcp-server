#!/usr/bin/env python3
"""Report whether ffmpeg and ffprobe are on PATH. Stdlib only. No network."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def version_line(binary: str | None) -> str | None:
    if not binary:
        return None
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
    lines = (completed.stdout or completed.stderr or "").splitlines()
    return lines[0] if lines else binary


def main() -> int:
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    payload = {
        "ok": bool(ffmpeg and ffprobe),
        "ffmpeg": version_line(ffmpeg),
        "ffprobe": version_line(ffprobe),
    }
    if not payload["ok"]:
        payload["detail"] = "Install FFmpeg so both ffmpeg and ffprobe are on PATH."
    json.dump(payload, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
