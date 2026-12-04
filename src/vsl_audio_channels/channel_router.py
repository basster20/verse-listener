"""Channel selection and routing engine: the core of this module.

The router receives full multichannel blocks (from the processing worker)
and extracts *exactly one* selected channel, tagging every routed chunk with
a **selection-generation identifier**.

Guarantees
----------
* Only the selected channel's samples ever leave the router; unselected
  channels have no influence on the routed output (proven by tests with
  spectrally distinct synthetic signals).
* ``select()`` is thread-safe: the GUI/operator thread may switch the
  selection at any time; the worker applies it atomically between blocks,
  so samples from different channels are never combined.
* Every routed chunk carries the generation of the selection it belongs to,
  letting the ASR consumer distinguish audio before and after a switch.
* The first chunk after a switch is marked ``discontinuity=True``.
* The resampler is reset on generation change by the pipeline (see
  ``service``), so buffered filter tail from the previous selection cannot
  leak into the new selection's output.

Selection uses zero-based channel indices internally; ``ChannelInfo.number``
(1-based) is for operator-facing display.
"""
from __future__ import annotations

import threading
import time
from typing import Callable, List, Optional

import numpy as np

from .exceptions import InvalidChannelSelectionError
from .models import AudioBlock, RoutedChunk, SelectionEvent

__all__ = ["ChannelRouter"]


class ChannelRouter:
    """Extracts one selected channel from multichannel audio blocks."""

    def __init__(self, channels: int, listeners: Optional[List[Callable]] = None):
        if channels < 1:
            raise ValueError("channels must be >= 1")
        self.channels = int(channels)
        self._lock = threading.RLock()
        self._selected: Optional[int] = None
        self._generation = 0          # 0 = no selection yet
        self._switches = 0
        self._pending_discontinuity = False
        self._listeners: List[Callable] = list(listeners or [])
        self._chunks_routed = 0

    # ------------------------------------------------------------------
    # Selection control (any thread; typically the operator/GUI thread)
    # ------------------------------------------------------------------
    def select(self, channel: Optional[int]) -> SelectionEvent:
        """Select the active listening channel (zero-based index).

        Passing ``None`` disables routing (no audio is delivered).  Raises
        :class:`InvalidChannelSelectionError` for out-of-range indices.
        The selection change takes effect at the next block processed by
        the worker thread.
        """
        with self._lock:
            if channel is not None:
                channel = int(channel)
                if channel < 0 or channel >= self.channels:
                    raise InvalidChannelSelectionError(
                        f"channel index {channel} is out of range for "
                        f"{self.channels} channel(s) (valid: 0..{self.channels - 1}; "
                        f"displayed as Channels 1..{self.channels})",
                        details={
                            "channel": channel,
                            "channel_count": self.channels,
                        },
                    )
            old = self._selected
            if channel == old:
                return SelectionEvent(
                    generation=self._generation,
                    old_channel=old,
                    new_channel=channel,
                    timestamp=time.monotonic(),
                    wall_time=time.time(),
                )
            self._selected = channel
            self._generation += 1
            self._switches += 1
            self._pending_discontinuity = True
            event = SelectionEvent(
                generation=self._generation,
                old_channel=old,
                new_channel=channel,
                timestamp=time.monotonic(),
                wall_time=time.time(),
            )
        self._notify(event)
        return event

    # Alias matching the task vocabulary ---------------------------------
    select_channel = select

    def clear(self) -> SelectionEvent:
        """Disable channel selection (routing stops)."""
        return self.select(None)

    def _notify(self, event: SelectionEvent) -> None:
        for listener in list(self._listeners):
            try:
                listener(event)
            except Exception:
                # listeners must never break routing; failures are their own
                continue

    def add_listener(self, listener: Callable[[SelectionEvent], None]) -> Callable:
        """Subscribe to selection events; returns an unsubscribe callable."""
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------
    @property
    def selected_channel(self) -> Optional[int]:
        with self._lock:
            return self._selected

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    @property
    def is_active(self) -> bool:
        return self.selected_channel is not None

    def validate(self, channel: int) -> None:
        """Raise InvalidChannelSelectionError if the index is invalid."""
        if not isinstance(channel, int) or isinstance(channel, bool):
            raise InvalidChannelSelectionError(
                f"channel index must be an integer, got {channel!r}"
            )
        if channel < 0 or channel >= self.channels:
            raise InvalidChannelSelectionError(
                f"channel index {channel} out of range (0..{self.channels - 1})",
                details={"channel": channel, "channel_count": self.channels},
            )

    # ------------------------------------------------------------------
    # Routing (worker thread only)
    # ------------------------------------------------------------------
    def process_block(self, block: AudioBlock) -> Optional[RoutedChunk]:
        """Extract the selected channel from one captured block.

        Must be called only from the processing-worker thread so chunks are
        strictly ordered.  Returns ``None`` when no channel is selected.
        """
        with self._lock:
            selected = self._selected
            generation = self._generation
            discontinuity = self._pending_discontinuity
            self._pending_discontinuity = False
        if selected is None:
            return None
        if block.channels <= selected:
            # Channel vanished (device changed underneath): route nothing.
            return None
        mono = block.channel(selected)  # private copy, never aliases the block
        self._chunks_routed += 1
        return RoutedChunk(
            channel_index=selected,
            samples=mono,
            sample_rate=block.sample_rate,
            sequence=block.sequence,
            timestamp=block.timestamp,
            wall_time=block.wall_time,
            generation=generation,
            discontinuity=discontinuity,
        )

    # ------------------------------------------------------------------
    def diagnostics(self) -> dict:
        with self._lock:
            return {
                "channels": self.channels,
                "selected_channel": self._selected,
                "generation": self._generation,
                "switches": self._switches,
                "chunks_routed": self._chunks_routed,
            }
