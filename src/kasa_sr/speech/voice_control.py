"""Optional push-to-talk voice control, dictation, and numbered controls overlay."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

from ..core.models import AccessibleNode
from ..core.security import SecurityManager


@dataclass
class NumberedControl:
    index: int
    node: AccessibleNode
    spoken_label: str


class VoiceControlManager:
    """
    Deliberate push-to-talk voice control & numbered controls list.
    Always provides full keyboard equivalents and respects microphone permissions.
    """

    def __init__(self, security: SecurityManager) -> None:
        self.security = security
        self.mic_active = False
        self.push_to_talk_armed = False
        self.numbered_controls: Dict[int, NumberedControl] = {}

    def request_mic_activation(self, deliberate_ptt: bool = True) -> tuple[bool, str]:
        if not self.security.policy.allow_microphone_voice_control:
            return False, "Microphone voice control is disabled by user/enterprise policy. Keyboard equivalents remain active."
        if not deliberate_ptt:
            return False, "Voice commands require deliberate push-to-talk activation."
        self.mic_active = True
        self.push_to_talk_armed = True
        return True, "Push-to-talk microphone active."

    def release_mic(self) -> str:
        self.mic_active = False
        self.push_to_talk_armed = False
        return "Microphone released."

    def build_numbered_controls(self, nodes: List[AccessibleNode]) -> List[NumberedControl]:
        self.numbered_controls.clear()
        result: List[NumberedControl] = []
        for idx, node in enumerate(nodes, start=1):
            label = f"{idx}: {node.to_summary()}"
            nc = NumberedControl(index=idx, node=node, spoken_label=label)
            self.numbered_controls[idx] = nc
            result.append(nc)
        return result

    def execute_numbered_control(self, index: int) -> str:
        nc = self.numbered_controls.get(index)
        if not nc:
            return f"No numbered control at index {index}."
        if not nc.node.is_enabled():
            return f"Control {index} ({nc.node.name}) is disabled."
        return f"Activated control {index}: {nc.node.to_summary()}"
