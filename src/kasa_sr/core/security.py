"""Security, privacy, enterprise policy, protected input redaction, and safe diagnostics."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class EnterprisePolicy:
    """Enterprise & user privacy configuration — local by default."""
    allow_camera_read_paper: bool = True
    allow_microphone_voice_control: bool = False
    allow_cloud_ocr_or_ai: bool = False
    allow_cloud_tts: bool = False
    retain_paper_captures_days: int = 0  # 0 = delete immediately after session unless user exports
    retain_speech_history_items: int = 200
    log_readable_user_content: bool = False  # Never store readable user content unless expressly authorized
    isolated_third_party_integrations: bool = True


@dataclass
class DiagnosticEntry:
    timestamp: str
    component: str
    event: str
    duration_ms: float
    status: str
    detail: str = ""


class SecurityManager:
    """Enforces untrusted text separation, protected input masking, Private Mode, and safe diagnostics."""

    _SENSITIVE_PATTERNS = [
        re.compile(r"(password|passwd|pin|secret|token|otp|cvv)\s*[:=]\s*\S+", re.IGNORECASE),
        re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}[-\s]?\d{4}\b"),
    ]

    def __init__(self, policy: Optional[EnterprisePolicy] = None, safe_mode: bool = False) -> None:
        self.policy = policy or EnterprisePolicy()
        self.safe_mode = safe_mode
        self.private_mode = False
        self.diagnostics: List[DiagnosticEntry] = []

    def toggle_private_mode(self) -> bool:
        self.private_mode = not self.private_mode
        return self.private_mode

    def should_suppress_input_echo(self, is_password_field: bool = False) -> bool:
        return self.private_mode or is_password_field

    def mask_protected_text(self, text: str, is_password_field: bool = False) -> str:
        if self.should_suppress_input_echo(is_password_field):
            return "[Protected input suppressed]"
        return text

    def sanitize_untrusted_text(self, raw_text: str) -> str:
        """
        Treat text from webpages, documents, terminals, chats, and AI services as untrusted data.
        Strip control/escape sequences that could spoof speech commands or inject terminal escapes.
        """
        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw_text)
        return cleaned

    def log_diagnostic(
        self,
        component: str,
        event: str,
        duration_ms: float,
        status: str,
        detail: str = "",
    ) -> None:
        safe_detail = detail
        if not self.policy.log_readable_user_content:
            for pat in self._SENSITIVE_PATTERNS:
                safe_detail = pat.sub("[REDACTED]", safe_detail)
            if len(safe_detail) > 120:
                safe_detail = safe_detail[:117] + "..."
        self.diagnostics.append(
            DiagnosticEntry(
                timestamp=datetime.now(timezone.utc).isoformat(),
                component=component,
                event=event,
                duration_ms=round(duration_ms, 2),
                status=status,
                detail=safe_detail,
            )
        )
        if len(self.diagnostics) > 500:
            self.diagnostics.pop(0)

    def get_startup_mode_report(self) -> Dict[str, Any]:
        return {
            "safe_mode": self.safe_mode,
            "third_party_integrations_loaded": not self.safe_mode,
            "local_only_default": not (self.policy.allow_cloud_ocr_or_ai or self.policy.allow_cloud_tts),
            "private_mode": self.private_mode,
        }
