"""Make screen text speakable before it reaches any speech engine.

- Invisible characters (zero-width, soft hyphen, direction marks) are removed.
- Typographic characters become plain ones: curly quotes, dashes, ellipsis, non-breaking spaces.
- Emoji and symbols outside the engine's character set are spoken by name ("thumbs up sign").
- Rows of the same symbol ("--------", "=====") are reduced instead of being read one by one.
- Long digit strings such as account numbers are read in digit groups, not as huge numbers.
"""

from __future__ import annotations

import re
import unicodedata

_INVISIBLE = re.compile("[­​‌‍‎‏⁠﻿‪-‮⁦-⁩]")
_SPACES = re.compile("[  -   　]")
_TYPO = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "“": '"', "”": '"', "„": '"',
    "–": " - ", "—": ", ", "―": ", ", "−": "-", "…": "...", "•": ", bullet, ",
    "●": ", bullet, ", "▪": ", bullet, ", "→": " right arrow ", "←": " left arrow ",
    "↑": " up arrow ", "↓": " down arrow ", "✓": " check mark ", "✔": " check mark ",
    "✗": " cross ", "✘": " cross ", "×": " times ", "÷": " divided by ",
    "≤": " less than or equal to ", "≥": " greater than or equal to ", "≠": " not equal to ",
    "°": " degrees ", "€": " euro ", "£": " pound ", "₦": " naira ",
}
_SKIN_AND_JOINERS = re.compile("[\U0001f3fb-\U0001f3ff︎️]")
_REPEATS = re.compile(r"([^\w\s])\1{3,}")
_LONG_DIGITS = re.compile(r"(?<![\d.,])(\d{7,})(?![\d.,])")


def _speak_digits(match: "re.Match[str]") -> str:
    digits = match.group(1)
    groups = [digits[i:i + 3] for i in range(0, len(digits), 3)]
    return ", ".join(" ".join(g) for g in groups)


def _name_symbol(ch: str) -> str:
    try:
        name = unicodedata.name(ch).lower()
    except ValueError:
        return " "
    return f" {name} "


def clean_for_speech(text: str, charset: str = "cp1252", long_numbers_as_digits: bool = True) -> str:
    if not text:
        return text
    text = _INVISIBLE.sub("", text)
    text = _SPACES.sub(" ", text)
    text = _SKIN_AND_JOINERS.sub("", text)
    text = "".join(_TYPO.get(ch, ch) for ch in text)
    out = []
    for ch in text:
        if ord(ch) < 128:
            out.append(ch)
            continue
        try:
            ch.encode(charset)
            out.append(ch)
        except UnicodeEncodeError:
            decomposed = unicodedata.normalize("NFKD", ch)
            base = "".join(c for c in decomposed if not unicodedata.combining(c))
            try:
                if base and base.strip():
                    base.encode(charset)
                    out.append(base)
                    continue
            except UnicodeEncodeError:
                pass
            out.append(_name_symbol(ch))
    text = "".join(out)
    text = _REPEATS.sub(lambda m: m.group(1), text)
    if long_numbers_as_digits:
        text = _LONG_DIGITS.sub(_speak_digits, text)
    text = re.sub(r"\s*,(\s*,)+", ",", text)
    text = re.sub(r"\s+,", ",", text)
    text = re.sub(r"^\s*,\s*", "", text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()
