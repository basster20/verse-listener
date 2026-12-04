"""Theme library: rows for QML, the active theme and JSON persistence.

Built-in themes are code; everything the operator creates is written to a
``themes.json`` document under the platform's application config directory
(``QStandardPaths.AppConfigLocation``), so VSL behaves the same on
Windows, Linux and macOS. Saving is explicit ("Save changes") which matches the
reference header; edits are live in the meantime.

The same document also holds two small pieces of session state that make the
designer survive a restart: the ``active_id`` of the selected theme and one
``drafts`` entry per customised theme (its unsaved palette). Drafts are
coalesced while a slider moves and flushed by the shutdown coordinator.
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from PySide6.QtCore import (
    Property,
    QAbstractListModel,
    QModelIndex,
    QObject,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)

from .builtin import BUILT_IN_THEMES
from .model import SCHEMA_VERSION, Theme, ThemeModel


#: Slider edits are coalesced into one write after this pause.
DRAFT_SAVE_MS = 350


def _local_path(value: str) -> Path:
    """Accept a plain path or the ``file://`` URL that a QML FileDialog gives us."""

    url = QUrl(value)
    if url.isLocalFile():
        return Path(url.toLocalFile())
    return Path(value)


class ThemeRepository:
    """Reads and writes the user theme document."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def load_document(self) -> dict:
        """The whole document, including the active theme and designer drafts."""

        if not self.path.exists():
            return {}
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return document if isinstance(document, dict) else {}

    def load(self) -> tuple[list[Theme], list[str]]:
        if not self.path.exists():
            return [], []
        try:
            document = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            return [], [f"could not read {self.path.name}: {error}"]
        entries = document.get("themes") if isinstance(document, dict) else document
        if not isinstance(entries, list):
            return [], [f"{self.path.name} does not contain a themes list"]
        themes: list[Theme] = []
        issues: list[str] = []
        for index, entry in enumerate(entries):
            theme = Theme.from_dict(entry)
            if not theme.id or theme.id in {t.id for t in themes}:
                theme.id = f"user-{index}-{theme.id}".strip("-")
            themes.append(theme)
            issues.extend(f"{theme.name}: {issue}" for issue in theme.issues)
        return themes, issues

    def save(
        self,
        themes: Iterable[Theme],
        *,
        active_id: str = "",
        drafts: dict[str, Theme] | None = None,
    ) -> None:
        """Write the user themes, the active selection and the designer drafts.

        Built-in palettes stay code: only user themes are stored, so editing one
        built-in theme can never rewrite another theme's defaults.
        """

        self.path.parent.mkdir(parents=True, exist_ok=True)
        document = {
            "schema_version": SCHEMA_VERSION,
            "active_id": str(active_id or ""),
            "themes": [theme.to_dict() for theme in themes if not theme.built_in],
            "drafts": {key: theme.to_dict() for key, theme in (drafts or {}).items()},
        }
        handle = tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=self.path.parent, delete=False, suffix=".tmp"
        )
        try:
            json.dump(document, handle, indent=2)
            handle.write("\n")
            handle.close()
            os.replace(handle.name, self.path)
        except BaseException:
            handle.close()
            with_errors = Path(handle.name)
            if with_errors.exists():
                with_errors.unlink()
            raise


@dataclass
class _Row:
    theme: Theme
    model: ThemeModel


class ThemeStore(QAbstractListModel):
    """Theme rows plus the one live :class:`ThemeModel` the outputs bind to."""

    activeChanged = Signal()
    searchChanged = Signal()
    countChanged = Signal()
    messageChanged = Signal()
    saved = Signal()

    _ROLES = {
        Qt.ItemDataRole.UserRole + 1: b"themeId",
        Qt.ItemDataRole.UserRole + 2: b"themeName",
        Qt.ItemDataRole.UserRole + 3: b"builtIn",
        Qt.ItemDataRole.UserRole + 4: b"themeObject",
    }

    def __init__(
        self,
        repository: ThemeRepository,
        live: ThemeModel | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._repository = repository
        self._live = live or ThemeModel()
        self._rows: list[_Row] = []
        self._visible: list[int] = []
        self._active_index = -1
        self._search = ""
        self._message = ""
        self._resolve_family = lambda requested: requested or "Figtree"
        self._resolve_path = lambda path: path
        #: Per-theme designer working copies, keyed by theme id. They live in
        #: ``themes.json`` next to the themes, so an unsaved palette edit still
        #: survives a full restart without mutating a shipped theme.
        self._drafts: dict[str, Theme] = {}
        self._loading = False
        self._edit_timer = QTimer(self)
        self._edit_timer.setSingleShot(True)
        self._edit_timer.setInterval(DRAFT_SAVE_MS)
        self._edit_timer.timeout.connect(self._store_draft)
        self._load()
        self._live.edited.connect(self._on_live_edited)

    # ------------------------------------------------------------------ setup

    def set_resolvers(self, family_resolver, path_resolver) -> None:
        self._resolve_family = family_resolver
        self._resolve_path = path_resolver
        for row in self._rows:
            row.model.set_family_resolver(family_resolver)
            row.model.set_path_resolver(path_resolver)
        self._live.set_family_resolver(family_resolver)
        self._live.set_path_resolver(path_resolver)

    def _load(self) -> None:
        document = self._repository.load_document()
        user_themes, issues = self._repository.load()
        themes = [theme.copy() for theme in BUILT_IN_THEMES]
        themes.extend(user_themes)
        self._rows = []
        for theme in themes:
            model = ThemeModel(theme, parent=self)
            model.set_family_resolver(self._resolve_family)
            model.set_path_resolver(self._resolve_path)
            self._rows.append(_Row(theme=theme, model=model))
        self._rebuild_visible()
        if issues:
            self._set_message(issues[0])
        known = {row.theme.id for row in self._rows}
        drafts: dict[str, Theme] = {}
        raw_drafts = document.get("drafts")
        if isinstance(raw_drafts, dict):
            for theme_id, entry in raw_drafts.items():
                if not isinstance(entry, dict) or theme_id not in known:
                    continue
                draft = Theme.from_dict(entry)
                draft.id = str(theme_id)
                draft.built_in = False
                drafts[str(theme_id)] = draft
        self._drafts = drafts
        if self._rows:
            # Restore the operator's selection before any window exists, so the
            # first frame already uses the saved theme instead of flashing the
            # first built-in palette.
            active_id = str(document.get("active_id") or "")
            index = next(
                (i for i, row in enumerate(self._rows) if row.theme.id == active_id), 0
            )
            self._activate(index, select_only=True)

    # ---------------------------------------------------------------- QML API

    @Property(QObject, constant=True)
    def activeTheme(self) -> ThemeModel:
        return self._live

    @Property(int, notify=activeChanged)
    def activeIndex(self) -> int:
        return self._active_index

    @Property(str, notify=activeChanged)
    def activeId(self) -> str:
        row = self._active_row()
        return row.theme.id if row else ""

    @Property(int, notify=countChanged)
    def count(self) -> int:
        return len(self._visible)

    @Property(str, notify=searchChanged)
    def search(self) -> str:
        return self._search

    @search.setter
    def search(self, value: str) -> None:
        text = str(value or "")
        if text != self._search:
            self._search = text
            self.searchChanged.emit()
            self._rebuild_visible()

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    def _set_message(self, text: str) -> None:
        if text != self._message:
            self._message = text
            self.messageChanged.emit()

    @Slot(int)
    def select(self, visible_row: int) -> None:
        if 0 <= visible_row < len(self._visible):
            self._activate(self._visible[visible_row])

    @Slot(str)
    def selectById(self, theme_id: str) -> None:
        for index, row in enumerate(self._rows):
            if row.theme.id == theme_id:
                self._activate(index)
                return

    def _activate(self, index: int, *, select_only: bool = False) -> None:
        if not 0 <= index < len(self._rows):
            return
        self._active_index = index
        row = self._rows[index]
        draft = self._drafts.get(row.theme.id)
        self._loading = True
        try:
            self._live.load(draft if draft is not None else row.theme)
            self._live.mark_saved()
        finally:
            self._loading = False
        self.activeChanged.emit()
        if select_only:
            return
        # Remember the selection; switching themes is rare, so one small write
        # per switch is cheap and keeps a crash from losing the choice.
        self._persist()

    def _active_row(self) -> _Row | None:
        if 0 <= self._active_index < len(self._rows):
            return self._rows[self._active_index]
        return None

    @Slot()
    def saveActive(self) -> None:
        row = self._active_row()
        if row is None:
            return
        original_id = row.theme.id
        if row.theme.built_in:
            # Editing a shipped theme creates a user copy rather than mutating it.
            self._activate(self.create(name=f"{self._live.themeName} copy", activate=True))
            row = self._active_row()
            if row is None:
                return
        theme = self._live.to_theme()
        theme.id = row.theme.id
        theme.built_in = False
        row.theme = theme
        row.model.load(theme)
        # The edits are now a real theme: neither the draft of the copied row
        # nor the draft left on the built-in original may reapply later.
        self._drafts.pop(theme.id, None)
        self._drafts.pop(original_id, None)
        self._persist()
        self._live.mark_saved()
        self.saved.emit()
        self._set_message(f'Saved "{theme.name}"')
        self._refresh_row(row)

    @Slot(str, result=int)
    def create(self, name: str = "New Theme", activate: bool = True) -> int:
        base = self._live.to_theme()
        base.id = f"user-{uuid.uuid4().hex[:10]}"
        base.name = (str(name or "").strip() or "New Theme")[:80]
        base.built_in = False
        row = _Row(theme=base, model=ThemeModel(base, parent=self))
        row.model.set_family_resolver(self._resolve_family)
        row.model.set_path_resolver(self._resolve_path)
        self._rows.append(row)
        self._persist()
        self._rebuild_visible()
        if activate:
            self._activate(len(self._rows) - 1)
        return len(self._rows) - 1

    @Slot(result=int)
    def duplicateActive(self) -> int:
        return self.create(name=f"{self._live.themeName} copy")

    @Slot(int)
    def remove(self, visible_row: int) -> None:
        if not 0 <= visible_row < len(self._visible):
            return
        index = self._visible[visible_row]
        row = self._rows[index]
        if row.theme.built_in:
            self._set_message("Built-in themes cannot be deleted")
            return
        del self._rows[index]
        self._drafts.pop(row.theme.id, None)
        self._persist()
        self._rebuild_visible()
        self._activate(min(index, len(self._rows) - 1))
        self._set_message(f'Deleted "{row.theme.name}"')

    @Slot(str, result=bool)
    def importFile(self, path: str) -> bool:
        source = _local_path(path)
        try:
            document = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            self._set_message(f"Import failed: {error}")
            return False
        if isinstance(document, dict):
            entries = document.get("themes")
            if not isinstance(entries, list):
                entries = [document]  # a single exported theme
        elif isinstance(document, list):
            entries = document
        else:
            entries = None
        if not entries:
            self._set_message("Import failed: no theme found in file")
            return False
        existing = {row.theme.id for row in self._rows}
        imported: list[Theme] = []  # noqa: F841 - kept for the message below
        for entry in entries:
            theme = Theme.from_dict(entry)
            theme.built_in = False
            if not theme.id or theme.id in existing:
                theme.id = f"user-{uuid.uuid4().hex[:10]}"
            existing.add(theme.id)
            imported.append(theme)
            self._rows.append(_Row(theme=theme, model=ThemeModel(theme, parent=self)))
        self._persist()
        self._rebuild_visible()
        self._activate(len(self._rows) - len(imported))
        self._set_message(f"Imported {len(imported)} theme(s)")
        return True

    @Slot(str, result=bool)
    def exportActive(self, path: str) -> bool:
        target = _local_path(path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(self._live.to_theme().to_dict(), indent=2) + "\n", encoding="utf-8")
        except OSError as error:
            self._set_message(f"Export failed: {error}")
            return False
        self._set_message(f"Exported to {target.name}")
        return True

    def _on_live_edited(self) -> None:
        """Coalesce slider edits into one writer call a moment later."""

        if self._loading or self._active_row() is None:
            return
        self._edit_timer.start()

    def _store_draft(self) -> None:
        row = self._active_row()
        if row is None:
            return
        theme = self._live.to_theme()
        theme.id = row.theme.id
        previous = self._drafts.get(row.theme.id)
        if theme == row.theme:
            if previous is None:
                return  # back at the shipped values: no draft to keep
            self._drafts.pop(row.theme.id, None)
        else:
            if previous == theme:
                return
            self._drafts[row.theme.id] = theme
        self._persist()

    @Slot()
    def flush(self) -> None:
        """Persist any pending designer edit; called from the shutdown path."""

        if self._edit_timer.isActive():
            self._edit_timer.stop()
            self._store_draft()
        self._persist()

    def _persist(self) -> None:
        row = self._active_row()
        try:
            self._repository.save(
                [item.theme for item in self._rows],
                active_id=row.theme.id if row is not None else "",
                drafts=self._drafts,
            )
        except OSError as error:
            self._set_message(f"Could not save themes: {error}")

    def user_themes(self) -> list[Theme]:
        return [row.theme.copy() for row in self._rows if not row.theme.built_in]

    # ------------------------------------------------------------ model glue

    def _rebuild_visible(self) -> None:
        needle = self._search.strip().casefold()
        self.beginResetModel()
        self._visible = [
            index for index, row in enumerate(self._rows) if not needle or needle in row.theme.name.casefold()
        ]
        self.endResetModel()
        self.countChanged.emit()

    def _refresh_row(self, row: _Row) -> None:
        if row in self._rows:
            position = self._rows.index(row)
            self.dataChanged.emit(self.index(position), self.index(position))

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802 (Qt API)
        return 0 if parent.isValid() else len(self._visible)

    def roleNames(self) -> dict[int, bytes]:  # noqa: N802 (Qt API)
        return dict(self._ROLES)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or not 0 <= index.row() < len(self._visible):
            return None
        row = self._rows[self._visible[index.row()]]
        if role == Qt.ItemDataRole.UserRole + 1:
            return row.theme.id
        if role == Qt.ItemDataRole.UserRole + 2:
            return row.theme.name
        if role == Qt.ItemDataRole.UserRole + 3:
            return row.theme.built_in
        if role == Qt.ItemDataRole.UserRole + 4:
            return row.model
        return None

    @Slot(int, result=QObject)
    def themeAt(self, visible_row: int) -> ThemeModel:
        if 0 <= visible_row < len(self._visible):
            return self._rows[self._visible[visible_row]].model
        return self._rows[0].model if self._rows else self._live

    def all_themes(self) -> list[Theme]:
        return [row.theme.copy() for row in self._rows]
