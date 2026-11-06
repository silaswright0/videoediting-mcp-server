"""Classical signal and image measurements used to plan an edit.

Nothing here calls a model. Silence is an energy threshold, shot changes are
color-histogram distance, motion is frame differencing, and musical onsets are
spectral flux plus an autocorrelation tempo estimate.
"""

from __future__ import annotations

import numpy as np

from videoedit_mcp.errors import MediaError


def r3(value: float) -> float:
    return round(float(value), 3)


def merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[list[float]] = [[ordered[0][0], ordered[0][1]]]
    for start, end in ordered[1:]:
        if start <= merged[-1][1] + 1e-3:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def complement_intervals(intervals: list[tuple[float, float]], duration: float) -> list[tuple[float, float]]:
    """Time that is outside the given intervals, clipped to ``duration``."""

    spans: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in merge_intervals(intervals):
        start = max(0.0, start)
        end = min(duration, end)
        if start > cursor + 1e-3:
            spans.append((cursor, start))
        cursor = max(cursor, end)
    if duration > cursor + 1e-3:
        spans.append((cursor, duration))
    return spans


def build_keep_regions(
    speech: list[tuple[float, float]],
    duration: float,
    pad: float,
    min_keep: float,
) -> list[tuple[float, float]]:
    """Expand speech (or other keep) ranges into the gaps around them, then merge."""

    if pad < 0 or min_keep < 0:
        raise MediaError("pad and min_keep must be zero or positive.")
    trimmed = [(start, end) for start, end in speech if end - start >= min_keep]
    padded = [(max(0.0, start - pad), min(duration, end + pad)) for start, end in trimmed]
    return merge_intervals(padded)


def rms_envelope(
    samples: np.ndarray,
    sample_rate: int,
    window_sec: float = 0.02,
    hop_sec: float = 0.01,
) -> tuple[np.ndarray, np.ndarray]:
    """Windowed RMS level in dB, floored at -80 dB."""

    if sample_rate <= 0:
        raise MediaError("sample_rate must be positive.")
    samples = np.asarray(samples, dtype=np.float32)
    window = max(1, int(window_sec * sample_rate))
    hop = max(1, int(hop_sec * sample_rate))
    if samples.size < window:
        rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
        db = 20.0 * np.log10(max(rms, 1e-4))
        return np.array([0.0]), np.array([db])
    count = 1 + (samples.size - window) // hop
    stride = samples.strides[0]
    frames = np.lib.stride_tricks.as_strided(
        samples,
        shape=(count, window),
        strides=(stride * hop, stride),
        writeable=False,
    )
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = 20.0 * np.log10(np.maximum(rms, 1e-4))
    times = (np.arange(count) * hop + window / 2) / sample_rate
    return times, db


def intervals_from_mask(
    times: np.ndarray,
    mask: np.ndarray,
    window_sec: float,
    duration: float,
) -> list[tuple[float, float]]:
    intervals: list[tuple[float, float]] = []
    half = window_sec / 2
    index = 0
    length = len(mask)
    while index < length:
        if not mask[index]:
            index += 1
            continue
        end_index = index
        while end_index + 1 < length and mask[end_index + 1]:
            end_index += 1
        start = max(0.0, float(times[index] - half))
        end = min(duration, float(times[end_index] + half))
        if end > start:
            intervals.append((start, end))
        index = end_index + 1
    return merge_intervals(intervals)


def detect_silence_samples(
    samples: np.ndarray,
    sample_rate: int,
    threshold_db: float = -40.0,
    min_silence_sec: float = 0.45,
    window_sec: float = 0.02,
    hop_sec: float = 0.01,
) -> dict:
    if not -80 <= threshold_db <= -5:
        raise MediaError("silence threshold must be between -80 and -5 dB.")
    if min_silence_sec <= 0:
        raise MediaError("min_silence_sec must be positive.")
    duration = float(len(samples) / sample_rate) if sample_rate else 0.0
    times, db = rms_envelope(samples, sample_rate, window_sec, hop_sec)
    raw = intervals_from_mask(times, db < threshold_db, window_sec, duration)
    silences = [(start, end) for start, end in raw if end - start >= min_silence_sec]
    speech = complement_intervals(silences, duration)
    silence_sec = float(sum(end - start for start, end in silences))
    ratio = silence_sec / duration if duration else 0.0
    notes: list[str] = []
    if duration and ratio > 0.8:
        notes.append(
            "Most of the timeline is below the threshold. If speech was marked silent, "
            "try a higher threshold such as -30 dB."
        )
    elif duration and ratio < 0.05:
        notes.append(
            "Little of the timeline is below the threshold. A lower threshold such as "
            "-50 dB catches quieter gaps."
        )
    return {
        "duration_sec": r3(duration),
        "threshold_db": threshold_db,
        "min_silence_sec": min_silence_sec,
        "silence_sec": r3(silence_sec),
        "silence_ratio": round(ratio, 3),
        "silences": [{"start": r3(a), "end": r3(b), "duration": r3(b - a)} for a, b in silences],
        "speech_regions": [{"start": r3(a), "end": r3(b), "duration": r3(b - a)} for a, b in speech],
        "envelope": _downsample(times, db, 120, value_key="db"),
        "notes": notes,
    }


def _downsample(times: np.ndarray, values: np.ndarray, max_points: int, value_key: str) -> list[dict]:
    count = len(times)
    if count == 0:
        return []
    if count <= max_points:
        indexes = range(count)
    else:
        indexes = np.linspace(0, count - 1, max_points).astype(int)
    return [{"t": r3(times[i]), value_key: round(float(values[i]), 2)} for i in indexes]


def color_histogram(bgr: np.ndarray) -> np.ndarray:
    """8x8x8 joint histogram over BGR pixels. Comparable across frames of equal size."""

    quantized = np.clip((bgr.reshape(-1, 3).astype(np.int16) * 8) // 256, 0, 7)
    index = quantized[:, 0] * 64 + quantized[:, 1] * 8 + quantized[:, 2]
    hist = np.bincount(index, minlength=512).astype(np.float64)
    total = hist.sum()
    if total:
        hist /= total
    return hist


def histogram_distance(left: np.ndarray, right: np.ndarray) -> float:
    """Bhattacharyya distance. 0 means the same colors, 1 means no shared bins."""

    coefficient = float(np.sum(np.sqrt(left * right)))
    coefficient = min(1.0, max(0.0, coefficient))
    return float(np.sqrt(max(0.0, 1.0 - coefficient)))


def luminance(bgr: np.ndarray) -> np.ndarray:
    frame = bgr.astype(np.float32)
    return 0.114 * frame[:, :, 0] + 0.587 * frame[:, :, 1] + 0.299 * frame[:, :, 2]


def sharpness(gray: np.ndarray) -> float:
    """Variance of a discrete Laplacian. Larger means more high-frequency detail."""

    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    return float(lap.var())


def exposure_factor(gray: np.ndarray) -> float:
    """1 when the frame averages mid-gray, falling toward crushed blacks or whites."""

    mean = float(gray.mean()) if gray.size else 0.0
    return max(0.0, 1.0 - abs(mean - 128.0) / 128.0)


def thumbnail_score(gray: np.ndarray) -> tuple[float, float, float]:
    detail = sharpness(gray)
    exposure = exposure_factor(gray)
    return detail * (0.25 + 0.75 * exposure), detail, exposure


def cuts_from_distances(
    samples: list[tuple[float, float]],
    min_scene_sec: float,
    sensitivity: float,
) -> list[dict]:
    """Pick local maxima of histogram distance that clear an adaptive threshold."""

    if len(samples) < 3:
        return []
    if sensitivity <= 0:
        raise MediaError("scene sensitivity must be positive.")
    times = np.array([t for t, _ in samples], dtype=np.float64)
    values = np.array([score for _, score in samples], dtype=np.float64)
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median))) + 1e-9
    threshold = median + (4.0 / sensitivity) * 1.4826 * mad
    # Hard cuts land well above this floor. Raising sensitivity lowers the floor.
    threshold = max(threshold, 0.28 / max(sensitivity, 0.25))
    cuts: list[dict] = []
    last_time = -1e9
    for index in range(1, len(values) - 1):
        score = float(values[index])
        if score < threshold or score < values[index - 1] or score <= values[index + 1]:
            continue
        moment = float(times[index])
        if moment - last_time < min_scene_sec:
            continue
        cuts.append({"time": r3(moment), "distance": round(score, 3)})
        last_time = moment
    return cuts


def ranges_from_cuts(cuts: list[dict], duration: float) -> list[dict]:
    points = [0.0, *[cut["time"] for cut in cuts], duration]
    ranges = []
    for start, end in zip(points, points[1:]):
        if end - start > 0.01:
            ranges.append({"start": r3(start), "end": r3(end), "duration": r3(end - start)})
    return ranges


def motion_ranges(samples: list[tuple[float, float]], sensitivity: float) -> dict:
    """Group high frame-difference samples into active ranges.

    ``score`` is the mean absolute luminance change on the analysis frame
    (about 0-255). A hard cut spikes for a single sample; camera and subject
    motion stay high across samples.
    """

    if not samples:
        return {"active_ranges": [], "peak": None, "threshold": None, "mean_score": None, "curve": []}
    if sensitivity <= 0:
        raise MediaError("motion sensitivity must be positive.")
    times = np.array([t for t, _ in samples], dtype=np.float64)
    values = np.array([score for _, score in samples], dtype=np.float64)
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median))) + 1e-9
    threshold = max(4.0, median + (3.0 / sensitivity) * 1.4826 * mad)
    hop = float(times[1] - times[0]) if len(times) > 1 else 0.25
    ranges: list[dict] = []
    index = 0
    active = values >= threshold
    while index < len(active):
        if not active[index]:
            index += 1
            continue
        end_index = index
        while end_index + 1 < len(active) and active[end_index + 1]:
            end_index += 1
        start = float(times[index])
        if end_index + 1 < len(times):
            end = float(times[end_index + 1])
        else:
            end = float(times[end_index]) + max(hop, 0.0)
        ranges.append({"start": r3(start), "end": r3(end), "duration": r3(end - start)})
        index = end_index + 1
    peak_index = int(np.argmax(values))
    return {
        "threshold": round(threshold, 3),
        "peak": {"time": r3(float(times[peak_index])), "score": round(float(values[peak_index]), 3)},
        "mean_score": round(float(values.mean()), 3),
        "active_ranges": ranges,
        "curve": _downsample(times, values, 160, value_key="score"),
    }


def detect_onsets_samples(
    samples: np.ndarray,
    sample_rate: int,
    sensitivity: float = 1.0,
) -> dict:
    """Spectral-flux onsets and an autocorrelation tempo estimate.

    Reliable on percussive music. Speech produces onsets and a low tempo
    confidence; treat a null tempo as "no musical pulse".
    """

    if sensitivity <= 0:
        raise MediaError("onset sensitivity must be positive.")
    samples = np.asarray(samples, dtype=np.float32)
    window = 1024
    hop = 512
    if samples.size < window * 2:
        return {"onsets": [], "onset_count": 0, "tempo_bpm": None, "tempo_confidence": 0.0, "notes": ["Audio is too short for onset detection."]}

    hann = np.hanning(window).astype(np.float32)
    flux_values: list[float] = []
    previous = None
    for start in range(0, samples.size - window, hop):
        spectrum = np.abs(np.fft.rfft(samples[start : start + window] * hann))
        if previous is not None:
            flux_values.append(float(np.maximum(0.0, spectrum - previous).sum()))
        previous = spectrum
    flux = np.asarray(flux_values, dtype=np.float64)
    if flux.size < 3 or float(flux.max()) <= 0:
        return {"onsets": [], "onset_count": 0, "tempo_bpm": None, "tempo_confidence": 0.0, "notes": []}

    median = float(np.median(flux))
    mad = float(np.median(np.abs(flux - median))) + 1e-12
    threshold = max(median + (3.0 / sensitivity) * 1.4826 * mad, 0.35 * float(flux.max()) / max(sensitivity, 0.5))
    min_gap = 0.08
    hop_sec = hop / sample_rate
    onsets: list[float] = []
    for index in range(1, len(flux) - 1):
        if flux[index] < threshold or flux[index] < flux[index - 1] or flux[index] <= flux[index + 1]:
            continue
        # The flux sample at ``index`` compares frame index+1 with the one before it.
        moment = (index + 1) * hop_sec
        if onsets and moment - onsets[-1] < min_gap:
            continue
        onsets.append(moment)

    tempo, confidence = _tempo_from_flux(flux, hop_sec)
    if len(onsets) < 4 or confidence < 0.35:
        tempo = None
    notes = []
    if tempo is None:
        notes.append("No stable musical pulse. Use these onsets for hits and transients, and use silence detection for speech.")
    return {
        "onsets": [r3(t) for t in onsets[:400]],
        "onset_count": len(onsets),
        "tempo_bpm": None if tempo is None else round(float(tempo), 1),
        "tempo_confidence": round(float(confidence), 3),
        "notes": notes,
    }


def _tempo_from_flux(flux: np.ndarray, hop_sec: float) -> tuple[float | None, float]:
    """Autocorrelation peak between 60 and 180 BPM."""

    centered = flux - float(flux.mean())
    correlation = np.correlate(centered, centered, mode="full")
    correlation = correlation[len(correlation) // 2 :]
    if correlation[0] <= 0:
        return None, 0.0
    min_lag = max(1, int(round((60.0 / 180.0) / hop_sec)))
    max_lag = min(len(correlation) - 1, int(round((60.0 / 60.0) / hop_sec)))
    if max_lag <= min_lag:
        return None, 0.0
    segment = correlation[min_lag:max_lag]
    lag = min_lag + int(np.argmax(segment))
    confidence = float(correlation[lag] / correlation[0])
    period = lag * hop_sec
    if period <= 0:
        return None, 0.0
    return 60.0 / period, confidence
