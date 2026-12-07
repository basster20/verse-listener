"""PySide6's import hook must not keep every module's source in memory.

PySide6 wraps ``import`` and asks of each new module whether its source
mentions PySide6. Its own check reads the source through ``linecache`` and
leaves it there: ~665 files and ~38 MB of strings once numpy, scipy and VSL
are loaded. ``quiet_pyside_import_hook`` gives the same answer without the
cache; these tests pin both halves of that.
"""

from __future__ import annotations

import inspect
import json
import linecache
import sys
from pathlib import Path

import PySide6.QtCore  # noqa: F401 - installs PySide6's import hook

from vsl.services.memory import _source_mentions_pyside, quiet_pyside_import_hook


def test_the_hook_is_quiet_and_still_where_vsl_expects_it() -> None:
    # If a PySide6 upgrade renames or drops the hook, this fails: check whether
    # the upgrade still caches source, then update or remove the workaround.
    assert quiet_pyside_import_hook() is True
    feature = sys.modules["shibokensupport.feature"]
    assert feature._mod_uses_pyside is _source_mentions_pyside
    assert quiet_pyside_import_hook() is True  # idempotent


def test_imports_through_the_hook_leave_no_source_behind(tmp_path: Path, monkeypatch) -> None:
    quiet_pyside_import_hook()
    plain = tmp_path / "vsl_probe_plain_module.py"
    plain.write_text("VALUE = 1\n" * 4000, encoding="utf-8")
    qt = tmp_path / "vsl_probe_qt_module.py"
    qt.write_text("from PySide6 import QtCore  # noqa: F401\nVALUE = 2\n", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        # ``__import__`` is what an import statement calls, so PySide6's
        # wrapper sees these exactly as it sees the app's own imports.
        __import__("vsl_probe_plain_module")
        __import__("vsl_probe_qt_module")
        cached = {Path(name).name for name in linecache.cache}
        assert plain.name not in cached and qt.name not in cached
        # PySide6 still records the same verdicts its own check would.
        verdicts = sys.modules["shibokensupport.feature"].pyside_feature_dict
        assert verdicts.get("vsl_probe_plain_module") == -1
        assert verdicts.get("vsl_probe_qt_module") == 0
    finally:
        sys.modules.pop("vsl_probe_plain_module", None)
        sys.modules.pop("vsl_probe_qt_module", None)


def test_the_quiet_check_agrees_with_pyside6s_own_check() -> None:
    import vsl.ndi.frame as uses_pyside

    for module in (uses_pyside, json, inspect):
        expected = "PySide6" in inspect.getsource(module)
        assert _source_mentions_pyside(module) is expected, module.__name__
    # Modules without a source file answer False, as getsource raising did.
    assert _source_mentions_pyside(sys) is False
    assert _source_mentions_pyside(PySide6.QtCore) is False
