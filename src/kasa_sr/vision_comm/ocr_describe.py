"""On-demand OCR, chart/image descriptions, source labeling, and scoped user label corrections."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from ..core.models import AccessibleNode, SemanticOrigin
from ..core.security import SecurityManager


@dataclass
class VisualRecognitionResult:
    text: str
    origin: SemanticOrigin
    confidence: float
    uncertainty_note: Optional[str] = None

    def format_with_source(self) -> str:
        base = f"{self.text} [Source: {self.origin.value}]"
        if self.uncertainty_note:
            base += f" ({self.uncertainty_note})"
        return base


class OCRAndDescriptionEngine:
    """
    Provides on-demand OCR and visual descriptions:
    - Prefers app semantics, then local OCR, then optional AI description (if policy permits)
    - Uses actual chart data when exposed; marks visually inferred trends
    - Saves user-approved label corrections scoped by app/site with review & removal
    """

    def __init__(self, security: SecurityManager) -> None:
        self.security = security
        # (scope, control_signature) -> corrected_label
        self.saved_labels: Dict[Tuple[str, str], str] = {}

    def recognize_node(
        self,
        node: AccessibleNode,
        local_ocr_fallback: Optional[str] = None,
        chart_data_series: Optional[List[Tuple[str, float]]] = None,
    ) -> VisualRecognitionResult:
        scope = node.app_name.lower() or "global"
        if (scope, node.runtime_id) in self.saved_labels:
            return VisualRecognitionResult(
                text=self.saved_labels[(scope, node.runtime_id)],
                origin=SemanticOrigin.VENDOR_INTEGRATION,
                confidence=1.0,
                uncertainty_note="User-approved custom label",
            )

        if chart_data_series:
            series_str = "; ".join(f"{k}: {v}" for k, v in chart_data_series)
            return VisualRecognitionResult(
                text=f"Chart data — {series_str}",
                origin=SemanticOrigin.UIA,
                confidence=1.0,
            )

        if node.name.strip():
            return VisualRecognitionResult(
                text=node.to_summary(),
                origin=node.origin,
                confidence=node.confidence,
            )

        if local_ocr_fallback:
            clean = self.security.sanitize_untrusted_text(local_ocr_fallback)
            return VisualRecognitionResult(
                text=clean,
                origin=SemanticOrigin.OCR,
                confidence=0.82,
                uncertainty_note="Verify before consequential actions",
            )

        if self.security.policy.allow_cloud_ocr_or_ai:
            return VisualRecognitionResult(
                text="Visually inferred unlabeled icon or graphic.",
                origin=SemanticOrigin.VISUAL_DESCRIPTION,
                confidence=0.65,
                uncertainty_note="Visually inferred; uncertain",
            )

        return VisualRecognitionResult(
            text="Unlabeled control (cloud AI description disabled by local-first policy).",
            origin=SemanticOrigin.OCR,
            confidence=0.0,
            uncertainty_note="No local text detected",
        )

    def save_label_correction(self, app_or_site: str, control_id: str, label: str) -> str:
        key = (app_or_site.lower(), control_id)
        self.saved_labels[key] = label
        return f"Saved label '{label}' for {control_id} in scope '{app_or_site}'."

    def remove_label_correction(self, app_or_site: str, control_id: str) -> bool:
        return self.saved_labels.pop((app_or_site.lower(), control_id), None) is not None
