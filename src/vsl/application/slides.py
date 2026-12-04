"""Slide decks and the one presentation path for slide content.

Decks are operator data, not a second presentation state. Presenting a slide
writes a slide Verse into the existing :class:`PresentationService`; therefore
Direct, HDMI and NDI all keep rendering the same shared canvas. Stopping a
slide presentation restores the verse that was live before the deck started.

The store is a single versioned JSON document next to the other application
data. Slider preferences are not invented here; only deck content, selection
and the active deck are persisted.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..presentation.models import Verse
from ..presentation.state import PresentationService

SCHEMA_VERSION = 1


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _clean(value, fallback: str = "") -> str:
    return str(value if value is not None else fallback).replace("\x00", "").strip()


class SlideDeck(QObject):
    """Deck authoring, selection, persistence and shared-renderer presentation."""

    changed = Signal()
    selectionChanged = Signal()
    presentingChanged = Signal()
    messageChanged = Signal()

    def __init__(self, presentation: PresentationService, data_dir: Path,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._presentation = presentation
        self._path = Path(data_dir) / "slides.json"
        self._decks: list[dict] = []
        self._active_deck = 0
        self._selected = 0
        self._presenting = False
        self._return_verse: Verse | None = None
        self._message = ""
        self._load()
        # The deck does not own the programme; PresentationService does. When
        # something else takes it (manual navigation, Follow, a restored verse)
        # this deck's session is over, so it must stop reporting that it is
        # presenting and must not keep a stale verse to restore later.
        self._presentation.verseChanged.connect(self._on_presentation_changed)

    # ------------------------------------------------------------- properties

    @Property(list, notify=changed)
    def decks(self) -> list[dict]:
        return [
            {"index": index, "id": deck["id"], "name": deck["name"],
             "slideCount": len(deck["slides"])}
            for index, deck in enumerate(self._decks)
        ]

    @Property(int, notify=changed)
    def activeDeck(self) -> int:
        return self._active_deck

    @Property(str, notify=changed)
    def deckName(self) -> str:
        deck = self._deck()
        return str(deck.get("name") or "") if deck else ""

    @Property(list, notify=selectionChanged)
    def slides(self) -> list[dict]:
        deck = self._deck()
        if deck is None:
            return []
        return [
            {"index": index, "id": slide["id"], "title": slide["title"],
             "body": slide["body"], "number": index + 1}
            for index, slide in enumerate(deck["slides"])
        ]

    @Property(int, notify=selectionChanged)
    def selectedIndex(self) -> int:
        return self._selected

    @Property(str, notify=selectionChanged)
    def selectedTitle(self) -> str:
        slide = self._slide()
        return str(slide.get("title") or "") if slide else ""

    @Property(str, notify=selectionChanged)
    def selectedBody(self) -> str:
        slide = self._slide()
        return str(slide.get("body") or "") if slide else ""

    @Property(bool, notify=selectionChanged)
    def hasSelection(self) -> bool:
        return self._slide() is not None

    @Property(bool, notify=presentingChanged)
    def presenting(self) -> bool:
        return self._presenting

    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    @Property(str, constant=True)
    def path(self) -> str:
        return str(self._path)

    # ---------------------------------------------------------------- actions

    @Slot(str, result=bool)
    def createDeck(self, name: str = "") -> bool:
        title = _clean(name) or f"Deck {len(self._decks) + 1}"
        self._decks.append({"id": _new_id("deck"), "name": title, "slides": []})
        self._active_deck = len(self._decks) - 1
        self._selected = 0
        self._save()
        self.changed.emit()
        self.selectionChanged.emit()
        self._set_message(f"Created {title}")
        return True

    @Slot(int, result=bool)
    def selectDeck(self, index: int) -> bool:
        value = int(index)
        if not 0 <= value < len(self._decks):
            return False
        self._active_deck = value
        self._selected = 0 if self._decks[value]["slides"] else -1
        self._save()
        self.changed.emit()
        self.selectionChanged.emit()
        return True

    @Slot(str, result=bool)
    def renameDeck(self, name: str) -> bool:
        deck = self._deck()
        title = _clean(name)
        if deck is None or not title:
            return False
        deck["name"] = title
        self._save()
        self.changed.emit()
        return True

    @Slot(result=bool)
    def deleteDeck(self) -> bool:
        if len(self._decks) <= 1:
            self._set_message("Keep at least one deck")
            return False
        deck = self._decks.pop(self._active_deck)
        self._active_deck = min(self._active_deck, len(self._decks) - 1)
        self._selected = 0 if self._decks[self._active_deck]["slides"] else -1
        self._save()
        self.changed.emit()
        self.selectionChanged.emit()
        self._set_message(f"Deleted {deck.get('name', 'deck')}")
        return True

    @Slot(result=bool)
    def addSlide(self) -> bool:
        deck = self._deck()
        if deck is None:
            return False
        deck["slides"].append({
            "id": _new_id("slide"), "title": "New slide", "body": "",
        })
        self._selected = len(deck["slides"]) - 1
        self._save()
        self.changed.emit()
        self.selectionChanged.emit()
        return True

    @Slot(int, result=bool)
    def deleteSlide(self, index: int) -> bool:
        deck = self._deck()
        value = int(index)
        if deck is None or not 0 <= value < len(deck["slides"]):
            return False
        deck["slides"].pop(value)
        if not deck["slides"]:
            self._selected = -1
        else:
            self._selected = min(value, len(deck["slides"]) - 1)
        self._save()
        self.changed.emit()
        self.selectionChanged.emit()
        return True

    @Slot(int, result=bool)
    def selectSlide(self, index: int) -> bool:
        deck = self._deck()
        value = int(index)
        if deck is None or not 0 <= value < len(deck["slides"]):
            return False
        self._selected = value
        self._save()
        self.selectionChanged.emit()
        return True

    @Slot(int, result=bool)
    def moveSlideUp(self, index: int) -> bool:
        return self._move(index, -1)

    @Slot(int, result=bool)
    def moveSlideDown(self, index: int) -> bool:
        return self._move(index, 1)

    def _move(self, index: int, delta: int) -> bool:
        deck = self._deck()
        value = int(index)
        target = value + int(delta)
        if deck is None or not 0 <= value < len(deck["slides"]):
            return False
        if not 0 <= target < len(deck["slides"]):
            return False
        slides = deck["slides"]
        slides[value], slides[target] = slides[target], slides[value]
        self._selected = target
        self._save()
        self.changed.emit()
        self.selectionChanged.emit()
        return True

    @Slot(str, result=bool)
    def setSlideTitle(self, title: str) -> bool:
        slide = self._slide()
        if slide is None:
            return False
        slide["title"] = _clean(title)
        self._save()
        self.selectionChanged.emit()
        return True

    @Slot(str, result=bool)
    def setSlideBody(self, body: str) -> bool:
        slide = self._slide()
        if slide is None:
            return False
        slide["body"] = _clean(body)
        self._save()
        self.selectionChanged.emit()
        return True

    @Slot(result=bool)
    def presentSelected(self) -> bool:
        return self.presentSlide(self._selected)

    @Slot(int, result=bool)
    def presentSlide(self, index: int) -> bool:
        deck = self._deck()
        slide = self._slide(index)
        if deck is None or slide is None:
            self._set_message("Add a slide before presenting")
            return False
        title = _clean(slide.get("title")) or f"Slide {index + 1}"
        body = _clean(slide.get("body"))
        if not body:
            self._set_message("Write slide text before presenting")
            return False
        if not self._presenting:
            self._return_verse = self._presentation.snapshot()
        verse = Verse(reference=title, text=body, translation="",
                      source="slide", origin="manual", evidence=None)
        if not self._presentation.present(verse):
            return False
        self._selected = int(index)
        self._presenting = True
        self._save()
        self.selectionChanged.emit()
        self.presentingChanged.emit()
        self._set_message(f"{title} is live")
        return True

    @Slot(result=bool)
    def stopPresentation(self) -> bool:
        if not self._presenting:
            return False
        # If another presentation replaced the slide, leave it alone; stopping
        # the deck must never overwrite newer Scripture. Clearing the session
        # before the restore keeps the presentation watcher from treating the
        # restored verse as an outside takeover.
        restore = self._return_verse
        live = str(self._presentation.source or "") == "slide"
        self._return_verse = None
        self._presenting = False
        self.presentingChanged.emit()
        if live and restore is not None:
            self._presentation.present(restore)
            self._set_message("Slide presentation stopped; previous Scripture restored")
        else:
            self._set_message("Slide presentation stopped")
        return True

    @Slot(result=bool)
    def nextSlide(self) -> bool:
        deck = self._deck()
        if deck is None or not deck["slides"]:
            return False
        index = self._selected
        if index < 0:
            index = 0
        elif index + 1 >= len(deck["slides"]):
            return False
        return self.presentSlide(index + 1)

    @Slot(result=bool)
    def previousSlide(self) -> bool:
        deck = self._deck()
        if deck is None or not deck["slides"]:
            return False
        index = self._selected
        if index <= 0:
            return False
        return self.presentSlide(index - 1)

    # -------------------------------------------------------------- internals

    def _on_presentation_changed(self) -> None:
        """End this deck's session when another surface takes the programme."""

        if not self._presenting:
            return
        if str(self._presentation.source or "") == "slide":
            return  # one of this deck's own slides is still live
        self._presenting = False
        self._return_verse = None
        self.presentingChanged.emit()

    def _deck(self) -> dict | None:
        if 0 <= self._active_deck < len(self._decks):
            return self._decks[self._active_deck]
        return None

    def _slide(self, index: int | None = None) -> dict | None:
        deck = self._deck()
        if deck is None:
            return None
        value = self._selected if index is None else int(index)
        if 0 <= value < len(deck["slides"]):
            return deck["slides"][value]
        return None

    def _set_message(self, message: str) -> None:
        self._message = str(message or "")
        self.messageChanged.emit()

    def _load(self) -> None:
        issue = ""
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("slides settings must be a JSON object")
            decks = payload.get("decks")
            if not isinstance(decks, list) or not decks:
                raise ValueError("no deck records")
            cleaned = []
            for deck in decks:
                if not isinstance(deck, dict):
                    continue
                slides = deck.get("slides")
                if not isinstance(slides, list):
                    slides = []
                clean_slides = []
                for slide in slides:
                    if not isinstance(slide, dict):
                        continue
                    clean_slides.append({
                        "id": _clean(slide.get("id")) or _new_id("slide"),
                        "title": _clean(slide.get("title")),
                        "body": _clean(slide.get("body")),
                    })
                cleaned.append({
                    "id": _clean(deck.get("id")) or _new_id("deck"),
                    "name": _clean(deck.get("name")) or "Deck",
                    "slides": clean_slides,
                })
            if not cleaned:
                raise ValueError("no usable deck records")
            self._decks = cleaned
            self._active_deck = max(0, min(int(payload.get("active_deck") or 0),
                                           len(self._decks) - 1))
            selected = int(payload.get("selected_slide") or 0)
            slides = self._decks[self._active_deck]["slides"]
            self._selected = max(0, min(selected, len(slides) - 1)) if slides else -1
            if int(payload.get("schema_version") or 0) > SCHEMA_VERSION:
                issue = "Slides came from a newer build; known fields were loaded."
        except FileNotFoundError:
            self._decks = [{"id": _new_id("deck"), "name": "Welcome", "slides": []}]
            self._active_deck = 0
            self._selected = -1
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
            self._decks = [{"id": _new_id("deck"), "name": "Welcome", "slides": []}]
            self._active_deck = 0
            self._selected = -1
            issue = f"Slides could not be read; a fresh deck was created ({error})."
        if issue:
            self._set_message(issue)

    def _save(self) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "active_deck": self._active_deck,
            "selected_slide": self._selected,
            "decks": self._decks,
        }
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".json.part")
            temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
            os.replace(temporary, self._path)
        except OSError as error:
            self._set_message(f"Slides could not be saved: {error}")
