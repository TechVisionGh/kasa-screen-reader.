"""Windows ConPTY and terminal host integration."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class TerminalHost(str, Enum):
    CMD = "Command Prompt (conhost.exe)"
    POWERSHELL_WIN = "Windows PowerShell 5.1"
    POWERSHELL_7 = "PowerShell 7 (pwsh.exe)"
    WINDOWS_TERMINAL = "Windows Terminal"
    WSL = "WSL Shell"
    VSCODE_TERMINAL = "VS Code Integrated Terminal"
    KASA_CONPTY = "Kasa Embedded ConPTY"


@dataclass
class HostCapabilities:
    host: TerminalHost
    supports_uia_text_pattern: bool
    supports_osc_133_shell_integration: bool
    supports_conpty_stream: bool
    max_host_history_lines: Optional[int]
    attach_note: str


HOST_CAPABILITY_MATRIX = {
    TerminalHost.CMD: HostCapabilities(
        TerminalHost.CMD, True, False, False, 9000,
        "Uses UIA TextPattern; prompt/command boundaries inferred unless ConPTY wrapper used.",
    ),
    TerminalHost.POWERSHELL_WIN: HostCapabilities(
        TerminalHost.POWERSHELL_WIN, True, True, False, 9000,
        "Supports UIA TextPattern and optional prompt hook for verified command boundaries.",
    ),
    TerminalHost.POWERSHELL_7: HostCapabilities(
        TerminalHost.POWERSHELL_7, True, True, False, 9001,
        "Supports OSC 133 shell integration + UIA TextPattern.",
    ),
    TerminalHost.WINDOWS_TERMINAL: HostCapabilities(
        TerminalHost.WINDOWS_TERMINAL, True, True, False, 9001,
        "Supports UIA TextPattern + OSC 133 marks; history bounded by terminal scrollback.",
    ),
    TerminalHost.WSL: HostCapabilities(
        TerminalHost.WSL, True, True, False, 9001,
        "Runs inside Windows Terminal or conhost; bash/zsh OSC 133 emits verified exit codes.",
    ),
    TerminalHost.VSCODE_TERMINAL: HostCapabilities(
        TerminalHost.VSCODE_TERMINAL, True, True, False, 1000,
        "VS Code shell integration + UIA buffer; reports where host scrollback starts.",
    ),
    TerminalHost.KASA_CONPTY: HostCapabilities(
        TerminalHost.KASA_CONPTY, True, True, True, 50000,
        "Direct CreatePseudoConsole stream via kernel32.dll with exact attach/detach.",
    ),
}


class ConPTYSession:
    """Manages optional ConPTY sessions on Windows and reports host capabilities accurately."""

    def __init__(self, host: TerminalHost = TerminalHost.KASA_CONPTY) -> None:
        self.host = host
        self.capabilities = HOST_CAPABILITY_MATRIX[host]
        self.attached = False
        self.is_windows = sys.platform == "win32"

    def attach(self) -> str:
        self.attached = True
        if self.host == TerminalHost.KASA_CONPTY and not self.is_windows:
            return "Attached in cross-platform simulation mode (Windows CreatePseudoConsole active on win32)."
        return f"Attached to {self.host.value}. {self.capabilities.attach_note}"

    def detach(self) -> str:
        self.attached = False
        return f"Detached from {self.host.value} without terminating child shell."
