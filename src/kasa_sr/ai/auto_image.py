"""Automatic image descriptions: read pictures as you reach them, with no key to press.

Like Facebook's "May be an image of...", but for every program: when focus or the browse cursor lands on an
image whose label says nothing useful, Kasa looks at the picture and adds one short sentence:
"Image may contain: two people smiling at a table, text 'Happy birthday'".

Order of sources (privacy first):
1. the label the page already gives (Facebook, Instagram and good websites write alt text) - nothing to do;
2. a local AI model (Ollama) - the picture never leaves the computer;
3. cloud AI (Claude / Gemini) - only in apps you allowed with Kasa+Shift+C, never for protected fields;
4. Windows OCR - if no AI is available, any text inside the picture is read: "Image contains text: ...".

This module is pure logic (unit tested); the runtime captures the picture and speaks the result.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from typing import Optional

PROMPT_AUTO_IMAGE = (
    "You describe images for a blind person using a screen reader. In ONE short sentence of at most 25 words, "
    "starting with 'Image may contain', say what is in this image: people (number, expression, what they do), "
    "main objects, setting, and any readable text in quotes. No opinions, no preamble."
)

_USELESS = re.compile(
    r"^(?:image|img|photo|picture|graphic|icon|pic|thumbnail|avatar|unlabeled|unlabelled|untitled|blank|"
    r"no description|spacer|null|undefined|\d+|[\w\-]+\.(?:jpe?g|png|gif|webp|bmp|svg|heic)|"
    r"(?:img|dsc|pxl|screenshot|whatsapp image)[\w\s\-_.:]*)$",
    re.IGNORECASE,
)

#: Labels that already describe the picture (written by the site or by its own AI).
_ALREADY_DESCRIBED = re.compile(r"^(?:may be an image of|image may contain|photo of|picture of)\b", re.IGNORECASE)


def needs_description(name: Optional[str]) -> bool:
    """True when an image's label tells a blind user nothing about the picture."""
    label = (name or "").strip().strip("​").strip()
    if not label:
        return True
    if _ALREADY_DESCRIBED.match(label):
        return False
    return bool(_USELESS.match(label))


def tidy_description(reply: str) -> str:
    """One clean sentence starting with 'Image may contain'."""
    text = " ".join((reply or "").split()).strip().strip('"').strip()
    if not text:
        return ""
    text = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    if not re.match(r"^image (?:may )?contains?\b", text, re.IGNORECASE):
        text = "Image may contain " + text[0].lower() + text[1:]
    return text[:300]


def ocr_sentence(text: str) -> str:
    text = " ".join((text or "").split())
    return f"Image contains text: {text[:240]}" if text else ""


class DescriptionCache:
    """Remembers descriptions so the same picture is never sent twice (LRU)."""

    def __init__(self, size: int = 300) -> None:
        self._data: "OrderedDict[str, str]" = OrderedDict()
        self.size = size

    def get(self, key: str) -> Optional[str]:
        if key in self._data:
            self._data.move_to_end(key)
            return self._data[key]
        return None

    def put(self, key: str, value: str) -> None:
        self._data[key] = value
        self._data.move_to_end(key)
        while len(self._data) > self.size:
            self._data.popitem(last=False)
