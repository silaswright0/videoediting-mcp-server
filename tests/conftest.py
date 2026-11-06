from pathlib import Path

import pytest

from tests.factory import build_sample


@pytest.fixture(scope="session")
def sample_clip(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("media") / "sample.mp4"
    build_sample(path)
    return path
