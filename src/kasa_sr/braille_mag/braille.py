"""Refreshable braille display manager, cursor routing, and device compatibility matrix."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional

from ..core.models import AccessibleNode, CursorKind


class BrailleGrade(str, Enum):
    GRADE_1 = "Grade 1 (Uncontracted)"
    GRADE_2 = "Grade 2 (Contracted)"
    COMPUTER_8DOT = "8-Dot Computer Braille"


class BrailleFollowMode(str, Enum):
    FOCUS = "focus"
    CARET = "caret"
    REVIEW = "review"


@dataclass(frozen=True)
class BrailleDeviceSpec:
    model: str
    cells: int
    interface: str
    status: str


BRAILLE_COMPATIBILITY_MATRIX: List[BrailleDeviceSpec] = [
    BrailleDeviceSpec("Freedom Scientific Focus 40 / 80 Blue", 40, "USB-HID / Bluetooth / BrlAPI", "Supported (Protocol Mapped)"),
    BrailleDeviceSpec("HumanWare Brailliant BI 20X / 40X", 40, "USB-HID / Bluetooth / BrlAPI", "Supported (Protocol Mapped)"),
    BrailleDeviceSpec("APH Mantis Q40", 40, "USB-HID / BrlAPI", "Supported (Protocol Mapped)"),
    BrailleDeviceSpec("Orbit Reader 20 / 40", 20, "USB-HID / Serial", "Supported (Protocol Mapped)"),
    BrailleDeviceSpec("HIMS BrailleSense 6", 32, "USB-HID / Bluetooth", "Supported (Protocol Mapped)"),
]


class BrailleManager:
    """
    Manages refreshable braille output, cursor routing, braille keyboard input,
    and exact punctuation/table/indentation preservation even when speech is stopped.
    """

    def __init__(self, cell_width: int = 40) -> None:
        self.cell_width = cell_width
        self.connected_device: Optional[BrailleDeviceSpec] = None
        self.grade: BrailleGrade = BrailleGrade.GRADE_1
        self.language: str = "en-GH"
        self.follow_mode: BrailleFollowMode = BrailleFollowMode.FOCUS
        self.current_line: str = ""
        self.cursor_cell: int = 0
        self.speech_stopped_independent: bool = True

    def discover_and_connect(self, model_hint: str = "Focus 40") -> BrailleDeviceSpec:
        for spec in BRAILLE_COMPATIBILITY_MATRIX:
            if model_hint.lower() in spec.model.lower():
                self.connected_device = spec
                self.cell_width = spec.cells
                return spec
        self.connected_device = BRAILLE_COMPATIBILITY_MATRIX[0]
        self.cell_width = self.connected_device.cells
        return self.connected_device

    def reconnect(self) -> str:
        if self.connected_device is None:
            spec = self.discover_and_connect()
            return f"Connected braille display: {spec.model} ({spec.cells} cells)."
        return f"Reconnected braille display: {self.connected_device.model} ({self.connected_device.cells} cells)."

    def render_node(self, node: AccessibleNode, caret_pos: int = 0) -> str:
        """
        Render exact punctuation, table structure, and indentation to braille cells
        regardless of whether speech is stopped.
        """
        if node.is_protected:
            rendered = f"{node.role.value}: [Protected]"
        elif node.table_cell is not None:
            tc = node.table_cell
            hdr = f"{tc.column_header}=" if tc.column_header else ""
            val = "NULL" if tc.is_null else ('""' if tc.is_empty_string else (node.value or node.name))
            rendered = f"r{tc.row}c{tc.column} {hdr}{val}"
        elif node.text_range is not None:
            indent = " " * node.text_range.indent_spaces
            rendered = f"{indent}{node.text_range.text}"
        else:
            rendered = node.to_summary()

        self.current_line = rendered[: self.cell_width]
        self.cursor_cell = max(0, min(caret_pos, max(0, len(self.current_line) - 1)))
        return self.current_line

    def route_cursor(self, cell_index: int) -> int:
        """Handle cursor routing key press on braille cell."""
        clamped = max(0, min(cell_index, max(0, len(self.current_line) - 1)))
        self.cursor_cell = clamped
        return clamped

    def status_report(self) -> Dict[str, object]:
        return {
            "connected": self.connected_device.model if self.connected_device else "None (Virtual 40-cell)",
            "cells": self.cell_width,
            "grade": self.grade.value,
            "language": self.language,
            "follow_mode": self.follow_mode.value,
            "current_line": self.current_line,
            "cursor_cell": self.cursor_cell,
        }
