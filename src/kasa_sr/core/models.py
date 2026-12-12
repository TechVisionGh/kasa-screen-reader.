"""Normalized accessibility data models preserving semantic origin."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, Flag, auto
from typing import Any, Dict, List, Optional, Tuple


class SemanticOrigin(str, Enum):
    """Origin of an accessibility property or content reading."""
    UIA = "Windows UI Automation"
    MSAA = "Microsoft Active Accessibility (MSAA)"
    IA2 = "IAccessible2"
    VENDOR_INTEGRATION = "Employer/Vendor Approved Integration"
    OCR = "Local OCR"
    VISUAL_DESCRIPTION = "Generated Visual Description"
    SHELL_INTEGRATION = "Shell/ConPTY Integration"


SUMMARY_SEPARATOR = ", "  # set from settings.speech_gaps by the runtime


class Role(str, Enum):
    APPLICATION = "application"
    WINDOW = "window"
    DIALOG = "dialog"
    BUTTON = "button"
    LINK = "link"
    EDIT = "edit"
    PASSWORD_EDIT = "password"
    CHECKBOX = "checkbox"
    RADIO = "radio"
    COMBOBOX = "combobox"
    LIST = "list"
    LIST_ITEM = "list item"
    TREE = "tree view"
    TREE_ITEM = "tree item"
    TAB = "tab"
    TAB_LIST = "tab list"
    MENU = "menu"
    MENU_ITEM = "menu item"
    TABLE = "table"
    ROW = "row"
    CELL = "cell"
    HEADER = "column header"
    ROW_HEADER = "row header"
    HEADING = "heading"
    LANDMARK = "landmark"
    REGION = "region"
    FRAME = "frame"
    DOCUMENT = "document"
    TEXT = "text"
    SLIDER = "slider"
    PROGRESS = "progress bar"
    ALERT = "alert"
    STATUS = "status"
    TERMINAL = "terminal"
    IMAGE = "image"
    CHART = "chart"
    UNKNOWN = "unknown"


class State(Flag):
    NONE = 0
    FOCUSED = auto()
    DISABLED = auto()
    SELECTED = auto()
    CHECKED = auto()
    MIXED = auto()
    EXPANDED = auto()
    COLLAPSED = auto()
    REQUIRED = auto()
    INVALID = auto()
    READONLY = auto()
    PASSWORD = auto()
    OFFSCREEN = auto()
    MODAL = auto()
    BUSY = auto()


class CursorKind(str, Enum):
    FOCUS = "keyboard_focus"
    CARET = "text_caret"
    BROWSE = "browse_cursor"
    OBJECT_NAV = "object_navigator"
    MOUSE = "mouse_position"
    BRAILLE_REVIEW = "braille_review"


@dataclass(frozen=True)
class Bounds:
    left: int
    top: int
    width: int
    height: int

    @property
    def center(self) -> Tuple[int, int]:
        return (self.left + self.width // 2, self.top + self.height // 2)

    def contains(self, x: int, y: int) -> bool:
        return (
            self.left <= x < self.left + self.width
            and self.top <= y < self.top + self.height
        )


@dataclass
class TextRange:
    text: str
    start: int = 0
    end: int = 0
    line: int = 1
    column: int = 1
    font_name: Optional[str] = None
    font_size_pt: Optional[float] = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    indent_spaces: int = 0
    color_fg: Optional[str] = None
    color_bg: Optional[str] = None


@dataclass
class TableCellInfo:
    row: int
    column: int
    row_span: int = 1
    col_span: int = 1
    column_header: Optional[str] = None
    row_header: Optional[str] = None
    is_null: bool = False
    is_empty_string: bool = False


@dataclass
class AccessibleNode:
    """Normalized representation of a UI element across UIA, MSAA, IA2, and integrations."""
    runtime_id: str
    name: str
    role: Role
    app_name: str = ""
    window_title: str = ""
    dialog_title: Optional[str] = None
    value: Optional[str] = None
    description: Optional[str] = None
    states: State = State.NONE
    bounds: Optional[Bounds] = None
    text_range: Optional[TextRange] = None
    table_cell: Optional[TableCellInfo] = None
    heading_level: Optional[int] = None
    landmark_type: Optional[str] = None
    position_in_set: Optional[int] = None
    set_size: Optional[int] = None
    actions: List[str] = field(default_factory=list)
    relationships: Dict[str, List[str]] = field(default_factory=dict)
    parent_id: Optional[str] = None
    children_ids: List[str] = field(default_factory=list)
    origin: SemanticOrigin = SemanticOrigin.UIA
    property_origins: Dict[str, SemanticOrigin] = field(default_factory=dict)
    validation_message: Optional[str] = None
    is_protected: bool = False
    confidence: float = 1.0  # 1.0 for native semantics; <1.0 for OCR/visual inference
    shortcut: Optional[str] = None        # accelerator (Ctrl+S) or access key (Alt+F)
    tree_level: Optional[int] = None      # depth in a tree view (level 1 = top)
    item_status: Optional[str] = None     # e.g. "Busy", "Unread", "3 new messages"
    localized_role: Optional[str] = None  # the app's own role word, used when Kasa doesn't know the role
    class_name: str = ""
    framework_id: str = ""
    automation_id: str = ""

    def label_key(self) -> str:
        """Stable identity for a user-approved label (survives restarts better than runtime ids)."""
        if self.automation_id:
            return f"{self.role.value}|{self.class_name}|{self.automation_id}"
        pos = f"{self.position_in_set}/{self.set_size}" if self.position_in_set else ""
        return f"{self.role.value}|{self.class_name}|{self.window_title}|{pos}"

    def is_enabled(self) -> bool:
        return not (self.states & State.DISABLED)

    def get_property_origin(self, prop_name: str) -> SemanticOrigin:
        return self.property_origins.get(prop_name, self.origin)

    def describe_states(self) -> List[str]:
        labels: List[str] = []
        if self.states & State.DISABLED:
            labels.append("disabled")
        if self.states & State.SELECTED:
            labels.append("selected")
        if self.states & State.CHECKED:
            labels.append("checked")
        elif self.states & State.MIXED:
            labels.append("partially checked")
        elif self.role == Role.CHECKBOX:
            labels.append("not checked")
        if self.states & State.EXPANDED:
            labels.append("expanded")
        elif self.states & State.COLLAPSED:
            labels.append("collapsed")
        if self.states & State.REQUIRED:
            labels.append("required")
        if self.states & State.INVALID:
            labels.append("invalid")
        if self.states & State.READONLY:
            labels.append("read-only")
        if self.states & State.PASSWORD or self.is_protected:
            labels.append("protected input")
        if self.states & State.MODAL:
            labels.append("modal")
        return labels

    def to_summary(self, include_origin: bool = False) -> str:
        parts: List[str] = []
        display_name = "[Protected]" if (self.is_protected or self.states & State.PASSWORD) else self.name
        if display_name:
            parts.append(display_name)
        if self.role == Role.HEADING and self.heading_level:
            parts.append(f"heading level {self.heading_level}")
        elif self.role == Role.UNKNOWN and self.localized_role:
            parts.append(self.localized_role)
        elif self.role not in (Role.UNKNOWN, Role.TEXT):
            parts.append(self.role.value)
        if self.value is not None and not (self.is_protected or self.states & State.PASSWORD):
            if self.value != display_name and self.value != "":
                parts.append(str(self.value))
        state_strs = self.describe_states()
        if state_strs:
            parts.append(" ".join(state_strs))
        if self.position_in_set and self.set_size:
            parts.append(f"{self.position_in_set} of {self.set_size}")
        if self.tree_level and self.role == Role.TREE_ITEM:
            parts.append(f"level {self.tree_level}")
        if self.item_status:
            parts.append(self.item_status)
        if self.table_cell:
            tc = self.table_cell
            cell_pos = f"row {tc.row} column {tc.column}"
            if tc.column_header:
                cell_pos = f"{tc.column_header} {cell_pos}"
            parts.append(cell_pos)
        if self.validation_message:
            parts.append(f"validation: {self.validation_message}")
        if self.shortcut and not (self.is_protected or self.states & State.PASSWORD):
            parts.append(self.shortcut)
        if include_origin and self.origin in (SemanticOrigin.OCR, SemanticOrigin.VISUAL_DESCRIPTION):
            parts.append(f"(source: {self.origin.value})")
        # A short pause between the name and the rest, like NVDA ("Recycle Bin, list item, 1 of 5"), so the
        # name stands apart from the information. SUMMARY_SEPARATOR = " " gives the old run-together speech.
        return SUMMARY_SEPARATOR.join(p for p in parts if p)
