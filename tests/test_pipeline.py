from pathlib import Path

import pytest

from videoedit_mcp.analyze import analyze_timeline
from videoedit_mcp.edit import (
    burn_captions,
    change_speed,
    clip_section,
    concat_media,
    fade_video,
    normalize_loudness,
    remove_silence,
    render_edl,
    trim,
)
from videoedit_mcp.errors import MediaError
from videoedit_mcp.media import probe
from videoedit_mcp.models import CaptionCue, EditSegment
from videoedit_mcp.paths import allocate_output


@pytest.fixture
def outputs(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("VIDEOEDIT_OUTPUT_DIR", str(tmp_path))
    return tmp_path


def test_generated_names_do_not_collide(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("VIDEOEDIT_OUTPUT_DIR", str(tmp_path))
    source = tmp_path / "source.mp4"
    source.write_bytes(b"x")
    first = allocate_output(source, "trim", ".mp4", None)
    second = allocate_output(source, "trim", ".mp4", None)
    assert first != second


def test_refuses_to_overwrite_the_source(tmp_path: Path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"x")
    with pytest.raises(MediaError, match="overwrite"):
        allocate_output(source.resolve(), "trim", ".mp4", str(source))


def test_long_file_asks_for_a_bound(tmp_path, monkeypatch):
    source = tmp_path / "long.mp4"
    source.write_bytes(b"not-a-video")
    monkeypatch.setattr(
        "videoedit_mcp.analyze.probe",
        lambda path: {
            "path": str(source),
            "duration_sec": 4000.0,
            "has_video": True,
            "has_audio": True,
            "width": 320,
            "height": 240,
            "fps": 30.0,
        },
    )
    with pytest.raises(MediaError, match="20 minutes"):
        analyze_timeline(str(source))


def test_probe_and_timeline(sample_clip: Path, outputs: Path):
    info = probe(sample_clip)
    assert info["has_video"] and info["has_audio"]
    assert info["duration_sec"] == pytest.approx(4.0, abs=0.2)
    timeline = analyze_timeline(str(sample_clip), write_thumbnail=True)
    assert timeline["silence"]["silences"]
    gap = timeline["silence"]["silences"][0]
    assert gap["start"] == pytest.approx(2.0, abs=0.35)
    cuts = timeline["scenes"]["cuts"]
    assert cuts
    assert cuts[0]["time"] == pytest.approx(2.0, abs=0.4)
    assert timeline["thumbnail"]["output"]
    assert Path(timeline["thumbnail"]["output"]).is_file()
    assert timeline["motion"]["peak"]["time"] == pytest.approx(2.0, abs=0.5)


def test_remove_silence_shortens_the_gap(sample_clip: Path, outputs: Path):
    result = remove_silence(str(sample_clip), pad_sec=0.08, min_silence_sec=0.4)
    assert result["changed"] is True
    assert result["duration_sec"] == pytest.approx(2.8, abs=0.6)
    assert result["duration_sec"] < 3.6


def test_render_edl_keeps_two_ranges(sample_clip: Path, outputs: Path):
    result = render_edl(
        str(sample_clip),
        [EditSegment(start=0.0, end=1.5), EditSegment(start=3.3, end=4.0, speed=1)],
    )
    assert result["duration_sec"] == pytest.approx(2.2, abs=0.45)
    assert len(result["segments"]) == 2


def test_speed_change_halves_duration(sample_clip: Path, outputs: Path):
    result = change_speed(str(sample_clip), 2)
    assert result["duration_sec"] == pytest.approx(2.0, abs=0.35)


def test_trim_concat_captions_and_loudness(sample_clip: Path, outputs: Path):
    head = trim(str(sample_clip), 0.0, 1.5)
    tail = trim(str(sample_clip), 3.2, 4.0)
    joined = concat_media([head["output"], tail["output"]])
    assert joined["duration_sec"] == pytest.approx(2.3, abs=0.5)
    captioned = burn_captions(
        head["output"],
        [CaptionCue(start=0.2, end=1.2, text="Hello from the local editor")],
    )
    assert Path(captioned["output"]).stat().st_size > 1000
    normalized = normalize_loudness(str(sample_clip))
    assert normalized["measured_lufs"] not in {None, "-inf"}
    assert Path(normalized["output"]).is_file()


def test_clip_fade_and_crossfade(sample_clip: Path, outputs: Path):
    moment = clip_section(str(sample_clip), 0.2, duration=1.2)
    assert moment["duration_sec"] == pytest.approx(1.2, abs=0.25)
    faded = fade_video(moment["output"], fade_in=0.2, fade_out=0.2)
    assert Path(faded["output"]).stat().st_size > 1000
    head = trim(str(sample_clip), 0.0, 2.0)
    tail = trim(str(sample_clip), 2.0, 4.0)
    blended = concat_media([head["output"], tail["output"]], transition="fade", transition_sec=0.5)
    assert blended["duration_sec"] == pytest.approx(3.5, abs=0.4)
    assert blended["transition"] == "fade"
    planned = render_edl(
        str(sample_clip),
        [EditSegment(start=0.0, end=2.0), EditSegment(start=2.0, end=4.0)],
        transition="dissolve",
        transition_sec=0.4,
    )
    assert planned["duration_sec"] == pytest.approx(3.6, abs=0.45)
