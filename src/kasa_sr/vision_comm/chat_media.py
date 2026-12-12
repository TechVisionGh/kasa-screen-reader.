"""Chat Media Access for WhatsApp Desktop/Web and collaboration tools."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Deque, Dict, List, Optional

from ..core.security import SecurityManager


class ChatMediaType(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    VOICE_NOTE = "voice note"
    STICKER = "sticker"
    GIF = "gif"
    EMOJI = "emoji"
    DOCUMENT = "document"


class AppVisibilityState(str, Enum):
    ACTIVE_FOCUSED = "active_focused"
    UNFOCUSED = "unfocused"
    MINIMIZED = "minimized"
    CLOSED = "closed"
    SIGNED_OUT = "signed_out"


@dataclass
class ChatMessage:
    message_id: str
    conversation_name: str
    is_group: bool
    sender: str
    media_type: ChatMediaType
    text: str = ""
    duration_s: Optional[int] = None
    event_source: str = "Windows UIA"
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def format_announcement(self) -> str:
        prefix = f"{self.conversation_name}, {self.sender}" if self.is_group else self.sender
        if self.media_type == ChatMediaType.TEXT:
            return f"{prefix}: {self.text}"
        if self.media_type == ChatMediaType.VOICE_NOTE:
            dur = f", {self.duration_s} seconds" if self.duration_s is not None else ""
            return f"{prefix} sent a voice note{dur}"
        return f"{prefix} sent a {self.media_type.value}: {self.text}".rstrip(": ")


class ChatMediaMonitor:
    """
    Implements WhatsApp Desktop / Web and collaboration chat access:
    - Announces incoming messages in active chat while user types without losing caret/draft
    - Opt-in background monitoring with accurate coverage disclosure
    - Tracks distinct unread items without duplicates & preserves sequence
    - Coalesces rapid typing indicators without masking distinct messages
    """

    def __init__(self, security: SecurityManager, app_name: str = "WhatsApp Desktop") -> None:
        self.security = security
        self.app_name = app_name
        self.background_monitoring_opt_in: bool = False
        self.private_listening: bool = False
        self.muted_conversations: set[str] = set()
        self.seen_message_ids: set[str] = set()
        self.unread_queue: Deque[ChatMessage] = deque(maxlen=300)
        self.active_conversation: Optional[str] = None
        self.visibility: AppVisibilityState = AppVisibilityState.ACTIVE_FOCUSED
        self.notifications_enabled: bool = True
        self._typing_state: Dict[str, str] = {}

    def get_coverage_status(self) -> str:
        if self.visibility == AppVisibilityState.CLOSED:
            return f"{self.app_name} is closed: no Windows UIA or app-integration events available."
        if self.visibility == AppVisibilityState.SIGNED_OUT:
            return f"{self.app_name} is signed out: sign in required before messages can be monitored."
        if not self.notifications_enabled and self.visibility in (AppVisibilityState.MINIMIZED, AppVisibilityState.UNFOCUSED):
            return f"{self.app_name} is {self.visibility.value} with Windows notifications disabled: background messages will not arrive until focused or notifications are enabled."
        if self.visibility == AppVisibilityState.ACTIVE_FOCUSED:
            return f"{self.app_name} active: monitoring live chat via Windows UIA."
        return f"{self.app_name} {self.visibility.value}: background monitoring {'enabled (Windows toast/app integration)' if self.background_monitoring_opt_in else 'paused (opt-in disabled)'}."

    def receive_typing_indicator(self, conversation: str, sender: str) -> Optional[str]:
        """Coalesce rapid typing indicators per conversation without masking real messages."""
        prev = self._typing_state.get(conversation)
        if prev == sender:
            return None
        self._typing_state[conversation] = sender
        return f"{sender} is typing in {conversation}"

    def receive_message(self, msg: ChatMessage) -> Optional[str]:
        if msg.message_id in self.seen_message_ids:
            return None
        self.seen_message_ids.add(msg.message_id)
        self._typing_state.pop(msg.conversation_name, None)

        msg.text = self.security.sanitize_untrusted_text(msg.text)
        self.unread_queue.append(msg)

        if msg.conversation_name in self.muted_conversations:
            return None
        if self.visibility != AppVisibilityState.ACTIVE_FOCUSED and not self.background_monitoring_opt_in:
            return None
        if self.private_listening:
            return f"New message in {msg.conversation_name} (private listening: content held for review)"
        return msg.format_announcement()

    def review_missed_messages(self, query: str = "") -> List[ChatMessage]:
        if not query.strip():
            return list(self.unread_queue)
        q = query.lower()
        return [
            m for m in self.unread_queue
            if q in m.conversation_name.lower() or q in m.sender.lower() or q in m.text.lower()
        ]
