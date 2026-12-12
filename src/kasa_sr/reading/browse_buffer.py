"""Browse mode: a linear, arrow-key-navigable copy of a web document (platform independent).

The Windows runtime fills a ``BrowseBuffer`` from UI Automation; everything here is pure logic
so it is unit-tested on any platform.

Keys in browse mode (the keyboard hook swallows them so the page never sees them):
  Up/Down              previous/next item          Ctrl+Home/End   top/bottom
  H 1-6 K B E F C X L I G T D   next heading, heading level, link, button, edit, form field,
                       combo box, checkbox, list, list item, graphic, table, landmark (Shift = previous)
  Enter / Space        activate: links and buttons are pressed; edit fields and combo boxes enter
                       focus mode (keys then go to the page) — nothing opens or grabs keys until then.
  Kasa+Space           switch browse/focus mode;   Escape (in focus mode) back to browse mode.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# Item kinds
TEXT, HEADING, LINK, BUTTON, EDIT, COMBO, CHECKBOX, RADIO, LIST, LIST_ITEM, GRAPHIC, TABLE, LANDMARK, \
    SEPARATOR, OTHER = ("text", "heading", "link", "button", "edit", "combo box", "checkbox", "radio button",
                        "list", "list item", "graphic", "table", "landmark", "separator", "other")

FORM_FIELD_KINDS = {EDIT, COMBO, CHECKBOX, RADIO, BUTTON}
# Kinds that need focus mode to be used (typing or opening). Enter switches; arrows never do.
FOCUS_MODE_KINDS = {EDIT, COMBO}

QUICK_NAV: Dict[str, Tuple[str, Optional[int]]] = {
    "h": (HEADING, None), "k": (LINK, None), "b": (BUTTON, None), "e": (EDIT, None), "f": ("form field", None),
    "c": (COMBO, None), "x": (CHECKBOX, None), "r": (RADIO, None), "l": (LIST, None), "i": (LIST_ITEM, None),
    "g": (GRAPHIC, None), "t": (TABLE, None), "d": (LANDMARK, None),
    **{str(n): (HEADING, n) for n in range(1, 7)},
}

KIND_WORDS = {HEADING: "heading", LINK: "link", BUTTON: "button", EDIT: "edit", COMBO: "combo box",
              CHECKBOX: "checkbox", RADIO: "radio button", LIST: "list", LIST_ITEM: "list item",
              GRAPHIC: "graphic", TABLE: "table", LANDMARK: "landmark", SEPARATOR: "separator", "form field": "form field"}


@dataclass
class BrowseItem:
    kind: str
    name: str = ""
    value: Optional[str] = None
    level: Optional[int] = None
    key: str = ""                 # stable id (UIA runtime id) used to sync with real focus
    states: List[str] = field(default_factory=list)  # "checked", "expanded", "required", "visited", ...
    protected: bool = False
    depth: int = 0
    handle: Any = None            # platform element (not used by the logic here)

    def is_kind(self, kind: str, level: Optional[int] = None) -> bool:
        if kind == "form field":
            return self.kind in FORM_FIELD_KINDS
        if self.kind != kind:
            return False
        return level is None or self.level == level

    def speech(self) -> str:
        """What is spoken for this item: text alone, other items with their role. No comma pauses."""
        name = "Protected" if self.protected else (self.name or "").strip()
        if self.kind == TEXT:
            return name or "blank"
        if self.kind == HEADING:
            parts = [name, f"heading level {self.level}" if self.level else "heading"]
        elif self.kind == GRAPHIC:
            parts = ["graphic", name or "unlabelled"]
        elif self.kind == SEPARATOR:
            return "separator"
        else:
            parts = [name, KIND_WORDS.get(self.kind, "")]
        if self.value and not self.protected and self.value != name:
            parts.append(self.value)
        parts.extend(self.states)
        return " ".join(p for p in parts if p) or KIND_WORDS.get(self.kind, "blank")


class BrowseBuffer:
    def __init__(self, items: Optional[List[BrowseItem]] = None, title: str = "", doc_key: str = "") -> None:
        self.items: List[BrowseItem] = items or []
        self.title = title
        self.doc_key = doc_key
        self.index = 0
        self.built_at = time.monotonic()

    # ------------------------------------------------------------- position
    @property
    def current(self) -> Optional[BrowseItem]:
        return self.items[self.index] if self.items else None

    def index_of_key(self, key: str) -> Optional[int]:
        for i, item in enumerate(self.items):
            if item.key == key:
                return i
        return None

    def sync_to_key(self, key: str) -> bool:
        i = self.index_of_key(key)
        if i is None:
            return False
        self.index = i
        return True

    # ----------------------------------------------------------- movement
    def move(self, step: int) -> Tuple[Optional[BrowseItem], str]:
        if not self.items:
            return None, "Page is empty."
        new = self.index + step
        if new < 0:
            self.index = 0
            return self.current, "Top. " + self.current.speech()
        if new >= len(self.items):
            self.index = len(self.items) - 1
            return None, "Bottom."
        self.index = new
        return self.current, self.current.speech()

    def top(self) -> Tuple[Optional[BrowseItem], str]:
        if not self.items:
            return None, "Page is empty."
        self.index = 0
        return self.current, self.current.speech()

    def bottom(self) -> Tuple[Optional[BrowseItem], str]:
        if not self.items:
            return None, "Page is empty."
        self.index = len(self.items) - 1
        return self.current, self.current.speech()

    def quick_nav(self, letter: str, backwards: bool = False) -> Tuple[Optional[BrowseItem], str]:
        target = QUICK_NAV.get(letter.lower())
        if target is None:
            return None, ""
        kind, level = target
        rng = range(self.index - 1, -1, -1) if backwards else range(self.index + 1, len(self.items))
        for i in rng:
            if self.items[i].is_kind(kind, level):
                self.index = i
                return self.current, self.current.speech()
        word = f"heading level {level}" if level else KIND_WORDS.get(kind, kind)
        return None, f"No {'previous' if backwards else 'next'} {word}."

    def activation_kind(self) -> str:
        """'focus' -> enter focus mode on this item; 'invoke' -> press it; 'none'."""
        item = self.current
        if item is None:
            return "none"
        if item.kind in FOCUS_MODE_KINDS:
            return "focus"
        if item.kind in (LINK, BUTTON, CHECKBOX, RADIO, LIST_ITEM, GRAPHIC, TEXT, HEADING):
            return "invoke"
        return "none"

    def say_all_from_here(self, limit: int = 40) -> List[str]:
        return [it.speech() for it in self.items[self.index:self.index + limit]]


def hint_for(item: BrowseItem) -> str:
    """Tell the user how to use a field without entering it automatically."""
    if item.kind == EDIT:
        return "Press Enter to type."
    if item.kind == COMBO:
        return "Press Enter to choose."
    return ""
