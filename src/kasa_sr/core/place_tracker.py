"""Distinct cursor management, place preservation, WhereAmI, WhatChanged, and ReturnToLastPlace."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from .models import AccessibleNode, CursorKind


@dataclass
class PlaceAnchor:
    app_name: str
    window_title: str
    runtime_id: str
    node_name: str
    role_value: str
    dialog_title: Optional[str] = None
    caret_offset: int = 0
    caret_line: int = 1
    caret_column: int = 1
    url_or_context: Optional[str] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class PlaceTracker:
    """Maintains distinct cursors and supports verified place recovery across switches/restarts."""

    def __init__(self) -> None:
        self.cursors: Dict[CursorKind, Optional[AccessibleNode]] = {
            kind: None for kind in CursorKind
        }
        self.caret_offsets: Dict[str, int] = {}
        self.history: List[PlaceAnchor] = []
        self.last_snapshot: Optional[PlaceAnchor] = None
        self.recent_changes: List[str] = []
        self._max_history = 50

    def set_cursor(self, kind: CursorKind, node: Optional[AccessibleNode], record_history: bool = True) -> None:
        previous = self.cursors.get(kind)
        self.cursors[kind] = node
        if node is None:
            return
        if kind == CursorKind.FOCUS and record_history:
            if previous is None or previous.runtime_id != node.runtime_id or previous.app_name != node.app_name:
                anchor = self._make_anchor(node)
                self.history.append(anchor)
                if len(self.history) > self._max_history:
                    self.history.pop(0)
                if previous and previous.window_title != node.window_title:
                    self.recent_changes.append(
                        f"Window changed from '{previous.window_title}' to '{node.window_title}'"
                    )
                elif previous and previous.dialog_title != node.dialog_title:
                    if node.dialog_title:
                        self.recent_changes.append(f"Dialog opened: {node.dialog_title}")
                    elif previous.dialog_title:
                        self.recent_changes.append(f"Dialog closed: {previous.dialog_title}")
                self.recent_changes = self.recent_changes[-20:]

    def get_cursor(self, kind: CursorKind) -> Optional[AccessibleNode]:
        return self.cursors.get(kind)

    def synchronize(self, source: CursorKind, targets: List[CursorKind]) -> Optional[AccessibleNode]:
        """Deliberately synchronize target cursors to match source cursor."""
        node = self.cursors.get(source)
        if node is None:
            return None
        for target in targets:
            self.cursors[target] = node
        return node

    def record_change(self, description: str) -> None:
        self.recent_changes.append(description)
        if len(self.recent_changes) > 20:
            self.recent_changes.pop(0)

    def where_am_i(self) -> str:
        node = self.cursors.get(CursorKind.FOCUS) or self.cursors.get(CursorKind.OBJECT_NAV)
        if node is None:
            return "No active window or control is currently focused."
        parts = [f"Application: {node.app_name or 'Unknown'}"]
        if node.window_title:
            parts.append(f"Window: {node.window_title}")
        if node.dialog_title:
            parts.append(f"Dialog: {node.dialog_title}")
        parts.append(f"Control: {node.to_summary()}")
        if node.text_range:
            parts.append(f"Line {node.text_range.line}, column {node.text_range.column}")
        return ". ".join(parts) + "."

    def what_changed(self) -> str:
        if not self.recent_changes:
            return "No recent UI or state changes recorded."
        return "Recent changes: " + "; ".join(self.recent_changes[-3:]) + "."

    def return_to_last_place(
        self,
        verifier: Optional[Callable[[PlaceAnchor], Optional[AccessibleNode]]] = None,
    ) -> str:
        """Return to the previous verified place, or report disappearance and offer nearby node."""
        if len(self.history) < 2:
            return "No previous place is available to return to."
        target_anchor = self.history[-2]
        if verifier is None:
            return (
                f"Last place recorded: {target_anchor.node_name} ({target_anchor.role_value}) "
                f"in {target_anchor.app_name} — verification callback unavailable."
            )
        verified_node = verifier(target_anchor)
        if verified_node is not None:
            if verified_node.runtime_id == target_anchor.runtime_id:
                self.set_cursor(CursorKind.FOCUS, verified_node, record_history=False)
                return f"Returned to {verified_node.to_summary()} in {verified_node.app_name}."
            self.set_cursor(CursorKind.FOCUS, verified_node, record_history=False)
            return (
                f"Original control '{target_anchor.node_name}' disappeared. "
                f"Moved to verified nearby location: {verified_node.to_summary()}."
            )
        return (
            f"Original control '{target_anchor.node_name}' in {target_anchor.app_name} "
            f"disappeared and no nearby verified control was found."
        )

    def save_context_anchor(self, context_key: str, node: AccessibleNode) -> PlaceAnchor:
        anchor = self._make_anchor(node, context_key=context_key)
        self.last_snapshot = anchor
        self.caret_offsets[context_key] = anchor.caret_offset
        return anchor

    def _make_anchor(self, node: AccessibleNode, context_key: Optional[str] = None) -> PlaceAnchor:
        return PlaceAnchor(
            app_name=node.app_name,
            window_title=node.window_title,
            runtime_id=node.runtime_id,
            node_name="[Protected]" if node.is_protected else node.name,
            role_value=node.role.value,
            dialog_title=node.dialog_title,
            caret_offset=node.text_range.start if node.text_range else 0,
            caret_line=node.text_range.line if node.text_range else 1,
            caret_column=node.text_range.column if node.text_range else 1,
            url_or_context=context_key,
        )
