"""Audio format conversion: capture-side float32 -> ASR-side mono PCM16.

The default ASR output contract is 16 kHz, mono, PCM16, streamed.  Hardware
interfaces commonly capture at 44.1 kHz or 48 kHz, so the converter contains
a *stateful streaming resampler* that:

* converts between arbitrary integer sample rates using rational polyphase
  resampling (``scipy.signal.upfirdn`` with the exact kernel design of
  ``scipy.signal.resample_poly``);
* designs the low-pass FIR kernel ONCE at construction (the previous
  implementation re-ran the full filter design on every block, which
  dominated CPU cost for small blocks);
* filters each block incrementally over only the new input samples plus a
  bounded FIR history, instead of re-filtering the whole retained buffer;
* keeps resampler state (input history) between consecutive blocks, so chunk
  boundaries introduce no discontinuities, lost samples or repeated samples;
* only emits output samples whose FIR filter context is fully covered by
  received input (near-edge outputs are deferred until the next block);
* can be reset (used on channel switches so the resampler tail of the
  *previous* selection can never leak into the new selection's output);
* reproduces ``resample_poly`` output sample-for-sample on the emitted
  region (verified bit-exactly in the test suite).

If the capture rate already equals the output rate, samples pass through
without resampling.

PCM16 conversion clips to [-1.0, 1.0] before scaling to [-32767, 32767]
(symmetrical scaling, preventing wrap-around), rounds to nearest, and
preserves sample ordering.
"""
from __future__ import annotations

from math import ceil, gcd
from typing import Any, Dict, Optional

import numpy as np
from scipy.signal import firwin, upfirdn

from .exceptions import ConversionError, UnsupportedResamplingError

__all__ = ["StreamingResampler", "StreamingAudioConverter"]

#: Rational resampling with gcd smaller than this is rejected: the polyphase
#: filter length grows with max(up, down) and pathological rate pairs (e.g.
#: 44101 -> 16000) would require multi-million-tap filters.  All common audio
#: rates (8000/11025/16000/22050/24000/32000/44100/48000/88200/96000) are
#: well below this bound.
_MAX_RATIONAL_FACTOR = 2000

_PCM16_SCALE = 32767.0


def float_to_pcm16(x: np.ndarray) -> np.ndarray:
    """Convert float32 [-1, 1] audio to int16 with clipping prevention."""
    clipped = np.clip(np.asarray(x, dtype=np.float32), -1.0, 1.0)
    scaled = np.rint(clipped * _PCM16_SCALE)
    return scaled.astype(np.int16)


class StreamingResampler:
    """Stateful block-by-block rational polyphase resampler.

    Produces exactly the samples ``scipy.signal.resample_poly`` would produce
    for the concatenated input, but incrementally: the low-pass kernel is
    designed once at construction and each block is filtered with
    ``scipy.signal.upfirdn`` over only the new input plus a bounded history.

    Alignment (replicates ``resample_poly``'s internals on lowest terms):

    * ``h = firwin(2*half_len + 1, 1/max_rate, ('kaiser', 5.0)) * up`` with
      ``half_len = 10 * max(up, down)``;
    * the kernel is zero-padded in front by ``n_pre_pad = down -
      half_len % down`` taps, which makes output sample ``k`` land exactly
      at input time ``k * down / up``:  for the untruncated signal,
      ``y[k] == upfirdn(h_pad, x, up, down)[k + n_pre_remove]`` with
      ``n_pre_remove = (half_len + n_pre_pad) // down``;

    Invariant: the retained input history always starts at a global input
    index that is a multiple of ``down`` (lowest terms), which keeps the
    mapping between buffer-local and global output indices an exact integer
    shift: with ``k_base = buf_start * up // down``, global output ``k`` is
    the buffer-local output ``k + n_pre_remove - k_base``.

    Emitted output sample ``k`` corresponds to input time ``k * down / up``;
    an output is only emitted once its FIR context (about ``half_len / up``
    input samples per side) is fully available.  Input history is bounded by
    ``_hist`` samples, so memory does not grow with stream length.
    """

    def __init__(self, src_rate: int, dst_rate: int):
        if int(src_rate) <= 0 or int(dst_rate) <= 0:
            raise UnsupportedResamplingError(
                "sample rates must be positive",
                details={"src": src_rate, "dst": dst_rate},
            )
        self.src_rate = int(src_rate)
        self.dst_rate = int(dst_rate)
        g = gcd(self.src_rate, self.dst_rate)
        self.up = self.dst_rate // g
        self.down = self.src_rate // g
        self.passthrough = (self.up == 1 and self.down == 1)
        if not self.passthrough and max(self.up, self.down) > _MAX_RATIONAL_FACTOR:
            raise UnsupportedResamplingError(
                f"cannot resample {src_rate} Hz -> {dst_rate} Hz reliably: "
                f"rational factors up={self.up}, down={self.down} would require "
                "an impractically long polyphase filter",
                details={"src": src_rate, "dst": dst_rate},
            )
        if self.passthrough:
            self._half_len = 0
            self._n_pre_pad = 0
            self._n_pre_remove = 0
            self._h_pad = np.zeros(0, dtype=np.float64)
            self._hist = 0
        else:
            # Kernel identical to resample_poly's default design.
            max_rate = max(self.up, self.down)
            self._half_len = 10 * max_rate
            h = firwin(
                2 * self._half_len + 1, 1.0 / max_rate, window=("kaiser", 5.0)
            )
            h = h * self.up                 # compensate zero-stuffing gain
            self._n_pre_pad = self.down - self._half_len % self.down
            self._n_pre_remove = (self._half_len + self._n_pre_pad) // self.down
            self._h_pad = np.concatenate(
                [np.zeros(self._n_pre_pad, dtype=np.float64), h]
            )
            # Input history the FIR of the NEXT unemitted output still needs
            # (both filter edges), plus a safety margin.
            self._hist = (
                int(ceil((2 * self._half_len + self._n_pre_pad) / self.up)) + 2
            )
        self.reset()

    # ------------------------------------------------------------------
    def reset(self) -> None:
        """Clear all state (used on channel selection changes)."""
        self._buffer = np.zeros(0, dtype=np.float64)
        self._buf_start = 0
        self.n_in = 0
        self.n_out = 0

    @property
    def input_frames(self) -> int:
        return self.n_in

    @property
    def output_frames(self) -> int:
        return self.n_out

    # ------------------------------------------------------------------
    def process(self, x: np.ndarray) -> np.ndarray:
        """Resample one chunk of mono float audio; returns float32 output."""
        x = np.asarray(x, dtype=np.float64)
        if self.passthrough:
            self.n_in += len(x)
            self.n_out += len(x)
            return x.astype(np.float32, copy=False)
        if len(x) == 0:
            # No new input: no output can become emittable (n_out only
            # depends on n_in), and the buffer is already trimmed.
            return np.zeros(0, dtype=np.float32)
        if len(self._buffer):
            self._buffer = np.concatenate([self._buffer, x])
        else:
            self._buffer = x.copy()
        self.n_in += len(x)

        # Outputs k whose complete FIR context has arrived:
        # all required inputs n <= floor((k*down + half_len)/up) exist, i.e.
        # k*down + half_len < n_in * up.
        out = np.zeros(0, dtype=np.float64)
        if self.n_in * self.up > self._half_len:
            k_max_excl = (
                (self.n_in * self.up - self._half_len - 1) // self.down + 1
            )
            if k_max_excl > self.n_out:
                k_base = (self._buf_start * self.up) // self.down  # exact (invariant)
                j_start = self.n_out + self._n_pre_remove - k_base
                j_end = k_max_excl + self._n_pre_remove - k_base
                y_local = upfirdn(self._h_pad, self._buffer, self.up, self.down)
                out = y_local[max(j_start, 0) : j_end]
                self.n_out += out.size

        # Keep a bounded history for the next unemitted output, starting at
        # an index that is a multiple of `down` (rounding DOWN keeps more
        # history, never less).
        keep_from = max(0, self.n_in - self._hist)
        new_start = (keep_from // self.down) * self.down
        if new_start > self._buf_start:
            self._buffer = self._buffer[new_start - self._buf_start :]
            self._buf_start = new_start
        return np.asarray(out, dtype=np.float32)

    def flush(self) -> np.ndarray:
        """Emit remaining pending outputs (pads zeros for the filter tail).

        The result has EXACTLY the length ``resample_poly`` would return for
        the whole signal received so far (trailing zeros can otherwise expose
        one or two outputs beyond the natural signal length).  Streaming ASR
        use never needs this; it exists for completeness and for tests that
        compare chunked output with whole-signal resampling.  A resampler
        must be :meth:`reset` before being reused after ``flush``.
        """
        if self.passthrough:
            return np.zeros(0, dtype=np.float32)
        target = (self.n_in * self.up + self.down - 1) // self.down
        if target <= self.n_out:
            return np.zeros(0, dtype=np.float32)
        # Enough trailing zeros to expose every remaining output.
        pad = int(ceil((self._half_len + self.down) / self.up)) + 2
        out = self.process(np.zeros(pad, dtype=np.float64))
        excess = self.n_out - target
        if excess > 0:
            out = out[: out.size - excess]
            self.n_out = target
        return out


class StreamingAudioConverter:
    """Converts mono float32 capture audio into the ASR output format.

    Handles: identity pass-through (no conversion when the capture rate
    already matches the output rate), stateful resampling, PCM16 quantization
    and correct frame accounting.
    """

    def __init__(self, src_rate: int, dst_rate: int = 16000, dtype: str = "int16"):
        if dtype != "int16":
            raise ConversionError(
                f"output dtype {dtype!r} is not supported (only 'int16')"
            )
        self.src_rate = int(src_rate)
        self.dst_rate = int(dst_rate)
        self.resampler = StreamingResampler(self.src_rate, self.dst_rate)
        self.resets = 0
        self.in_frames = 0
        self.out_frames = 0
        self._calls = 0

    # ------------------------------------------------------------------
    def reset(self) -> None:
        """Drop resampler state (channel switch / capture restart).

        The discarded state is the FIR tail of the *previous* selection, so
        resetting it guarantees old-channel audio cannot leak into the new
        selection's output.  The cost is a few milliseconds of output
        deferred at the switch point (counted in diagnostics).
        """
        self.resampler.reset()
        self.resets += 1

    @property
    def resampling(self) -> bool:
        return not self.resampler.passthrough

    # ------------------------------------------------------------------
    def process(self, mono: np.ndarray) -> np.ndarray:
        """Convert one mono float32 block; returns an int16 block.

        The returned array may be empty when the resampler defers near-edge
        outputs.  Output blocks are always contiguous continuation of the
        previous output stream (no gaps, no repeats).
        """
        self._calls += 1
        x = np.asarray(mono, dtype=np.float32)
        if x.ndim != 1:
            raise ConversionError(
                f"converter expects mono 1-D audio, got shape {x.shape}"
            )
        self.in_frames += len(x)
        resampled = self.resampler.process(x)
        self.out_frames += len(resampled)
        return float_to_pcm16(resampled)

    def flush(self) -> np.ndarray:
        out = self.resampler.flush()
        self.out_frames += len(out)
        return float_to_pcm16(out)

    def diagnostics(self) -> Dict[str, Any]:
        return {
            "src_rate": self.src_rate,
            "dst_rate": self.dst_rate,
            "resampling": self.resampling,
            "ratio": f"{self.resampler.up}/{self.resampler.down}",
            "in_frames": self.in_frames,
            "out_frames": self.out_frames,
            "resets": self.resets,
            "calls": self._calls,
        }
