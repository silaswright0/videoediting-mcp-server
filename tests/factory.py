"""Build a short synthetic clip: red then blue, with a tone, a gap, and a tone."""

from pathlib import Path

from videoedit_mcp.media import require_ffmpeg, run_ffmpeg


def build_sample(path: Path) -> None:
    ffmpeg, _ = require_ffmpeg()
    run_ffmpeg(
        [
            ffmpeg,
            "-hide_banner",
            "-nostdin",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=320x240:d=2:r=15",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:d=2:r=15",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2:sample_rate=48000",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=48000:cl=mono:d=1.2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=660:duration=0.8:sample_rate=48000",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a][3:a][4:a]concat=n=3:v=0:a=1[a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ]
    )
