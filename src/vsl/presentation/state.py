"""Shared presentation state and per-output delivery modes.

There is exactly one authoritative copy of the presented verse, and every
output window binds to it. An output window owns only its *delivery mode*:

* ``live``    - draw the shared presentation
* ``black``   - blackout: draw black, keep the presentation reachable
* ``cleared`` - no delivery: draw black and retain the presentation

Because the verse is never copied into the channels, clearing one output cannot
affect another, and a new window opened while a verse is live shows that verse
immediately. Restoring an output returns it to ``live``, which shows the current
presentation without re-rendering or re-selecting the verse.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from .models import EMPTY_VERSE, Verse

MODE_LIVE = "live"
MODE_BLACK = "black"
MODE_CLEARED = "cleared"


def normalize_hex_colour(value: str) -> str | None:
    """Return ``#RRGGBB`` for a valid CSS hex colour, otherwise ``None``.

    The Alerts composer accepts custom colours from the native colour dialog.
    Normalising at this one boundary keeps the persisted value, the QML swatch
    and the renderer on the same representation, and rejects malformed input
    before it can replace a working alert colour.
    """

    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.startswith("#"):
        text = text[1:]
    if len(text) == 3:
        text = "".join(character * 2 for character in text)
    if len(text) != 6:
        return None
    # ``int(..., 16)`` also accepts a sign, which is not a CSS hex colour.
    if any(character not in "0123456789abcdefABCDEF" for character in text):
        return None
    return "#" + text.upper()


class OutputChannel(QObject):
    """Delivery state for one logical output."""

    modeChanged = Signal()

    def __init__(self, channel_id: str, label: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._channel_id = channel_id
        self._label = label
        self._mode = MODE_LIVE

    @Property(str, constant=True)
    def channelId(self) -> str:
        return self._channel_id

    @Property(str, constant=True)
    def label(self) -> str:
        return self._label

    @Property(str, notify=modeChanged)
    def mode(self) -> str:
        return self._mode

    def _set_mode(self, mode: str) -> None:
        if mode != self._mode:
            self._mode = mode
            self.modeChanged.emit()

    @Property(bool, notify=modeChanged)
    def isLive(self) -> bool:
        return self._mode == MODE_LIVE

    @Property(bool, notify=modeChanged)
    def isBlack(self) -> bool:
        return self._mode == MODE_BLACK

    @Property(bool, notify=modeChanged)
    def isCleared(self) -> bool:
        return self._mode == MODE_CLEARED

    @Slot()
    def clear(self) -> None:
        self._set_mode(MODE_CLEARED)

    @Slot()
    def black(self) -> None:
        self._set_mode(MODE_BLACK)

    @Slot()
    def restore(self) -> None:
        self._set_mode(MODE_LIVE)

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if mode in (MODE_LIVE, MODE_BLACK, MODE_CLEARED):
            self._set_mode(mode)


class PresentationService(QObject):
    """The authoritative verse currently being presented."""

    verseChanged = Signal()
    revisionChanged = Signal()
    channelsChanged = Signal()
    statusChanged = Signal()
    alertChanged = Signal()

    def __init__(self, parent: QObject | None = None,
                 preference_path: Path | None = None) -> None:
        super().__init__(parent)
        self._preference_path = Path(preference_path) if preference_path else None
        # A fresh launch presents nothing: no sample passage, no Genesis
        # fallback. The display stays empty until a valid manual, explicit or
        # semantic Scripture result is presented.
        self._verse: Verse = EMPTY_VERSE
        self._revision = 0
        # Scrolling alert: a message composed in the Alerts sheet and
        # drawn by the same broadcast canvas as Scripture. It is deliberately a
        # property of this one presentation service, not a second renderer or
        # independent output state.
        self._alert_text = ""
        self._alert_active = False
        self._alert_paused = False
        self._alert_scroll = True
        self._alert_scroll_count = 2
        self._alert_passes = 0
        self._alert_speed = 80.0
        self._alert_font_size = 40
        self._alert_background = "#E11D2F"
        self._alert_text_color = "#FFFFFF"
        # The on-air alert keeps the configuration it was sent with. The
        # composer fields above are the draft; starting (or restarting) an
        # alert snapshots them, so editing a colour cannot silently change a
        # message that is already on air.
        self._active_alert_text = ""
        self._active_alert_speed = self._alert_speed
        self._active_alert_font_size = self._alert_font_size
        self._active_alert_background = self._alert_background
        self._active_alert_text_color = self._alert_text_color
        self._active_alert_scroll = self._alert_scroll
        self._active_alert_scroll_count = self._alert_scroll_count
        self._load_alert_preferences()
        self._channels: list[OutputChannel] = [
            OutputChannel("presentation", "Presentation", self),
            OutputChannel("hdmi", "HDMI output", self),
        ]
        for channel in self._channels:
            channel.modeChanged.connect(self.statusChanged)

    # ------------------------------------------------------------- properties

    @Property(str, notify=verseChanged)
    def reference(self) -> str:
        return self._verse.reference

    @Property(str, notify=verseChanged)
    def text(self) -> str:
        return self._verse.text

    @Property(str, notify=verseChanged)
    def translation(self) -> str:
        return self._verse.translation

    @Property(str, notify=verseChanged)
    def source(self) -> str:
        """Where the current passage came from (demo, reference, shingle…)."""

        return self._verse.source

    @Property(str, notify=verseChanged)
    def origin(self) -> str:
        """Why it is live: startup, manual or automatic."""

        return self._verse.origin

    @Property(str, notify=verseChanged)
    def sessionId(self) -> str:
        return self._verse.session_id

    @Property(str, notify=verseChanged)
    def utteranceId(self) -> str:
        return self._verse.utterance_id

    @Property(int, notify=verseChanged)
    def requestId(self) -> int:
        return self._verse.request_id

    @Property(str, notify=verseChanged)
    def referenceLabel(self) -> str:
        return self._verse.label

    @property
    def evidence(self) -> dict | None:
        """Retrieval evidence retained with the presented verse, if any."""

        return dict(self._verse.evidence) if self._verse.evidence is not None else None

    def _evidence_value(self, key: str):
        return (self._verse.evidence or {}).get(key)

    @property
    def semanticId(self) -> str | None:
        return self._evidence_value("semanticId")

    @property
    def semanticRow(self) -> int | None:
        return self._evidence_value("semanticRow")

    @property
    def semanticLabel(self) -> str | None:
        return self._evidence_value("semanticLabel")

    @property
    def canonicalBookId(self) -> str | None:
        return self._evidence_value("canonicalBookId")

    @property
    def corpusRow(self) -> int | None:
        return self._evidence_value("corpusRow")

    @property
    def corpusVerseId(self) -> str | None:
        return self._evidence_value("corpusVerseId")

    @property
    def presentationId(self) -> str | None:
        return self._evidence_value("presentationId")

    @property
    def hasEvidence(self) -> bool:
        return bool(self._verse.evidence)

    @Property(int, notify=revisionChanged)
    def revision(self) -> int:
        return self._revision

    @Property(bool, notify=verseChanged)
    def hasContent(self) -> bool:
        return bool(self._verse.text)

    @Property(int, notify=statusChanged)
    def liveCount(self) -> int:
        return sum(1 for channel in self._channels if channel.isLive)

    @Property(int, notify=statusChanged)
    def clearedCount(self) -> int:
        return sum(1 for channel in self._channels if channel.isCleared)

    @Property(int, notify=statusChanged)
    def blackedCount(self) -> int:
        """Channels currently blacked out, used by the BLACK transport state."""
        return sum(1 for channel in self._channels if channel.isBlack)

    @Property(str, notify=statusChanged)
    def statusText(self) -> str:
        if not self.liveCount:
            return "Outputs not live"
        if len(self._channels) == self.liveCount:
            return "Live on both outputs"
        return f"Live on {self.liveCount} of {len(self._channels)}"

    # ------------------------------------------------------------ alert ticker

    @Property(str, notify=alertChanged)
    def alertText(self) -> str:
        return self._alert_text

    @Property(bool, notify=alertChanged)
    def alertActive(self) -> bool:
        return self._alert_active

    @Property(bool, notify=alertChanged)
    def alertPaused(self) -> bool:
        return self._alert_paused

    @Property(bool, notify=alertChanged)
    def alertScroll(self) -> bool:
        return self._alert_scroll

    @Property(int, notify=alertChanged)
    def alertScrollCount(self) -> int:
        return self._alert_scroll_count

    @Property(float, notify=alertChanged)
    def alertSpeed(self) -> float:
        return self._alert_speed

    @Property(int, notify=alertChanged)
    def alertFontSize(self) -> int:
        return self._alert_font_size

    @Property(str, notify=alertChanged)
    def alertBackground(self) -> str:
        return self._alert_background

    @Property(str, notify=alertChanged)
    def alertTextColor(self) -> str:
        return self._alert_text_color

    # ------------------------------------------------ on-air alert snapshot

    @Property(str, notify=alertChanged)
    def activeAlertText(self) -> str:
        return self._active_alert_text

    @Property(float, notify=alertChanged)
    def activeAlertSpeed(self) -> float:
        return self._active_alert_speed

    @Property(int, notify=alertChanged)
    def activeAlertFontSize(self) -> int:
        return self._active_alert_font_size

    @Property(str, notify=alertChanged)
    def activeAlertBackground(self) -> str:
        return self._active_alert_background

    @Property(str, notify=alertChanged)
    def activeAlertTextColor(self) -> str:
        return self._active_alert_text_color

    @Property(bool, notify=alertChanged)
    def activeAlertScroll(self) -> bool:
        return self._active_alert_scroll

    @Property(int, notify=alertChanged)
    def activeAlertScrollCount(self) -> int:
        return self._active_alert_scroll_count

    @Property(int, notify=alertChanged)
    def alertPasses(self) -> int:
        return self._alert_passes

    @Property(bool, notify=alertChanged)
    def alertLiveDiffers(self) -> bool:
        """True when the draft differs from the alert already on air."""

        if not self._alert_active:
            return False
        return (self._active_alert_text != self._alert_text
                or self._active_alert_speed != self._alert_speed
                or self._active_alert_font_size != self._alert_font_size
                or self._active_alert_background != self._alert_background
                or self._active_alert_text_color != self._alert_text_color
                or self._active_alert_scroll != self._alert_scroll
                or self._active_alert_scroll_count != self._alert_scroll_count)

    @Slot(str)
    def setAlertBackground(self, colour: str) -> None:
        """Set the composed alert background; invalid values are ignored."""

        value = normalize_hex_colour(colour)
        if value is None or value == self._alert_background:
            return
        self._alert_background = value
        self._save_alert_preferences()
        self.alertChanged.emit()

    @Slot(str)
    def setAlertTextColor(self, colour: str) -> None:
        """Set the composed alert text colour independently of its background."""

        value = normalize_hex_colour(colour)
        if value is None or value == self._alert_text_color:
            return
        self._alert_text_color = value
        self._save_alert_preferences()
        self.alertChanged.emit()

    @Slot(float)
    def setAlertSpeed(self, speed: float) -> None:
        """Live scroll speed (px/s): the ticker's animation reads this value."""

        try:
            value = max(10.0, min(400.0, float(speed)))
        except (TypeError, ValueError):
            return
        if abs(value - self._alert_speed) < 1e-6:
            return
        self._alert_speed = value
        self._save_alert_preferences()
        self.alertChanged.emit()

    @Slot(int)
    def setAlertScrollCount(self, count: int) -> None:
        """Scroll count: full marquee passes before it stops."""

        try:
            value = max(1, min(50, int(count)))
        except (TypeError, ValueError):
            return
        if value == self._alert_scroll_count:
            return
        self._alert_scroll_count = value
        self._save_alert_preferences()
        self.alertChanged.emit()

    @Slot(int)
    def setAlertFontSize(self, size: int) -> None:
        """Live ticker type size in logical pixels."""

        try:
            value = max(16, min(96, int(size)))
        except (TypeError, ValueError):
            return
        if value == self._alert_font_size:
            return
        self._alert_font_size = value
        self._save_alert_preferences()
        self.alertChanged.emit()

    @Slot(str, float, int, str, str, bool, result=bool)
    def configureAlert(self, text: str, speed: float | None = None, font_size: int | None = None,
                       background: str = "#E11D2F", text_color: str = "#FFFFFF",
                       scroll: bool = True, scroll_count: int | None = None) -> bool:
        """Update the composed message without putting it on air.

        ``speed`` and ``font_size`` are optional: when they are omitted the
        operator's saved values are kept. This service used to default them to
        80 px/s and 40 px here, so every call that only changed the message text
        silently reset a speed and size the operator had chosen.
        """

        message = str(text or "").strip()
        if not message:
            return False
        normalized_background = normalize_hex_colour(background)
        normalized_text = normalize_hex_colour(text_color)
        if normalized_background is None or normalized_text is None:
            # Reject a bad colour as a whole: a partially applied alert
            # configuration would be worse than keeping the working one.
            return False
        self._alert_text = message
        if speed is not None:
            self._alert_speed = max(10.0, min(400.0, float(speed)))
        if font_size is not None:
            self._alert_font_size = max(16, min(96, int(font_size)))
        self._alert_background = normalized_background
        self._alert_text_color = normalized_text
        self._alert_scroll = bool(scroll)
        if scroll_count is not None:
            try:
                self._alert_scroll_count = max(1, min(50, int(scroll_count)))
            except (TypeError, ValueError):
                pass
        self._save_alert_preferences()
        self.alertChanged.emit()
        return True

    def _load_alert_preferences(self) -> None:
        if self._preference_path is None:
            return
        try:
            payload = json.loads(self._preference_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(payload, dict):
            return
        try:
            self._alert_speed = max(10.0, min(400.0, float(payload.get("speed", self._alert_speed))))
            self._alert_font_size = max(16, min(96, int(payload.get("font_size", self._alert_font_size))))
        except (TypeError, ValueError):
            pass
        try:
            self._alert_scroll_count = max(
                1, min(50, int(payload.get("scroll_count", self._alert_scroll_count)))
            )
        except (TypeError, ValueError):
            pass
        background = normalize_hex_colour(payload.get("background") or "")
        text_color = normalize_hex_colour(payload.get("text_color") or "")
        if background:
            self._alert_background = background
        if text_color:
            self._alert_text_color = text_color
        self._alert_scroll = bool(payload.get("scroll", self._alert_scroll))

    def _save_alert_preferences(self) -> None:
        if self._preference_path is None:
            return
        self._preference_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._preference_path.with_suffix(".json.part")
        try:
            temporary.write_text(json.dumps({
                "schema_version": 1,
                "speed": self._alert_speed,
                "scroll_count": self._alert_scroll_count,
                "font_size": self._alert_font_size,
                "background": self._alert_background,
                "text_color": self._alert_text_color,
                "scroll": self._alert_scroll,
            }, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, self._preference_path)
        except OSError:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    @Slot(result=bool)
    def startAlert(self) -> bool:
        if not self._alert_text:
            return False
        # Snapshot the draft exactly as it will appear on the outputs. Sending
        # again while active is the explicit "apply these changes" action.
        self._active_alert_text = self._alert_text
        self._active_alert_speed = self._alert_speed
        self._active_alert_font_size = self._alert_font_size
        self._active_alert_background = self._alert_background
        self._active_alert_text_color = self._alert_text_color
        self._active_alert_scroll = self._alert_scroll
        self._active_alert_scroll_count = self._alert_scroll_count
        self._alert_passes = 0
        self._alert_active = True
        self._alert_paused = False
        self.alertChanged.emit()
        return True

    @Slot()
    def completeAlertPass(self) -> None:
        """Count one on-air marquee pass; stop after the sent Scroll count."""

        if not self._alert_active or not self._active_alert_scroll:
            return
        self._alert_passes += 1
        if self._alert_passes >= self._active_alert_scroll_count:
            self.stopAlert()
        else:
            self.alertChanged.emit()

    @Slot(bool)
    def setAlertScroll(self, scroll: bool) -> None:
        """Scroll alert: marquee when on, centred when off."""

        value = bool(scroll)
        if value == self._alert_scroll:
            return
        self._alert_scroll = value
        self._save_alert_preferences()
        self.alertChanged.emit()

    @Slot()
    def pauseAlert(self) -> None:
        # Pausing a static alert would report PAUSED while nothing moves; the
        # composer disables the control in that state and the service enforces
        # the same rule for every caller.
        if self._alert_active and self._alert_scroll:
            self._alert_paused = not self._alert_paused
            self.alertChanged.emit()

    @Slot()
    def stopAlert(self) -> None:
        if self._alert_active or self._alert_paused:
            self._alert_active = False
            self._alert_paused = False
            self.alertChanged.emit()

    @Slot()
    def clearAlert(self) -> None:
        if self._alert_text or self._alert_active:
            self._alert_text = ""
            self._active_alert_text = ""
            self._alert_active = False
            self._alert_paused = False
            self.alertChanged.emit()

    # ---------------------------------------------------------------- channels

    @Property(list, constant=True)
    def channels(self) -> list[OutputChannel]:
        return self._channels

    @Slot(str, result=QObject)
    def channel(self, channel_id: str) -> OutputChannel | None:
        for channel in self._channels:
            if channel.channelId == channel_id:
                return channel
        return None

    @Property(list, notify=channelsChanged)
    def channelList(self) -> list[OutputChannel]:
        return self._channels

    # -------------------------------------------------------------- presenting

    def snapshot(self) -> Verse:
        """Return the authoritative verse so another surface can restore it."""

        return self._verse

    def present(self, verse: Verse) -> bool:
        self._verse = verse
        self._revision += 1
        self.verseChanged.emit()
        self.revisionChanged.emit()
        return True

    # ----------------------------------------------------------- output modes

    @Slot()
    def clearAll(self) -> None:
        for channel in self._channels:
            channel.clear()

    @Slot()
    def blackAll(self) -> None:
        for channel in self._channels:
            channel.black()

    @Slot()
    def restoreAll(self) -> None:
        for channel in self._channels:
            channel.restore()

    @Slot(str)
    def clearChannel(self, channel_id: str) -> None:
        channel = self.channel(channel_id)
        if channel:
            channel.clear()

    @Slot(str)
    def blackChannel(self, channel_id: str) -> None:
        channel = self.channel(channel_id)
        if channel:
            channel.black()

    @Slot(str)
    def restoreChannel(self, channel_id: str) -> None:
        channel = self.channel(channel_id)
        if channel:
            channel.restore()
