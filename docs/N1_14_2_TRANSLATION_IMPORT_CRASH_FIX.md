# N-1.14.2 — Install Translation from File: crash and fix

**Milestone:** N-1.14.2, Part B
**Scope:** native prototype (`native-prototype/`)
**Symptom:** pressing **Install translation → Install from file** terminated the
whole application.

## 1. Where the action actually went

```
qml/panels/SettingsOverlay.qml
    AppButton { onClicked: App.installTranslation() }
        ↓
src/vsl/application/app.py
    @Slot(result=dict)
    def installTranslation(self) -> dict:
        path, _ = QFileDialog.getOpenFileName(None, "Install Bible translation",
                                              str(Path.home()), "Bible JSON (*.json)")
        result = translations.install_file(Path(path), self._translation_dir)
        ...
```

The Python side was a straight call into the existing validator/installer, so the
file parser was not the suspect. The dialog was.

## 2. Root cause

VSL is a Qt Quick application and boots **`QGuiApplication`**
(`src/vsl/main.py:118`). It never imports Qt Widgets at runtime.

`QFileDialog` is a `QWidget`. Constructing any QWidget without a
`QApplication` is a fatal Qt error:

```
QWidget: Cannot create a QWidget without QApplication
```

Qt handles that with `qFatal`, i.e. it aborts the process — no Python exception,
no traceback, no chance to catch it. That is exactly "clicking the button crashes
the entire application".

Reproduction on this machine (a 10-line script, run under the same offscreen
platform the test-suite uses):

```python
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog
app = QGuiApplication(sys.argv[:1])
print("about to create the widget dialog", flush=True)
QFileDialog.getOpenFileName(None, "Install Bible translation", ".", "Bible JSON (*.json)")
print("returned without crashing", flush=True)
```

```
$ .venv/Scripts/python.exe qwidget_abort.py
about to create the widget dialog
exit=127
```

The interpreter dies inside `getOpenFileName`; the second `print` never runs.

The static `getOpenFileName` is also a nested modal event loop, so even with a
`QApplication` it would have blocked the Qt thread for the whole dialog.

## 3. The fix

### 3.1 The chooser is now the Qt Quick dialog

`SettingsOverlay.qml` already had `QtQuick.Dialogs` in the project (theme import
and background pickers). The translation chooser is the same component:

```qml
FileDialog {
    id: translationInstallDialog
    title: "Install Bible translation"
    nameFilters: ["Bible JSON (*.json)"]
    onAccepted: App.installTranslationFromPath(selectedFile.toString())
}
```

No Qt Widgets, no widget construction, no native modal loop inside a slot, and
cancelling simply ends the dialog (`onRejected` is a no-op), leaving the app
untouched.

### 3.2 The slot is asynchronous and never raises into QML

```python
@Slot(str)
def installTranslationFromPath(self, path: str) -> None:
    text = str(path or "").strip()
    if not text:
        return                                   # cancel / empty selection
    local = QUrl(text).toLocalFile() or text      # file:///… → C:\…
    ...
    self._translation_import_busy = True
    self.translationInstallChanged.emit()         # button shows "Validating…"
    threading.Thread(target=self._run_translation_import,
                     args=(source,), daemon=True).start()
```

* `QUrl(...).toLocalFile()` handles the `file:///C:/…` URL QML returns,
  including spaces and non-ASCII characters.
* A 4–5 MB corpus takes hundreds of milliseconds to read, parse and validate, so
  the work moved off the GUI thread: `stage_file()` on the worker,
  `register()` and `refreshTranslations()` back on the GUI thread via a queued
  `Signal(dict)`.
* Every exception in the worker is caught and turned into
  `{"ok": False, "error": …}`; the operator sees a toast, the application
  continues.
* A second click while a validation is running is refused with a message rather
  than starting a second worker.

### 3.3 `install_file` was split, not duplicated

```python
def stage_file(source, destination, translation_id="") -> dict:
    """Read, validate and write the corpus; touches no global state."""

def register(directory: Path) -> None:
    """add_search_dir(destination); unload()"""

def install_file(source, destination, translation_id="") -> dict:
    result = stage_file(...)
    if result.get("ok"):
        register(destination)
    return result
```

`install_file` keeps its old behaviour for non-GUI callers (tests, scripts), and
the GUI uses the two halves on the correct threads. `corpus.add_search_dir` /
`corpus.unload` therefore only ever run on the GUI thread, so `available_translations()`
cannot observe the module list half-mutated.

### 3.4 A second defect the new flow exposed

`corpus.available_translations()` treated `<id>.meta.json` — the installer's own
metadata sidecar — as a translation. After a successful import the selector
gained a bogus `FRESHIMPORT.META` entry that could never be loaded. Fixed by
excluding `*.meta.json` from the scan.

## 4. Behaviour now

| Scenario | Result |
|---|---|
| Valid corpus | validated off-thread, installed, listed immediately, selectable without restart |
| Unsupported file (JSON list / no corpus keys) | rejected with "the file is not a JSON object" / "missing …" message |
| Corrupt JSON | "Could not read the JSON corpus: …" |
| Empty file | "Could not read the JSON corpus: …" |
| Unicode + diacritics in path and name | installs (`Bibliothèque – édition 2026/…`) |
| Path containing spaces | installs (`fresh import.json`) |
| Dialog cancelled | no-op; no message, no state change, app unaffected |
| Same file imported twice | second import succeeds, same id, no duplicate entry |
| Import while the app is in use | work happens on a worker thread; the UI stays responsive; the button is disabled while busy |
| Missing file | "Could not read the JSON corpus: …" toast; VSL stays on KJV and usable |

## 5. Files changed

| File | Change |
|---|---|
| `src/vsl/application/app.py` | removed the `QFileDialog`/QtWidgets import; new `installTranslationFromPath` slot, worker, queued result slot, `translationImportBusy` property |
| `src/vsl/retrieval/translations.py` | `install_file` split into `stage_file` + `register` |
| `src/vsl/retrieval/corpus.py` | `available_translations()` ignores `*.meta.json` sidecars |
| `qml/panels/SettingsOverlay.qml` | `QtQuick.Dialogs` import, `FileDialog`, busy-aware button |
| `tests/test_n1142_recovery_and_startup.py` | importer regression tests (see §6) |

## 6. Tests

All in `tests/test_n1142_recovery_and_startup.py`, all passing:

```
test_stage_file_validates_without_touching_the_registry
test_malformed_files_are_rejected_with_a_message[4 cases]
test_duplicate_verse_references_are_rejected
test_unicode_path_with_spaces_installs
test_duplicate_import_replaces_without_failing
test_the_application_never_constructs_a_widget_dialog
test_empty_selection_is_a_no_op
test_failed_import_keeps_the_application_usable
test_successful_import_refreshes_the_list_without_a_restart
```

`test_successful_import_refreshes_the_list_without_a_restart` drives the real
`AppController` slot with a `file:///…` URL, waits for the queued result, then
checks that the new translation appears in `bibleTranslationCatalog` and can be
selected — without restarting the controller.

## 7. Limitation

The dialog itself is Qt's own `FileDialog`, exercised through QML load and the
QML-side wiring (`App.installTranslationFromPath(selectedFile.toString())`). The
automated tests call the slot directly with file URLs rather than clicking a
native file chooser, because a file chooser cannot be driven headlessly on this
machine.
