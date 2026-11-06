"""Input checks and output locations. Sources are never overwritten."""

from __future__ import annotations

import itertools
import os
from datetime import datetime
from pathlib import Path

from videoedit_mcp.errors import MediaError

_names = itertools.count(1)


def output_dir() -> Path:
    """Directory for rendered files.

    VIDEOEDIT_OUTPUT_DIR wins. Otherwise files land in ./outputs under the
    process working directory.
    """

    override = os.environ.get("VIDEOEDIT_OUTPUT_DIR")
    path = Path(override).expanduser() if override else Path.cwd() / "outputs"
    path = path.resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_input(path: str | Path) -> Path:
    source = Path(path).expanduser().resolve()
    if not source.exists():
        raise MediaError(f"File not found: {source}")
    if not source.is_file():
        raise MediaError(f"Not a file: {source}")
    return source


def allocate_output(source: Path, suffix: str, ext: str, output: str | None) -> Path:
    """Pick a new destination file and refuse to clobber the source."""

    if output:
        dest = Path(output).expanduser().resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
    else:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = output_dir() / f"{source.stem}-{suffix}-{stamp}-{next(_names):03d}{ext}"
        while dest.exists():
            dest = output_dir() / f"{source.stem}-{suffix}-{stamp}-{next(_names):03d}{ext}"
    if dest.resolve() == source.resolve():
        raise MediaError("Refusing to overwrite the source file. Choose a different output path.")
    return dest
