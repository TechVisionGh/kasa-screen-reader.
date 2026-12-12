"""Typing echo and caret-reading decisions (platform independent, unit-tested).

The keyboard hook reports ``char:<c>`` for printable keystrokes and ``nav:<vk>[:ctrl]`` for
caret keys. ``TypingEcho`` decides what to say immediately and whether the runtime should
read text at the caret through UI Automation afterwards (character, word or line).
Nothing is echoed for password fields or in private mode.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from ..speech.ghana_lexicon import GhanaSpeechLexicon

UNIT_CHARACTER, UNIT_WORD, UNIT_LINE = 0, 2, 3

VK_BACK, VK_TAB, VK_RETURN, VK_DELETE = 0x08, 0x09, 0x0D, 0x2E
VK_PRIOR, VK_NEXT, VK_END, VK_HOME = 0x21, 0x22, 0x23, 0x24
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28

_WORD_CHARS = set("'_-")


def speakable_char(c: str) -> str:
    """How one character is spoken: 'space', 'comma', 'cap A' stays plain 'A'."""
    if c == " ":
        return "space"
    if c in ("\r", "\n", "\r\n", ""):
        return "blank"
    if c == "\t":
        return "tab"
    name = GhanaSpeechLexicon.SYMBOL_NAMES.get(c)
    return name if name else c


def speakable_text(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    if len(text) <= 2 and text.strip("\r\n") == "":
        return "blank"
    if len(text.strip("\r\n")) == 1:
        return speakable_char(text.strip("\r\n"))
    stripped = text.rstrip("\r\n")
    return stripped if stripped.strip() else "blank"


@dataclass
class EchoResult:
    speak: Optional[str] = None
    caret_unit: Optional[int] = None  # ask the runtime to read this unit at the caret


class TypingEcho:
    def __init__(self, echo_characters: bool = True, echo_words: bool = True) -> None:
        self.echo_characters = echo_characters
        self.echo_words = echo_words
        self._word: List[str] = []
        self._typed: List[str] = []  # characters typed since the caret last moved, for Backspace

    def reset(self) -> None:
        self._word.clear()
        self._typed.clear()

    def on_char(self, c: str, protected: bool = False) -> EchoResult:
        if protected:
            self.reset()
            return EchoResult()
        self._typed.append(c)
        if len(self._typed) > 256:
            del self._typed[:128]
        if c.isalnum() or c in _WORD_CHARS:
            self._word.append(c)
            return EchoResult(speakable_char(c) if self.echo_characters else None)
        word = "".join(self._word)
        self._word.clear()
        if self.echo_words and word:
            # Word first; a following 'space' adds nothing, other symbols are named after it.
            if c == " " or not self.echo_characters:
                return EchoResult(word)
            return EchoResult(f"{word} {speakable_char(c)}")
        return EchoResult(speakable_char(c) if self.echo_characters else None)

    def on_nav(self, vk: int, ctrl: bool = False, protected: bool = False, editable: bool = True) -> EchoResult:
        if vk == VK_BACK:
            if protected:
                return EchoResult()
            if self._typed:
                gone = self._typed.pop()
                if self._word:
                    self._word.pop()
                return EchoResult(speakable_char(gone))
            return EchoResult()  # deleted text that was not typed in this session is unknown
        word = "".join(self._word)
        self.reset()
        if vk == VK_RETURN:
            return EchoResult(word if (self.echo_words and word and not protected) else None)
        if vk == VK_TAB or protected or not editable:
            return EchoResult()
        if vk in (VK_LEFT, VK_RIGHT):
            return EchoResult(caret_unit=UNIT_WORD if ctrl else UNIT_CHARACTER)
        if vk in (VK_HOME, VK_END):
            return EchoResult(caret_unit=UNIT_LINE if ctrl else UNIT_CHARACTER)
        if vk in (VK_UP, VK_DOWN, VK_PRIOR, VK_NEXT):
            return EchoResult(caret_unit=UNIT_LINE)
        if vk == VK_DELETE:
            return EchoResult(caret_unit=UNIT_CHARACTER)
        return EchoResult()
