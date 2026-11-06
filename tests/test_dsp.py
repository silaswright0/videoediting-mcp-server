import numpy as np

from videoedit_mcp.dsp import (
    build_keep_regions,
    color_histogram,
    complement_intervals,
    cuts_from_distances,
    detect_onsets_samples,
    detect_silence_samples,
    histogram_distance,
    motion_ranges,
    sharpness,
    thumbnail_score,
)
from videoedit_mcp.edit import atempo_chain


def test_silence_finds_the_gap_between_two_tones():
    sample_rate = 16000
    tone = 0.2 * np.sin(2 * np.pi * 440 * np.arange(sample_rate * 2) / sample_rate)
    silence = np.zeros(int(sample_rate * 1.5), dtype=np.float32)
    samples = np.concatenate([tone.astype(np.float32), silence, tone.astype(np.float32)])
    measured = detect_silence_samples(samples, sample_rate, threshold_db=-40, min_silence_sec=0.4)
    assert len(measured["silences"]) == 1
    gap = measured["silences"][0]
    assert abs(gap["start"] - 2.0) < 0.2
    assert abs(gap["end"] - 3.5) < 0.2
    assert len(measured["speech_regions"]) == 2


def test_keep_regions_pad_into_the_gap_without_swallowing_it():
    speech = complement_intervals([(2.0, 3.5)], 5.5)
    keep = build_keep_regions(speech, 5.5, pad=0.12, min_keep=0.2)
    assert len(keep) == 2
    assert keep[0][0] == 0
    assert abs(keep[0][1] - 2.12) < 1e-6
    assert abs(keep[1][0] - 3.38) < 1e-6


def test_histogram_distance_separates_solid_colors():
    red = np.zeros((90, 160, 3), dtype=np.uint8)
    red[:, :, 2] = 255
    blue = np.zeros_like(red)
    blue[:, :, 0] = 255
    red_hist = color_histogram(red)
    blue_hist = color_histogram(blue)
    assert histogram_distance(red_hist, red_hist) < 0.02
    assert histogram_distance(red_hist, blue_hist) > 0.9


def test_hard_cut_becomes_one_scene_boundary():
    distances = [(t, 0.01) for t in np.arange(0.25, 2.0, 0.25)]
    distances.append((2.0, 0.98))
    distances.extend((t, 0.01) for t in np.arange(2.25, 4.0, 0.25))
    cuts = cuts_from_distances(distances, min_scene_sec=0.5, sensitivity=1)
    assert len(cuts) == 1
    assert abs(cuts[0]["time"] - 2.0) < 1e-6


def test_motion_spike_is_a_visible_range():
    samples = [(0.0, 0.2), (0.25, 0.2), (0.5, 40.0), (0.75, 0.2), (1.0, 0.2)]
    measured = motion_ranges(samples, sensitivity=1)
    assert measured["peak"]["time"] == 0.5
    assert measured["active_ranges"]
    assert measured["active_ranges"][0]["start"] == 0.5


def test_click_train_estimates_120_bpm():
    sample_rate = 16000
    duration = 8.0
    samples = np.zeros(int(sample_rate * duration), dtype=np.float32)
    for moment in np.arange(0.25, duration, 0.5):
        index = int(moment * sample_rate)
        samples[index : index + 8] = 0.9
    measured = detect_onsets_samples(samples, sample_rate)
    assert measured["onset_count"] >= 8
    assert measured["tempo_bpm"] is not None
    assert abs(measured["tempo_bpm"] - 120) <= 8


def test_sharp_pattern_outranks_a_flat_frame():
    flat = np.full((90, 160), 128, dtype=np.float32)
    grid = (np.indices((90, 160)).sum(axis=0) % 2) * 255
    assert thumbnail_score(grid.astype(np.float32))[0] > thumbnail_score(flat)[0]
    assert sharpness(grid.astype(np.float32)) > sharpness(flat)


def test_atempo_chain_stays_inside_ffmpeg_limits():
    assert atempo_chain(1.0) == "atempo=1.000000"
    assert atempo_chain(4.0) == "atempo=2.000000,atempo=2.000000"
    assert atempo_chain(0.25) == "atempo=0.500000,atempo=0.500000"
    assert atempo_chain(1.5) == "atempo=1.500000"
