"""Low-vision magnification, pinned stable regions, view sync, and screen curtain."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Optional, Tuple

from ..core.models import AccessibleNode, Bounds, CursorKind
from ..core.place_tracker import PlaceTracker


class MagnifierMode(str, Enum):
    FULL_SCREEN = "full_screen"
    LENS = "lens"
    DOCKED = "docked"


@dataclass
class MagnifierProfile:
    zoom_level: float = 2.0
    mode: MagnifierMode = MagnifierMode.FULL_SCREEN
    high_contrast: bool = False
    invert_colors: bool = False
    caret_highlight: bool = True
    focus_highlight: bool = True
    pointer_scale: float = 1.5
    follow_target: CursorKind = CursorKind.FOCUS


class MagnifierManager:
    """
    Controls full-screen/lens/docked magnification, pinned regions (e.g. Excel formula bar),
    multi-monitor tracking, per-app profiles, Screen Curtain, and View+Braille+Speech sync.
    """

    def __init__(self, place_tracker: PlaceTracker) -> None:
        self.place_tracker = place_tracker
        self.default_profile = MagnifierProfile()
        self.per_app_profiles: Dict[str, MagnifierProfile] = {}
        self.pinned_region: Optional[Tuple[str, Bounds]] = None
        self.viewport_center: Tuple[int, int] = (0, 0)
        self.screen_curtain_active: bool = False
        self.active_monitor_id: int = 1

    def get_profile(self, app_name: str = "") -> MagnifierProfile:
        return self.per_app_profiles.get(app_name.lower(), self.default_profile)

    def set_app_profile(self, app_name: str, profile: MagnifierProfile) -> None:
        self.per_app_profiles[app_name.lower()] = profile

    def pin_region(self, label: str, bounds: Bounds) -> str:
        self.pinned_region = (label, bounds)
        return f"Pinned stable region '{label}' at ({bounds.left}, {bounds.top}, {bounds.width}x{bounds.height})."

    def unpin_region(self) -> str:
        self.pinned_region = None
        return "Unpinned region."

    def track_node(self, node: AccessibleNode) -> Tuple[int, int]:
        if node.bounds is not None:
            self.viewport_center = node.bounds.center
        return self.viewport_center

    def sync_view_braille_speech(self) -> str:
        """Single command to bring speech, braille, and visual magnifier view to the same place."""
        node = self.place_tracker.get_cursor(CursorKind.FOCUS) or self.place_tracker.get_cursor(CursorKind.BROWSE)
        if node is None:
            return "No active control to synchronize."
        self.place_tracker.synchronize(
            CursorKind.FOCUS if self.place_tracker.get_cursor(CursorKind.FOCUS) else CursorKind.BROWSE,
            [CursorKind.BRAILLE_REVIEW, CursorKind.OBJECT_NAV, CursorKind.MOUSE],
        )
        pos = self.track_node(node)
        return f"Synchronized speech, braille, and magnifier to {node.to_summary()} at viewport {pos}."

    def toggle_screen_curtain(self) -> str:
        self.screen_curtain_active = not self.screen_curtain_active
        if self.screen_curtain_active:
            return "Screen curtain on. Display darkened for privacy. Press Kasa+Alt+C to restore display."
        return "Screen curtain off. Visual display restored."

    def restore_display(self) -> str:
        self.screen_curtain_active = False
        return "Visual display restored."
