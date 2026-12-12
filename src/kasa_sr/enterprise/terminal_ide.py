"""In-place terminal review buffer, boundary detection, and VS Code IDE accessibility."""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Deque, Dict, List, Optional, Tuple

from ..core.security import SecurityManager


class TerminalReadingMode(str, Enum):
    LIVE = "live_reading"
    ERRORS_AND_PROMPTS = "errors_and_prompts_only"
    QUIET_REVIEW = "quiet_review"


class BoundaryOrigin(str, Enum):
    VERIFIED_METADATA = "verified (OSC 133 / ConPTY metadata)"
    INFERRED_TEXT = "inferred from prompt/text pattern"


class BlockKind(str, Enum):
    PROMPT = "prompt"
    COMMAND = "command"
    OUTPUT = "output"
    ERROR = "error"
    INTERACTIVE_QUESTION = "interactive_question"


@dataclass
class TerminalBlock:
    block_id: int
    kind: BlockKind
    logical_lines: List[str]
    boundary_origin: BoundaryOrigin
    exit_code: Optional[int] = None
    start_logical_line: int = 1


@dataclass
class DiagnosticItem:
    file_path: str
    line: int
    column: int
    severity: str
    message: str
    code: str = ""


class TerminalReviewBuffer:
    """
    Bounded, searchable terminal review buffer preserving exact source text,
    logical vs wrapped lines, ANSI/progress handling, and unfinished command preservation.
    """

    _ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")
    _ERROR_RE = re.compile(r"([A-Za-z]*Error\b|\b(error|exception|traceback|fatal|failed|permission denied)\b)", re.IGNORECASE)
    _PROMPT_RE = re.compile(r"^([A-Za-z]:\\[^>]*>|PS [^>]+>|[\w.-]+@[\w.-]+:[^$#]*[$#])\s*(.*)$")
    _QUESTION_RE = re.compile(r"(\[y/n\]|\(yes/no\)|continue\?|password:|enter .*:)\s*$", re.IGNORECASE)

    def __init__(self, security: SecurityManager, max_logical_lines: int = 2000, terminal_width: int = 80) -> None:
        self.security = security
        self.max_logical_lines = max_logical_lines
        self.terminal_width = terminal_width
        self.reading_mode = TerminalReadingMode.LIVE
        self.logical_lines: Deque[str] = deque(maxlen=max_logical_lines)
        self.blocks: List[TerminalBlock] = []
        self.total_lines_seen: int = 0
        self.history_starts_at_line: int = 1
        self.review_line_index: int = 0
        self.current_input_buffer: str = ""
        self.current_input_caret: int = 0
        self.alternate_screen_active: bool = False
        self._next_block_id: int = 1

    def set_input_state(self, text: str, caret_pos: int, is_password_prompt: bool = False) -> str:
        self.current_input_buffer = text
        self.current_input_caret = max(0, min(caret_pos, len(text)))
        if self.security.should_suppress_input_echo(is_password_prompt):
            return "[Protected input suppressed]"
        return text

    def append_output_lines(
        self,
        raw_lines: List[str],
        verified_exit_code: Optional[int] = None,
        is_progress_redraw: bool = False,
    ) -> List[TerminalBlock]:
        new_blocks: List[TerminalBlock] = []
        if is_progress_redraw and self.logical_lines:
            # Coalesce ANSI progress bar redraws in place rather than flooding buffer
            cleaned = self._clean_line(raw_lines[-1]) if raw_lines else ""
            self.logical_lines[-1] = cleaned
            return new_blocks

        for raw in raw_lines:
            line = self._clean_line(raw)
            self.total_lines_seen += 1
            if len(self.logical_lines) == self.max_logical_lines:
                self.history_starts_at_line = self.total_lines_seen - self.max_logical_lines + 1
            self.logical_lines.append(line)

            prompt_match = self._PROMPT_RE.match(line)
            if prompt_match:
                blk = TerminalBlock(
                    block_id=self._next_block_id,
                    kind=BlockKind.PROMPT,
                    logical_lines=[line],
                    boundary_origin=(
                        BoundaryOrigin.VERIFIED_METADATA
                        if verified_exit_code is not None
                        else BoundaryOrigin.INFERRED_TEXT
                    ),
                    exit_code=verified_exit_code,
                    start_logical_line=self.total_lines_seen,
                )
                self._next_block_id += 1
                self.blocks.append(blk)
                new_blocks.append(blk)
            elif self._ERROR_RE.search(line):
                blk = TerminalBlock(
                    block_id=self._next_block_id,
                    kind=BlockKind.ERROR,
                    logical_lines=[line],
                    boundary_origin=BoundaryOrigin.INFERRED_TEXT,
                    start_logical_line=self.total_lines_seen,
                )
                self._next_block_id += 1
                self.blocks.append(blk)
                new_blocks.append(blk)
            elif self._QUESTION_RE.search(line):
                blk = TerminalBlock(
                    block_id=self._next_block_id,
                    kind=BlockKind.INTERACTIVE_QUESTION,
                    logical_lines=[line],
                    boundary_origin=BoundaryOrigin.INFERRED_TEXT,
                    start_logical_line=self.total_lines_seen,
                )
                self._next_block_id += 1
                self.blocks.append(blk)
                new_blocks.append(blk)
            else:
                if self.blocks and self.blocks[-1].kind == BlockKind.OUTPUT:
                    self.blocks[-1].logical_lines.append(line)
                else:
                    blk = TerminalBlock(
                        block_id=self._next_block_id,
                        kind=BlockKind.OUTPUT,
                        logical_lines=[line],
                        boundary_origin=(
                            BoundaryOrigin.VERIFIED_METADATA
                            if verified_exit_code is not None
                            else BoundaryOrigin.INFERRED_TEXT
                        ),
                        exit_code=verified_exit_code,
                        start_logical_line=self.total_lines_seen,
                    )
                    self._next_block_id += 1
                    self.blocks.append(blk)
                    new_blocks.append(blk)

        if len(self.blocks) > 400:
            self.blocks = self.blocks[-400:]
        return new_blocks

    _ALT_ON_RE = re.compile(r"\x1b\[\?(1049|47|1047)h")
    _ALT_OFF_RE = re.compile(r"\x1b\[\?(1049|47|1047)l")

    def _clean_line(self, raw: str) -> str:
        if self._ALT_ON_RE.search(raw):
            self.alternate_screen_active = True
        if self._ALT_OFF_RE.search(raw):
            self.alternate_screen_active = False
        no_ansi = self._ANSI_RE.sub("", raw)
        # A carriage return redraws the line in place (progress bars, spinners): keep the final text.
        stripped = no_ansi.rstrip("\r\n")
        if "\r" in stripped:
            stripped = stripped.rsplit("\r", 1)[-1]
        return self.security.sanitize_untrusted_text(stripped)

    def get_wrapped_visual_lines(self, logical_line: str) -> List[str]:
        if len(logical_line) <= self.terminal_width:
            return [logical_line]
        return [
            logical_line[i : i + self.terminal_width]
            for i in range(0, len(logical_line), self.terminal_width)
        ]

    def search(self, query: str) -> List[Tuple[int, str]]:
        q = query.lower()
        results: List[Tuple[int, str]] = []
        for idx, line in enumerate(self.logical_lines):
            if q in line.lower():
                results.append((self.history_starts_at_line + idx, line))
        return results

    def navigate_block(self, kind: BlockKind, reverse: bool = True) -> Optional[TerminalBlock]:
        seq = reversed(self.blocks) if reverse else iter(self.blocks)
        for blk in seq:
            if blk.kind == kind:
                return blk
        return None

    def return_to_input(self) -> Tuple[str, int]:
        """Return to the exact input buffer and caret position without disturbing an unfinished command."""
        return self.current_input_buffer, self.current_input_caret

    def history_coverage_notice(self) -> str:
        if self.history_starts_at_line > 1:
            return f"Partial host history: available buffer starts at logical line {self.history_starts_at_line}."
        return f"Full session history available from line 1 ({len(self.logical_lines)} lines)."


class VSCodeIDEIntegration:
    """Supports coding editor diagnostics, autocomplete, diffs, Problems panel, tests, and debugger."""

    def __init__(self) -> None:
        self.diagnostics: List[DiagnosticItem] = []
        self.active_file: str = ""
        self.cursor_line: int = 1
        self.cursor_column: int = 1
        self.saved_source_anchor: Optional[Tuple[str, int, int]] = None
        self.debugger_variables: Dict[str, str] = {}

    def jump_to_diagnostic(self, index: int) -> Optional[str]:
        if not (0 <= index < len(self.diagnostics)):
            return None
        self.saved_source_anchor = (self.active_file, self.cursor_line, self.cursor_column)
        d = self.diagnostics[index]
        self.active_file = d.file_path
        self.cursor_line = d.line
        self.cursor_column = d.column
        return f"{d.severity}: {d.message} at {d.file_path} line {d.line}, column {d.column}"

    def return_from_diagnostic(self) -> Optional[Tuple[str, int, int]]:
        if self.saved_source_anchor is None:
            return None
        self.active_file, self.cursor_line, self.cursor_column = self.saved_source_anchor
        return self.saved_source_anchor
