"""Desktop & web reading, browse/focus modes, quick nav, virtualized tables, and duplicate suppression."""

from __future__ import annotations

import re
from enum import Enum
from typing import Dict, List, Optional, Tuple

from ..core.models import AccessibleNode, CursorKind, Role, State
from ..core.place_tracker import PlaceTracker


class NavigationMode(str, Enum):
    BROWSE = "browse"
    FOCUS = "focus"


class NavigationUnit(str, Enum):
    CHARACTER = "character"
    WORD = "word"
    LINE = "line"
    SENTENCE = "sentence"
    PARAGRAPH = "paragraph"
    HEADING = "heading"
    SECTION = "section"
    PAGE = "page"
    OBJECT = "object"


class DocumentNavigator:
    """
    Provides browse/focus mode navigation, quick-nav keys, element lists,
    table cell+header navigation (including virtualized SPA tables),
    and semantic deduplication of overlapping announcements.
    """

    def __init__(self, place_tracker: PlaceTracker) -> None:
        self.place_tracker = place_tracker
        self.mode: NavigationMode = NavigationMode.BROWSE
        self.nodes: List[AccessibleNode] = []
        self.cursor_index: int = 0
        self.virtual_table_cache: Dict[Tuple[int, int], AccessibleNode] = {}

    def load_tree(self, nodes: List[AccessibleNode]) -> None:
        self.nodes = list(nodes)
        self.cursor_index = 0
        self.virtual_table_cache.clear()
        for n in self.nodes:
            if n.table_cell is not None:
                self.virtual_table_cache[(n.table_cell.row, n.table_cell.column)] = n
        if self.nodes:
            self.place_tracker.set_cursor(CursorKind.BROWSE, self.nodes[0], record_history=False)

    def toggle_mode(self) -> NavigationMode:
        self.mode = NavigationMode.FOCUS if self.mode == NavigationMode.BROWSE else NavigationMode.BROWSE
        return self.mode

    def auto_switch_for_node(self, node: AccessibleNode) -> NavigationMode:
        if node.role in (Role.EDIT, Role.PASSWORD_EDIT, Role.COMBOBOX, Role.TERMINAL) and node.is_enabled():
            self.mode = NavigationMode.FOCUS
        elif node.role in (Role.DOCUMENT, Role.HEADING, Role.LINK, Role.TEXT):
            self.mode = NavigationMode.BROWSE
        return self.mode

    def quick_nav(self, target_role: Role, forward: bool = True) -> Optional[AccessibleNode]:
        if not self.nodes:
            return None
        indices = (
            range(self.cursor_index + 1, len(self.nodes))
            if forward
            else range(self.cursor_index - 1, -1, -1)
        )
        for idx in indices:
            if self.nodes[idx].role == target_role:
                self.cursor_index = idx
                node = self.nodes[idx]
                self.place_tracker.set_cursor(CursorKind.BROWSE, node, record_history=False)
                return node
        return None

    def list_elements(self, role_filter: Optional[Role] = None) -> List[AccessibleNode]:
        if role_filter is None:
            return list(self.nodes)
        return [n for n in self.nodes if n.role == role_filter]

    def navigate_table_cell(self, row: int, col: int) -> Optional[str]:
        cell = self.virtual_table_cache.get((row, col))
        if cell is None:
            return None
        self.place_tracker.set_cursor(CursorKind.BROWSE, cell, record_history=False)
        return self.format_announcement(cell)

    def move_table(self, d_row: int, d_col: int) -> Optional[str]:
        current = self.place_tracker.get_cursor(CursorKind.BROWSE)
        if not current or not current.table_cell:
            return None
        return self.navigate_table_cell(current.table_cell.row + d_row, current.table_cell.column + d_col)

    def read_unit(self, text: str, unit: NavigationUnit, index: int = 0) -> str:
        if not text:
            return ""
        if unit == NavigationUnit.CHARACTER:
            return text[index] if 0 <= index < len(text) else ""
        if unit == NavigationUnit.WORD:
            words = re.findall(r"\S+", text)
            return words[index] if 0 <= index < len(words) else ""
        if unit == NavigationUnit.LINE:
            lines = text.splitlines()
            return lines[index] if 0 <= index < len(lines) else ""
        if unit == NavigationUnit.SENTENCE:
            sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
            return sents[index] if 0 <= index < len(sents) else ""
        if unit == NavigationUnit.PARAGRAPH:
            paras = [p.strip() for p in text.split("\n\n") if p.strip()]
            return paras[index] if 0 <= index < len(paras) else ""
        return text

    @staticmethod
    def format_announcement(node: AccessibleNode) -> str:
        """
        Deduplicate redundant semantics (e.g., name == value or repeated role words in name)
        while preserving meaningful names, roles, and states.
        """
        summary = node.to_summary(include_origin=True)
        # Remove exact adjacent duplicate phrases caused by overlapping UIA/ARIA labels
        tokens = [t.strip() for t in summary.split(",")]
        deduped: List[str] = []
        for tok in tokens:
            if not deduped or tok.lower() != deduped[-1].lower():
                deduped.append(tok)
        return ", ".join(deduped)
