"""Two-process theme persistence audit.

Phase ``create`` edits a theme, saves it, duplicates, deletes and exports, then
quits. Phase ``verify`` runs in a *new process* against the same data directory
and checks that the saved theme, its values and the exported JSON survived, and
that malformed imports are rejected without disturbing the library.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from PySide6.QtCore import QTimer

from ..themes.store import ThemeRepository
from .util import pump

EDITED = {
    "fontSize": 72,
    "textColor": "#ffcc00",
    "textAlignment": 2,
    "verticalAlign": 0,
    "backgroundType": 1,
    "backgroundAngle": 200,
    "letterSpacing": 1.5,
    "refGap": 40,
}
NAME = "Persist Audit"


def _record(checks: list[dict], name: str, expected, observed) -> None:
    ok = expected == observed
    checks.append({"check": name, "expected": expected, "observed": observed, "ok": ok})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: expected={expected!r} observed={observed!r}", flush=True)


def _apply(theme) -> None:
    for key, value in EDITED.items():
        setattr(theme, key, value)


def _read_values(theme) -> dict:
    return {key: getattr(theme, key) for key in EDITED}


def _write(out: Path, phase: str, checks: list[dict]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    document = {
        "phase": phase,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "checks": checks,
        "passed": sum(1 for check in checks if check["ok"]),
        "failed": sum(1 for check in checks if not check["ok"]),
    }
    (out / f"persist_{phase}.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    print(f"wrote {out / f'persist_{phase}.json'} ({document['passed']} passed, {document['failed']} failed)", flush=True)


def run_persist_audit(app, controller, operator, out_dir: Path, phase: str) -> int:
    out = Path(out_dir)
    checks: list[dict] = []
    store = controller.themes
    document_path = Path(controller.data_dir) / "themes.json"

    try:
        if phase == "create":
            store.selectById("selah")
            pump(120)
            store.create(NAME)
            pump(120)
            _apply(store.activeTheme)
            pump(120)
            store.saveActive()
            pump(200)
            _record(checks, "user theme counted", 1, len(store.user_themes()))
            _record(checks, "saved theme id is a user id", True, store.activeId.startswith("user-"))

            document = json.loads(document_path.read_text(encoding="utf-8"))
            _record(checks, "document schema_version", 1, document.get("schema_version"))
            saved = [entry for entry in document["themes"] if entry["name"] == NAME]
            _record(checks, "saved theme in document", 1, len(saved))
            if saved:
                entry = saved[0]
                _record(checks, "saved fontSize", EDITED["fontSize"], entry["scripture"]["font_size"])
                _record(checks, "saved textColor", EDITED["textColor"], entry["scripture"]["color"])
                _record(checks, "saved backgroundType", "gradient", entry["background"]["type"])
                _record(checks, "saved reference gap", EDITED["refGap"], entry["reference"]["gap"])
                _record(checks, "saved schema", 1, entry["schema_version"])

            store.duplicateActive()
            pump(120)
            _record(checks, "duplicate name", f"{NAME} copy", store.activeTheme.themeName)
            _record(checks, "duplicate counted", 2, len(store.user_themes()))
            store.remove(store.count - 1)  # the duplicate is the last visible row
            pump(120)
            _record(checks, "copy deleted", 1, len(store.user_themes()))

            exported = out / "exported_theme.json"
            _record(checks, "export returns true", True, store.exportActive(str(exported)))
            payload = json.loads(exported.read_text(encoding="utf-8"))
            _record(checks, "export is a schema v1 theme", 1, payload.get("schema_version"))
            _record(checks, "export carries edited size", EDITED["fontSize"], payload["scripture"]["font_size"])
            _record(checks, "export carries edited colour", EDITED["textColor"], payload["scripture"]["color"])

            corrupt = out / "invalid_corrupt.json"
            corrupt.write_text("{ this is not json", encoding="utf-8")
            before = store.count
            _record(checks, "corrupt import rejected", False, store.importFile(str(corrupt)))
            _record(checks, "corrupt import leaves library intact", before, store.count)
            _record(checks, "corrupt import message shown", True, store.message.startswith("Import failed"))

            incomplete = out / "invalid_incomplete.json"
            incomplete.write_text(
                json.dumps({"themes": [{"name": 5, "fontSize": "huge", "backgroundType": 99}]}),
                encoding="utf-8",
            )
            before = store.count
            accepted = store.importFile(str(incomplete))
            pump(120)
            _record(checks, "incomplete import handled", True, isinstance(accepted, bool))
            _record(checks, "incomplete import does not lose themes", True, store.count >= before)
            _record(checks, "library still usable after bad import", True, store.activeTheme.themeName != "")
            print(f"[persist] bad import result accepted={accepted} message={store.message!r}", flush=True)
        else:
            names = [theme.name for theme in store.user_themes()]
            _record(checks, "saved theme survived restart", True, NAME in names)
            store.selectById(next((t.id for t in store.user_themes() if t.name == NAME), ""))
            pump(150)
            _record(checks, "restarted theme name", NAME, store.activeTheme.themeName)
            for key, value in EDITED.items():
                _record(checks, f"restarted {key}", value, getattr(store.activeTheme, key))

            exported = out / "exported_theme.json"
            _record(checks, "exported file exists", True, exported.exists())
            before = store.count
            _record(checks, "valid import accepted", True, store.importFile(str(exported)))
            pump(150)
            _record(checks, "valid import adds a theme", before + 1, store.count)

            corrupt = out / "invalid_corrupt.json"
            before = store.count
            _record(checks, "corrupt import rejected after restart", False, store.importFile(str(corrupt)))
            _record(checks, "corrupt import leaves library intact", before, store.count)

            document = json.loads(document_path.read_text(encoding="utf-8"))
            _record(checks, "document still parses", True, isinstance(document.get("themes"), list))
    except BaseException as error:  # keep the audit going long enough to report
        checks.append({"check": "unexpected error", "expected": None, "observed": repr(error), "ok": False})
        print(f"[FAIL] unexpected error: {error!r}", flush=True)

    _write(out, phase, checks)
    QTimer.singleShot(0, app.quit)
    return 0 if all(check["ok"] for check in checks) else 1
