"""Focused N-1.15.1 checks for audio, resampling, queues and reference parsing."""

from __future__ import annotations

import asyncio
import math

import numpy as np
import pytest

from vsl.asr import dsp, nemo_asr
from vsl.asr.vad import EnergyVAD, VADConfig
from vsl.retrieval import reference
from vsl.retrieval.semantic import rank_vectors


def _tone(seconds: float, rate: int = 16_000, frequency: float = 440.0,
          amplitude: float = 0.12) -> np.ndarray:
    t = np.arange(int(rate * seconds)) / rate
    return np.rint(amplitude * np.sin(2 * np.pi * frequency * t) * 32767).astype(np.int16)


def _reference_biquad(samples: np.ndarray, rate: int = 16_000) -> np.ndarray:
    """The catalogued difference equation, kept only as a test oracle."""
    w0 = 2.0 * math.pi * 80.0 / float(rate)
    alpha = math.sin(w0) / (2.0 * 0.7071)
    cosine = math.cos(w0)
    a0 = 1.0 + alpha
    b0 = (1.0 + cosine) / 2.0 / a0
    b1 = -(1.0 + cosine) / a0
    b2 = b0
    a1 = -2.0 * cosine / a0
    a2 = (1.0 - alpha) / a0
    x1 = x2 = y1 = y2 = 0.0
    output = np.empty_like(samples)
    for index, value in enumerate(samples.tolist()):
        result = b0 * value + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2
        output[index] = result
        x2, x1 = x1, value
        y2, y1 = y1, result
    return output


def test_biquad_matches_the_difference_equation_across_blocks() -> None:
    rng = np.random.default_rng(11)
    signal = rng.normal(0, 0.02, 400).astype(np.float64)
    expected = _reference_biquad(signal)
    filt = dsp._BiquadHighPass(16_000)
    actual = np.concatenate([filt.process(signal[:137]), filt.process(signal[137:])])
    assert np.allclose(actual, expected, rtol=0.0, atol=1e-12)


def test_noise_suppression_is_exactly_repeatable_with_persistent_filter_state() -> None:
    signal = _tone(2.0)
    blocks = [signal[start:start + 1600] for start in range(0, signal.size, 1600)]

    def run() -> bytes:
        suppressor = dsp.NoiseSuppressor(16_000)
        return b"".join(suppressor.process(block.tobytes()) for block in blocks)

    first, second = run(), run()
    assert first == second
    assert len(first) == signal.size * 2


def test_resampler_is_identical_after_filter_and_grid_caches_are_cleared() -> None:
    source = _tone(0.1, 48_000).tobytes()
    first = dsp.resample_pcm16(source, 48_000)
    dsp._lowpass_kernel.cache_clear()
    dsp._resample_positions.cache_clear()
    dsp._source_index.cache_clear()
    second = dsp.resample_pcm16(source, 48_000)
    assert first == second
    assert len(first) == 1600 * 2


def test_resampler_handles_empty_and_one_sample_blocks_at_the_boundary() -> None:
    assert dsp.resample_pcm16(b"", 48_000) == b""
    single = np.asarray([1234], dtype=np.int16).tobytes()
    assert len(dsp.resample_pcm16(single, 48_000)) == 2


def test_vad_frame_buffer_wraps_across_odd_sized_blocks() -> None:
    rate = 16_000
    vad = EnergyVAD(VADConfig(frame_ms=20))
    pcm = _tone(0.13, rate, amplitude=0.2).tobytes()
    chunk = int(rate * 0.013) * 2
    for start in range(0, len(pcm), chunk):
        vad.process(pcm[start:start + chunk])
    assert vad.frames == 6
    assert vad.frames == (len(pcm) // 2) // 320


def test_reference_parse_cache_is_bounded_and_result_identical() -> None:
    reference._extract_cached.cache_clear()
    first = reference.classify_reference("John 3:16", "kjv", "en")
    second = reference.classify_reference("John 3:16", "kjv", "en")
    info = reference._extract_cached.cache_info()
    assert first == second
    assert info.currsize == 1
    assert info.hits >= 1
    assert info.maxsize == 256
    assert reference._extract("John 3:16", "en") == \
        reference._extract_cached.__wrapped__("John 3:16", "en")


def test_audio_queue_stays_bounded_and_counts_dropped_blocks() -> None:
    listener = nemo_asr.NemotronListener.__new__(nemo_asr.NemotronListener)
    listener._queue = asyncio.Queue(maxsize=nemo_asr.MAX_QUEUED_BLOCKS)
    listener._end_enqueued = False
    listener.max_queued_audio_seconds = 0.1
    listener._queue_bytes = 0
    listener.dropped = 0
    listener.dropped_samples = 0
    listener._first_input_seen = True
    listener.on_input = None
    listener._first_audio_at = 0.0
    listener._last_audio_at = 0.0
    listener._last_voice_at = 0.0
    listener.blocks = 0
    listener.backlog = 0
    listener.backlog_ms = 0.0
    block = _tone(0.1).tobytes()

    for _ in range(8):
        listener._enqueue(block)

    assert listener._queue.qsize() <= 1
    assert listener._queue_bytes <= len(block)
    assert listener.dropped >= 1
    assert listener.dropped_samples % (len(block) // 2) == 0


def test_semantic_rank_scan_is_identical_for_memmap_and_in_memory_matrix(tmp_path) -> None:
    rng = np.random.default_rng(5)
    matrix = rng.normal(size=(256, 32)).astype(np.float32)
    query = rng.normal(size=32).astype(np.float32)
    mapped_path = tmp_path / "matrix.f32"
    matrix.tofile(mapped_path)
    mapped = np.memmap(mapped_path, dtype=np.float32, mode="r", shape=matrix.shape)
    assert rank_vectors(query, matrix, top_k=10) == rank_vectors(query, mapped, top_k=10)
