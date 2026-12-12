"""One-command Read Paper for overhead camera capture, handwriting/print recognition, and structured review."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional

from ..core.security import SecurityManager


class CameraState(str, Enum):
    IDLE = "idle"
    SETUP_CHECK = "setup_check"
    GUIDING_PLACEMENT = "guiding_placement"
    CAPTURING = "capturing"
    RECOGNIZING = "recognizing"
    READING = "reading"
    CLOSED = "closed"


class CaptureMode(str, Enum):
    SINGLE_PAGE = "single_page"
    MULTIPAGE = "multipage"


@dataclass
class FrameQualityMetrics:
    edges_visible: bool = True
    steady: bool = True
    sharpness_score: float = 0.92
    glare_detected: bool = False
    heavy_shadow: bool = False
    hand_occluding: bool = False
    rotation_deg: float = 0.0
    working_distance_cm: float = 34.0

    def guidance_prompt(self) -> Optional[str]:
        if self.hand_occluding:
            return "Move hand away from page."
        if not self.edges_visible:
            return "Page edge cut off. Slide paper toward tactile corner guide."
        if self.glare_detected:
            return "Glare detected. Angle desk lamp slightly away."
        if self.heavy_shadow:
            return "Shadow across page. Increase overhead lighting."
        if abs(self.rotation_deg) > 12.0:
            direction = "clockwise" if self.rotation_deg < 0 else "counter-clockwise"
            return f"Rotate page slightly {direction}."
        if not self.steady:
            return "Hold page steady."
        if self.sharpness_score < 0.55:
            return "Image blurry. Wait for autofocus or adjust height."
        return None


@dataclass
class RecognizedField:
    field_id: str
    printed_label: str
    handwritten_value: str
    confidence: float
    alternatives: List[str] = field(default_factory=list)
    page_number: int = 1
    is_unreadable: bool = False

    def format_review(self) -> str:
        if self.is_unreadable:
            return f"{self.printed_label}: Unreadable (regional rescan recommended)"
        if self.confidence < 0.75:
            alts = f" (alternatives: {', '.join(self.alternatives)})" if self.alternatives else ""
            return f"{self.printed_label}: {self.handwritten_value} [Uncertain, {int(self.confidence * 100)}%]{alts}"
        return f"{self.printed_label}: {self.handwritten_value}"


@dataclass
class PaperDocument:
    doc_id: str
    pages: Dict[int, List[RecognizedField]] = field(default_factory=dict)
    source_type: str = "Overhead Camera Capture (Local OCR)"

    def search(self, query: str) -> List[RecognizedField]:
        q = query.lower()
        hits: List[RecognizedField] = []
        for fields in self.pages.values():
            for f in fields:
                if q in f.printed_label.lower() or q in f.handwritten_value.lower():
                    hits.append(f)
        return hits


class ReadPaperSession:
    """
    One-command Read Paper state machine supporting setup check, tactile corner guide,
    single/multipage auto-capture, local print+handwriting recognition, uncertainty flagging,
    and regional rescan.
    """

    TACTILE_GUIDE_INSTRUCTIONS = (
        "Place the bottom-left corner of the page flush against the tactile L-shaped corner guide "
        "centered 32 to 38 cm below the overhead camera lens."
    )

    def __init__(self, security: SecurityManager, mode: CaptureMode = CaptureMode.SINGLE_PAGE) -> None:
        self.security = security
        self.mode = mode
        self.state: CameraState = CameraState.IDLE
        self.current_page: int = 0
        self.captured_hashes: set[str] = set()
        self.document = PaperDocument(doc_id="paper-session-1")

    def start_one_command(self) -> str:
        if not self.security.policy.allow_camera_read_paper:
            return "Camera access for Read Paper is disabled by enterprise/user policy."
        self.state = CameraState.GUIDING_PLACEMENT
        return f"Read Paper camera open ({self.mode.value}). {self.TACTILE_GUIDE_INSTRUCTIONS}"

    def run_setup_check(self, metrics: FrameQualityMetrics) -> str:
        self.state = CameraState.SETUP_CHECK
        issue = metrics.guidance_prompt()
        if issue:
            return f"Setup check: {issue}"
        return (
            f"Setup check passed: distance {metrics.working_distance_cm:.0f} cm, "
            f"sharpness {int(metrics.sharpness_score * 100)}%, all 4 page edges visible."
        )

    def process_frame(
        self,
        metrics: FrameQualityMetrics,
        page_hash: str,
        recognized_fields: List[RecognizedField],
    ) -> str:
        guidance = metrics.guidance_prompt()
        if guidance:
            self.state = CameraState.GUIDING_PLACEMENT
            return guidance

        if page_hash in self.captured_hashes:
            return "Duplicate page detected; waiting for next page or finish command."

        self.state = CameraState.CAPTURING
        self.captured_hashes.add(page_hash)
        self.current_page += 1
        self.state = CameraState.RECOGNIZING
        for f in recognized_fields:
            f.page_number = self.current_page
        self.document.pages[self.current_page] = recognized_fields

        if self.mode == CaptureMode.SINGLE_PAGE:
            self.state = CameraState.CLOSED
            return f"Captured page {self.current_page}. Camera closed. Starting reading."
        self.state = CameraState.READING
        return f"Captured page {self.current_page}. Ready for next page or finish."

    def regional_rescan(self, field_id: str, updated_value: str, updated_confidence: float) -> Optional[RecognizedField]:
        for fields in self.document.pages.values():
            for f in fields:
                if f.field_id == field_id:
                    f.handwritten_value = updated_value
                    f.confidence = updated_confidence
                    f.is_unreadable = updated_confidence < 0.35
                    return f
        return None

    def cancel_or_finish(self) -> str:
        self.state = CameraState.CLOSED
        return f"Camera closed. {self.current_page} page(s) available in structured reader."

    def delete_captures(self) -> str:
        self.document.pages.clear()
        self.captured_hashes.clear()
        self.current_page = 0
        return "All Read Paper captures deleted from local session."
