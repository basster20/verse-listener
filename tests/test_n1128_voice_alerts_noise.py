"""Focused acceptance coverage for the N-1.12.8 operator requests.

* the Scriptures translation dropdown is a real Select and switches the one corpus;
* the Alerts composer has a working Scroll count and it reaches the ticker;
* voice commands can be disabled, and custom phrases execute existing actions;
* the opt-in suppressor reduces hum and steady noise while leaving speech alone.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest

from PySide6.QtCore import Q_ARG, QMetaObject, QUrl, Qt
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.asr import dsp, voice_commands
from vsl.asr.service import AsrService
from vsl.presentation.state import PresentationService

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "qml"


def controller_for(data_dir: Path) -> AppController:
    return AppController(ROOT, data_dir, open_outputs=False)


def qml_view(controller: AppController) -> QQuickView:
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("App", controller)
    view.rootContext().setContextProperty("Design", controller.design)
    view.setSource(QUrl.fromLocalFile(str(QML / "Main.qml")))
    assert view.status() == QQuickView.Status.Ready, [e.toString() for e in view.errors()]
    view.resize(1440, 900)
    view.show()
    QTest.qWait(300)
    return view


def find(root: QQuickItem, name: str):
    return root.findChild(QQuickItem, name)


def walk_items(item: QQuickItem):
    if item is None:
        return
    yield item
    for child in item.childItems():
        yield from walk_items(child)


def find_item(root: QQuickItem, name: str):
    for item in walk_items(root):
        if item.objectName() == name:
            return item
    return None


def click(view: QQuickView, item: QQuickItem) -> None:
    from PySide6.QtCore import QPoint, QPointF
    scene = item.mapToScene(QPointF(item.width() / 2, item.height() / 2))
    QTest.mouseClick(view, Qt.LeftButton, Qt.NoModifier,
                     QPoint(round(scene.x()), round(scene.y())))
    QTest.qWait(250)


def raw(kind: str, text: str, *, segment: int = 1, sequence: int | None = None) -> dict:
    return {
        "type": kind,
        "text": text,
        "session_id": "session-voice",
        "segment_id": segment,
        "sequence": sequence or segment,
        "language": "en-US",
        "origin": "live",
        "timestamp": time.monotonic(),
    }


# ------------------------------------------------------- translation dropdown


def test_scriptures_toolbar_translation_dropdown_is_live(qapp, data_dir: Path) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller)
    select = find(view.rootObject(), "bookTranslationSelect")
    assert select is not None
    assert select.property("abbreviateValue") is True
    assert select.property("value") == "kjv"

    # The actual click path: open the list, click the visible ASV option, and
    # confirm the one corpus switched. This is the interaction the old painted
    # button did not have at all.
    click(view, select)
    # Popup rows are ListView delegates: they are visual children, not QObject
    # children, so the test walks the item tree rather than calling findChild.
    option = find_item(view.contentItem(), "selectOption:asv")
    assert option is not None and option.isVisible()
    click(view, option)
    assert controller.workspace.bibleTranslation == "ASV"
    assert select.property("value") == "asv"

    click(view, select)
    QTest.qWait(150)
    click(view, find_item(view.contentItem(), "selectOption:kjv"))
    assert controller.workspace.bibleTranslation == "KJV"


# ------------------------------------------------------------ alert scrolling


def test_alert_scroll_count_is_sent_and_stops_the_marquee(qapp, data_dir: Path) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller)
    controller.ui.openOverlay("alerts")
    QTest.qWait(300)

    count = find(view.rootObject(), "alertScrollCount")
    assert count is not None
    assert count.property("value") == 2
    assert count.property("from") == 1
    assert count.property("to") == 50
    QMetaObject.invokeMethod(count, "moved", Qt.DirectConnection,
                             Q_ARG("double", 3.0))
    QTest.qWait(120)
    assert controller.presentation.alertScrollCount == 3

    editor = find(view.rootObject(), "alertEditor")
    editor.setProperty("text", "Service begins in five minutes")
    QTest.qWait(100)
    QMetaObject.invokeMethod(find(view.rootObject(), "alertStart"),
                             "clicked", Qt.DirectConnection)
    QTest.qWait(200)
    assert controller.presentation.alertActive is True
    assert controller.presentation.activeAlertScrollCount == 3
    assert find(view.rootObject(), "alertPreviewTicker").property("repeatCount") == 3

    # Three completed passes stop the on-air alert; two do not.
    controller.presentation.completeAlertPass()
    controller.presentation.completeAlertPass()
    assert controller.presentation.alertActive is True
    controller.presentation.completeAlertPass()
    assert controller.presentation.alertActive is False


def test_scroll_count_persists_without_the_message(data_dir: Path) -> None:
    first = PresentationService(preference_path=data_dir / "alerts.json")
    first.setAlertScrollCount(10)
    second = PresentationService(preference_path=data_dir / "alerts.json")
    assert second.alertScrollCount == 10
    assert second.alertText == ""


# ---------------------------------------------------------- voice commands


def test_phrase_normalization_matches_the_vsl_rules() -> None:
    assert voice_commands.normalize_phrase("  Next   Verse!! ") == "next verse"
    assert voice_commands.normalize_phrase("Give me NIV.") == "give me niv"
    assert voice_commands.normalize_phrase("  ...  ") == ""
    rows = voice_commands.prepare_commands([
        {"phrase": " Next  verse ", "action": "next_verse"},
        {"phrase": "next verse", "action": "next_verse"},
        {"phrase": "give me esv", "action": "switch_translation", "translation": "esv"},
        {"phrase": "give me niv", "action": "switch_translation"},
        {"phrase": "", "action": "next_verse"},
        {"phrase": "bad", "action": "not_an_action"},
    ])
    assert len(rows) == 2
    assert rows[0]["normalized"] == "next verse"
    assert rows[1]["translation"] == "ESV"
    parsed = voice_commands.parse_command("NEXT VERSE!", rows)
    assert parsed["action"] == "next_verse"


class NoiseListener:
    def __init__(self) -> None:
        self.noise_updates: list[bool] = []

    def set_noise_suppression(self, enabled: bool) -> None:
        self.noise_updates.append(bool(enabled))


def test_voice_and_noise_preferences_persist_and_reach_the_listener(
    qapp, data_dir: Path
) -> None:
    path = data_dir / "audio.json"
    service = AsrService(preference_path=path)
    listener = NoiseListener()
    service._listener = listener

    assert service.voiceCommandsEnabled is True
    service.setVoiceCommandsEnabled(False)
    assert service.voiceCommandsEnabled is False

    assert service.noiseSuppressionEnabled is False
    service.setNoiseSuppression(True)
    assert service.noiseSuppressionEnabled is True
    assert listener.noise_updates == [True]

    assert service.addCustomCommand("advance one verse", "next_verse") is True
    assert service.addCustomCommand("advance one verse", "next_verse") is False
    assert service.addCustomCommand("custom edition esv", "switch_translation", "esv") is True
    assert service.addCustomCommand("custom edition esv", "switch_translation") is False
    assert len(service.customCommands) == 2
    assert service.customCommands[1]["actionLabel"] == "Switch translation"

    restored = AsrService(preference_path=path)
    assert restored.voiceCommandsEnabled is False
    assert restored.noiseSuppressionEnabled is True
    assert len(restored.customCommands) == 2


def test_custom_and_builtin_commands_obey_the_voice_switch(qapp, data_dir: Path) -> None:
    controller = controller_for(data_dir)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    controller.asr.addCustomCommand("advance one verse", "next_verse")

    controller.asr.setVoiceCommandsEnabled(False)
    controller.asr._handle_raw(raw("final", "advance one verse", segment=1))
    assert controller.presentation.reference == "John 3:16"

    controller.asr.setVoiceCommandsEnabled(True)
    assert controller.asr.customCommands
    assert controller.asr.voiceCommandsEnabled is True
    controller.asr._handle_raw(raw("final", "advance one verse", segment=2))
    assert controller.presentation.reference == "John 3:17"

    # Built-in grammar is gated by the same switch, not a second setting.
    controller.asr._handle_raw(raw("final", "next verse", segment=3))
    assert controller.presentation.reference == "John 3:18"


def test_custom_translation_command_uses_the_one_corpus_switch(
    qapp, data_dir: Path
) -> None:
    controller = controller_for(data_dir)
    controller.presentManualRow(controller.workspace.bibleRowForReference("John 3:16"))
    assert controller.asr.addCustomCommand(
        "custom yoruba edition", "switch_translation", "yoruba") is True
    controller.asr._handle_raw(raw("final", "Custom Yoruba Edition!", segment=1))
    assert controller.workspace.bibleTranslation == "YORUBA"
    assert controller.presentation.reference == "John 3:16"
    assert controller.presentation.translation == "YORUBA"


def test_custom_next_slide_uses_the_one_deck_presenter(qapp, data_dir: Path) -> None:
    controller = controller_for(data_dir)
    controller.slides.addSlide()
    controller.slides.setSlideTitle("First")
    controller.slides.setSlideBody("First body")
    controller.slides.addSlide()
    controller.slides.setSlideTitle("Second")
    controller.slides.setSlideBody("Second body")
    assert controller.slides.presentSlide(0) is True

    controller.asr.addCustomCommand("go forward", "next_slide")
    controller.asr._handle_raw(raw("final", "go forward", segment=1))
    assert controller.presentation.text == "Second body"


def test_settings_audio_page_exposes_voice_and_custom_controls(qapp, data_dir: Path) -> None:
    controller = controller_for(data_dir)
    view = qml_view(controller)
    controller.ui.openOverlay("settings")
    controller.ui.setSettingsPage(2)
    QTest.qWait(300)

    noise = find(view.rootObject(), "noiseSuppression")
    voice = find(view.rootObject(), "voiceCommandsEnabled")
    phrase = find(view.rootObject(), "customCommandPhrase")
    add = find(view.rootObject(), "customCommandAdd")
    assert all(item is not None for item in (noise, voice, phrase, add))
    assert noise.property("checked") is False
    assert voice.property("checked") is True

    QMetaObject.invokeMethod(noise, "toggled", Qt.DirectConnection,
                             Q_ARG(bool, True))
    QTest.qWait(120)
    assert controller.asr.noiseSuppressionEnabled is True

    phrase.setProperty("text", "advance one verse")
    QTest.qWait(120)
    assert phrase.property("text") == "advance one verse"
    QMetaObject.invokeMethod(add, "clicked", Qt.DirectConnection)
    QTest.qWait(200)
    assert [row["phrase"] for row in controller.asr.customCommands] == ["advance one verse"]

    controller.asr.removeCustomCommand(controller.asr.customCommands[0]["id"])
    phrase.setProperty("text", "go back one")
    QTest.qWait(120)
    QMetaObject.invokeMethod(add, "clicked", Qt.DirectConnection)
    QTest.qWait(200)
    assert [row["phrase"] for row in controller.asr.customCommands] == ["go back one"]


# ----------------------------------------------------------- noise suppressor


def _rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))


def _process(ns: dsp.NoiseSuppressor, signal: np.ndarray) -> np.ndarray:
    blocks = [np.frombuffer(ns.process(signal[i:i + 1600]), dtype=np.int16)
              for i in range(0, signal.size, 1600)]
    return np.concatenate(blocks)


def _tone(rate: int, seconds: float, frequency: float, amplitude: float = 0.2) -> np.ndarray:
    t = np.arange(int(rate * seconds)) / rate
    return (amplitude * np.sin(2 * np.pi * frequency * t) * 32767).astype(np.int16)


def test_suppressor_cuts_hum_and_preserves_speech_band() -> None:
    rate = dsp.TARGET_RATE
    hum = _tone(rate, 2.0, 50.0)
    hum_out = _process(dsp.NoiseSuppressor(rate), hum)
    hum_db = 20 * np.log10(_rms(hum_out[-16000:]) / _rms(hum[-16000:]))
    assert hum_db < -12.0, hum_db

    speech_band = _tone(rate, 2.0, 1000.0)
    speech_out = _process(dsp.NoiseSuppressor(rate), speech_band)
    speech_db = 20 * np.log10(_rms(speech_out[-16000:]) / _rms(speech_band[-16000:]))
    assert speech_db > -1.5, speech_db


def test_suppressor_attenuates_steady_noise_and_bypasses_misread_speech() -> None:
    rate = dsp.TARGET_RATE
    rng = np.random.default_rng(7)
    noise = (rng.normal(0, 0.02, rate) * 32767).astype(np.int16)
    noise_out = _process(dsp.NoiseSuppressor(rate), noise)
    noise_db = 20 * np.log10(_rms(noise_out[-8000:]) / _rms(noise[-8000:]))
    assert noise_db < -10.0, noise_db

    # A sustained harmonic signal that follows a loud noise floor is initially
    # closed; the safety net must latch bypass rather than keep it silent.
    ns = dsp.NoiseSuppressor(rate)
    _process(ns, noise)
    harmonic = (0.03 * (np.sin(2 * np.pi * 180 * np.arange(rate) / rate)
                        + 0.5 * np.sin(2 * np.pi * 360 * np.arange(rate) / rate))
                * 32767).astype(np.int16)
    _process(ns, harmonic)
    assert ns.bypassed is True
