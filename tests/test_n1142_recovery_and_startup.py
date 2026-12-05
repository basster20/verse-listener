"""N-1.14.2: recovered corpora, importer safety and genuine startup readiness.

The corpora are the real recovered files in ``assets/bible``.  The importer tests
drive the same functions the GUI slot uses, and the startup tests drive
``AsrStartup`` with the Nemotron calls replaced so the state machine is observed
without spawning a model server.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtTest import QTest

from vsl.application.app import AppController
from vsl.asr import nemo_asr
from vsl.asr.startup import AsrStartup
from vsl.retrieval import translations
from vsl.retrieval.corpus import available_translations, corpus

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets" / "bible"

RECOVERED = {
    "esv": 31_086,
    "nasb": 31_090,
    "niv": 31_087,
    "nkjv": 31_102,
    "nlt": 31_064,
}


def _payload(key: str) -> dict:
    return json.loads((ASSETS / f"{key}.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------- recovered corpora


def test_every_recovered_translation_is_discovered() -> None:
    installed = set(available_translations())
    assert set(RECOVERED) <= installed
    assert {"kjv", "asv", "yoruba", "igbo", "hausa"} <= installed


@pytest.mark.parametrize("key,verses", sorted(RECOVERED.items()))
def test_recovered_corpus_matches_the_canonical_identity(key: str, verses: int) -> None:
    payload = _payload(key)
    kjv = _payload("kjv")
    assert payload["books"] == kjv["books"]
    assert payload["language"] == "English"
    assert payload["licence"]
    assert payload["source"]
    report = translations.validate_payload(payload)
    assert report["ok"], report.get("error")
    assert report["report"]["books"] == 66
    assert report["report"]["chapters"] == 1189
    assert report["report"]["verses"] == verses
    assert report["report"]["missing_verses"] < verses * 0.05

    store = corpus(key)
    assert len(store.books) == 66
    assert sum(len(store.chapters(book)) for book in store.books) == 1189
    assert store.chapters("Psalms") == list(range(1, 151))
    assert store.verse("Psalms", 23, 1) is not None
    assert store.verse("Solomon's Song", 1, 1) is not None
    assert store.verse("John", 3, 16).text.strip()


@pytest.mark.parametrize("key", sorted(RECOVERED))
def test_recovered_corpus_keeps_unicode_and_diacritics(key: str) -> None:
    store = corpus(key)
    texts = [record.text for record in store.records]
    assert any(any(ord(ch) > 127 for ch in text) for text in texts)
    assert not any("\ufffd" in text for text in texts)
    # Typographic quotation marks from the source edition survive the import.
    assert any("\u201c" in text or "\u2019" in text for text in texts)


def test_absent_verses_are_reported_and_never_fabricated() -> None:
    # ESV omits Matthew 17:21; the identifier exists in KJV but not in this
    # edition, so an exact lookup must return nothing rather than KJV's text.
    assert corpus("kjv").verse("Matthew", 17, 21) is not None
    assert corpus("esv").verse("Matthew", 17, 21) is None
    assert corpus("esv").resolve_exact("Matthew", 17, 21) is None
    # ... while the nearest-verse display path keeps the passage on screen.
    assert corpus("esv").resolve("Matthew", 17, 21) is not None

    report = translations.validate_payload(_payload("esv"))["report"]
    assert report["missing_verses"] == 17
    assert "Matthew 17:21" in report["missing_samples"]


def test_existing_translations_are_untouched() -> None:
    for key in ("kjv", "asv", "yoruba", "igbo", "hausa"):
        store = corpus(key)
        assert len(store.books) == 66
        assert store.verse("John", 3, 16).text.strip()
    assert corpus("yoruba").verse("John", 3, 16).text != corpus("kjv").verse("John", 3, 16).text


def test_catalogue_records_source_and_edition_for_every_recovered_translation() -> None:
    rows = {row["id"]: row for row in translations.catalog()}
    for key in RECOVERED:
        row = rows[key]
        assert row["status"] == "installed"
        assert row["bundled"] is True
        assert key.upper() in row["source"]
        assert row["source_edition"]
        assert row["copyright"]
        # V1.0.1 bundles the recovered editions under the publisher authorization
        # recorded in docs/V1_0_1_PUBLICATION_AUTHORIZATION.md.
        assert row["rights_status"] == "publisher-authorized-distribution"


def test_workspace_switches_to_a_recovered_translation_and_keeps_the_reference(
    qapp, data_dir: Path,
) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    workspace = controller.workspace
    assert workspace.setBibleTranslation("kjv")
    row = workspace.bibleRowForReference("John 3:16")
    assert row is not None

    assert workspace.setBibleTranslation("nkjv")
    assert workspace.bibleTranslation == "NKJV"
    assert workspace.bibleTranslationMeta["id"] == "nkjv"
    switched = workspace.bibleRowForReference("John 3:16")
    assert switched is not None
    assert switched["translation"] == "NKJV"
    assert switched["text"] != row["text"]

    assert workspace.setBibleTranslation("yoruba")
    assert workspace.bibleTranslation == "YORUBA"
    assert workspace.bibleRowForReference("John 3:16") is not None


# ------------------------------------------------------------------- importer


def _valid_payload(key: str = "kjvcopy") -> dict:
    payload = _payload("kjv")
    payload = dict(payload)
    payload.update({
        "id": key,
        "translation": key,
        "title": "KJV test copy",
        "language": "English",
        "licence": "Public domain",
        "source": "test fixture",
    })
    return payload


def test_stage_file_validates_without_touching_the_registry(tmp_path: Path) -> None:
    source = tmp_path / "copy.json"
    source.write_text(json.dumps(_valid_payload()), encoding="utf-8")
    destination = tmp_path / "installed"

    import importlib

    corpus_module = importlib.import_module("vsl.retrieval.corpus")

    result = translations.stage_file(source, destination)
    assert result["ok"], result.get("error")
    assert (destination / "kjvcopy.json").is_file()
    assert (destination / "kjvcopy.meta.json").is_file()
    assert destination not in corpus_module.search_dirs()

    try:
        translations.register(destination)
        assert destination in corpus_module.search_dirs()
        assert "kjvcopy" in available_translations()
    finally:
        (destination / "kjvcopy.json").unlink(missing_ok=True)
        (destination / "kjvcopy.meta.json").unlink(missing_ok=True)
        if destination in corpus_module._search_dirs:  # noqa: SLF001 - cleanup
            corpus_module._search_dirs.remove(destination)
        corpus_module.unload()


@pytest.mark.parametrize("content,expected", [
    (b"{ this is not json", "Could not read"),
    (b"", "Could not read"),
    (b"[1, 2, 3]", "not a JSON object"),
    (json.dumps({"books": ["Genesis"], "verses": []}).encode(), "needs"),
])
def test_malformed_files_are_rejected_with_a_message(
    tmp_path: Path, content: bytes, expected: str,
) -> None:
    source = tmp_path / "bad.json"
    source.write_bytes(content)
    result = translations.stage_file(source, tmp_path / "installed")
    assert result["ok"] is False
    assert expected.lower() in str(result["error"]).lower()
    assert not (tmp_path / "installed" / "bad.json").exists()


def test_duplicate_verse_references_are_rejected(tmp_path: Path) -> None:
    payload = _valid_payload("dupes")
    payload["verses"] = list(payload["verses"]) + [list(payload["verses"][0])]
    source = tmp_path / "dupes.json"
    source.write_text(json.dumps(payload), encoding="utf-8")
    result = translations.stage_file(source, tmp_path / "installed")
    assert result["ok"] is False
    assert "duplicate" in str(result["error"]).lower()


def test_unicode_path_with_spaces_installs(tmp_path: Path) -> None:
    folder = tmp_path / "Bibliothèque – édition 2026"
    folder.mkdir()
    source = folder / "ma traduction bíblique.json"
    source.write_text(json.dumps(_valid_payload("unicodetest")), encoding="utf-8")
    result = translations.stage_file(source, tmp_path / "installed")
    assert result["ok"], result.get("error")
    assert (tmp_path / "installed" / "unicodetest.json").is_file()


def test_duplicate_import_replaces_without_failing(tmp_path: Path) -> None:
    source = tmp_path / "copy.json"
    source.write_text(json.dumps(_valid_payload("repeat")), encoding="utf-8")
    first = translations.stage_file(source, tmp_path / "installed")
    second = translations.stage_file(source, tmp_path / "installed")
    assert first["ok"] and second["ok"]
    assert second["id"] == "repeat"


def test_the_application_never_constructs_a_widget_dialog() -> None:
    """The crash was a QWidget dialog in a QGuiApplication process."""

    source = Path(AppController.__module__.replace(".", "/") + ".py")
    text = (ROOT / "src" / source).read_text(encoding="utf-8")
    assert "PySide6.QtWidgets" not in text
    assert "getOpenFileName" not in text


def test_empty_selection_is_a_no_op(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    controller.installTranslationFromPath("")
    assert controller.translationImportBusy is False


def test_failed_import_keeps_the_application_usable(qapp, data_dir: Path) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    missing = data_dir / "does not exist.json"
    controller.installTranslationFromPath(missing.as_uri())

    deadline = time.monotonic() + 5.0
    while controller.translationImportBusy and time.monotonic() < deadline:
        QTest.qWait(10)
    assert controller.translationImportBusy is False
    assert "Could not read" in controller.message
    # The controller is still functional after a rejected import.
    assert controller.workspace.bibleTranslation == "KJV"


def test_successful_import_refreshes_the_list_without_a_restart(
    qapp, data_dir: Path,
) -> None:
    controller = AppController(ROOT, data_dir, open_outputs=False)
    before = {row["id"] for row in controller.workspace.bibleTranslationCatalog}
    payload = _valid_payload("freshimport")
    source = data_dir / "fresh import.json"
    source.write_text(json.dumps(payload), encoding="utf-8")

    controller.installTranslationFromPath(source.as_uri())
    deadline = time.monotonic() + 20.0
    while controller.translationImportBusy and time.monotonic() < deadline:
        QTest.qWait(10)

    options = {row["id"] for row in controller.workspace.bibleTranslationCatalog}
    assert "freshimport" in options
    assert options - before == {"freshimport"}
    assert controller.workspace.setBibleTranslation("freshimport")
    assert controller.workspace.bibleRowForReference("John 3:16") is not None


# -------------------------------------------------------------------- startup


def _wait(predicate, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QTest.qWait(10)
        if predicate():
            return
    pytest.fail("startup condition was not reached")


def test_startup_reports_real_states_and_measured_marks(monkeypatch, qapp) -> None:
    calls: list[str] = []
    loaded = threading.Event()
    release = threading.Event()

    def verify(progress=None):
        calls.append("verify")
        return {}

    def ensure(timeout=0, cancel_event=None):
        calls.append("ensure")
        loaded.set()
        release.wait(5)
        return {"ok": True}

    def probe(timeout=0):
        calls.append("probe")
        return {"ok": True}

    monkeypatch.setattr(nemo_asr, "verify_installation", verify)
    monkeypatch.setattr(nemo_asr, "ensure_server", ensure)
    monkeypatch.setattr(nemo_asr, "probe_streaming_context", probe)

    startup = AsrStartup()
    assert startup.state == "STARTING"
    startup.start()
    assert loaded.wait(5)
    _wait(lambda: startup.state == "LOADING_MODEL")
    release.set()
    _wait(lambda: startup.ready)

    assert startup.state == "READY"
    assert calls == ["verify", "ensure", "probe"]
    timeline = startup.timeline
    assert set(timeline) >= {"resourcesMs", "modelLoadedMs", "streamingReadyMs", "readyMs"}
    assert (timeline["resourcesMs"] <= timeline["modelLoadedMs"]
            <= timeline["streamingReadyMs"] <= timeline["readyMs"])
    assert startup.active is False


def test_startup_shows_streaming_phase_while_it_initializes(monkeypatch, qapp) -> None:
    entered = threading.Event()
    release = threading.Event()

    monkeypatch.setattr(nemo_asr, "verify_installation", lambda progress=None: {})
    monkeypatch.setattr(nemo_asr, "ensure_server", lambda timeout=0, cancel_event=None: {})

    def probe(timeout=0):
        entered.set()
        release.wait(5)
        return {"ok": True}

    monkeypatch.setattr(nemo_asr, "probe_streaming_context", probe)

    startup = AsrStartup()
    startup.start()
    assert entered.wait(5)
    _wait(lambda: startup.state == "INITIALIZING_STREAMING")
    assert startup.ready is False
    release.set()
    _wait(lambda: startup.ready)
    assert startup.state == "READY"


def test_startup_has_no_fixed_delay(monkeypatch, qapp) -> None:
    monkeypatch.setattr(nemo_asr, "verify_installation", lambda progress=None: {})
    monkeypatch.setattr(nemo_asr, "ensure_server", lambda timeout=0, cancel_event=None: {})
    monkeypatch.setattr(nemo_asr, "probe_streaming_context", lambda timeout=0: {"ok": True})

    startup = AsrStartup()
    started = time.monotonic()
    startup.start()
    _wait(lambda: startup.ready)
    elapsed = time.monotonic() - started
    assert elapsed < 1.0, f"startup waited {elapsed:.2f}s without any real work to do"


def test_startup_failure_is_truthful_and_retryable(monkeypatch, qapp) -> None:
    monkeypatch.setattr(
        nemo_asr, "verify_installation",
        lambda progress=None: (_ for _ in ()).throw(RuntimeError("runtime missing")),
    )
    startup = AsrStartup()
    startup.start()
    _wait(lambda: startup.failed)
    assert startup.state == "FAILED"
    assert startup.ready is False
    assert startup.active is True
    assert "runtime missing" in startup.error

    monkeypatch.setattr(nemo_asr, "verify_installation", lambda progress=None: {})
    monkeypatch.setattr(nemo_asr, "ensure_server", lambda timeout=0, cancel_event=None: {})
    monkeypatch.setattr(nemo_asr, "probe_streaming_context", lambda timeout=0: {"ok": True})
    startup.retry()
    _wait(lambda: startup.ready)
    assert startup.state == "READY"
    assert startup.error == ""
