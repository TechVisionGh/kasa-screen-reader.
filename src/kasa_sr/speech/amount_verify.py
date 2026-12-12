"""Amount verification: read a money or numeric value three ways and flag risky formatting.

Built for banking, payroll and telecom billing where a misheard digit is a real loss.
Reads the exact characters, the value in words, and warns about ambiguous input
(two decimal points, unusual digit grouping, stray characters, leading zeros).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = [(10**12, "trillion"), (10**9, "billion"), (10**6, "million"), (1000, "thousand")]

_CURRENCIES = {
    "GH₵": ("Ghana cedi", "Ghana cedis", "pesewa", "pesewas"),
    "GH¢": ("Ghana cedi", "Ghana cedis", "pesewa", "pesewas"),
    "GHS": ("Ghana cedi", "Ghana cedis", "pesewa", "pesewas"),
    "₵": ("Ghana cedi", "Ghana cedis", "pesewa", "pesewas"),
    "$": ("dollar", "dollars", "cent", "cents"),
    "USD": ("dollar", "dollars", "cent", "cents"),
    "€": ("euro", "euros", "cent", "cents"),
    "EUR": ("euro", "euros", "cent", "cents"),
    "£": ("pound", "pounds", "penny", "pence"),
    "GBP": ("pound", "pounds", "penny", "pence"),
}
_CUR_RE = re.compile(r"^\s*(GH₵|GH¢|GHS|USD|EUR|GBP|₵|\$|€|£)?\s*(-)?\s*([0-9][0-9,\s]*(?:\.[0-9]*)?|\.[0-9]+)\s*(GHS|USD|EUR|GBP)?\s*$",
                     re.IGNORECASE)


def _under_thousand(n: int) -> str:
    parts: List[str] = []
    if n >= 100:
        parts.append(f"{_ONES[n // 100]} hundred")
        n %= 100
        if n:
            parts.append("and")
    if n >= 20:
        parts.append(_TENS[n // 10] + (f"-{_ONES[n % 10]}" if n % 10 else ""))
    elif n or not parts:
        parts.append(_ONES[n])
    return " ".join(parts)


def number_to_words(n: int) -> str:
    """British/Ghanaian English style: 1,250 -> one thousand, two hundred and fifty."""
    if n < 0:
        return "minus " + number_to_words(-n)
    if n < 1000:
        return _under_thousand(n)
    parts: List[str] = []
    for value, name in _SCALES:
        if n >= value:
            parts.append(f"{number_to_words(n // value)} {name}")
            n %= value
    if n:
        parts.append(("and " if n < 100 else "") + _under_thousand(n))
    return ", ".join(parts)


@dataclass
class AmountReading:
    original: str
    words: str
    digits: str
    warnings: List[str] = field(default_factory=list)
    value: Optional[str] = None

    def announce(self) -> str:
        parts = [self.words, f"Characters: {self.digits}"]
        if self.warnings:
            parts.append("Warning: " + "; ".join(self.warnings))
        return ". ".join(parts) + "."


def spell_digits(text: str) -> str:
    names = {",": "comma", ".": "point", "-": "minus", " ": "space", "₵": "cedi sign", "$": "dollar sign",
             "€": "euro sign", "£": "pound sign"}
    return ", ".join(names.get(ch, ch) for ch in text.strip())


def verify_amount(text: str, default_currency: str = "GH₵") -> AmountReading:
    raw = (text or "").strip()
    if not raw:
        return AmountReading(text, "No amount found", "", ["field is empty"])
    if raw.count(".") > 1:
        return AmountReading(text, "Not a valid amount", spell_digits(raw), ["more than one decimal point"])
    m = _CUR_RE.match(raw)
    if not m:
        cleaned = re.sub(r"[^0-9.,]", "", raw)
        warn = ["contains characters that are not part of a number"]
        if not cleaned:
            return AmountReading(text, "Not a number", spell_digits(raw), warn)
        m = _CUR_RE.match(cleaned)
        if not m:
            return AmountReading(text, "Not a valid amount", spell_digits(raw), warn + ["could not read as an amount"])
    else:
        warn = []
    cur = (m.group(1) or m.group(4) or "").upper().replace("GH₵", "GH₵")
    cur_key = next((k for k in _CURRENCIES if k.upper() == cur), None) if cur else None
    sign = "-" if m.group(2) else ""
    number = re.sub(r"\s", "", m.group(3))

    if number.count(".") > 1:
        warn.append("more than one decimal point")
    int_part, _, frac = number.partition(".")
    groups = int_part.split(",")
    if "," in int_part:
        if not (1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])):
            warn.append("unusual digit grouping, check the commas")
    int_digits = int_part.replace(",", "") or "0"
    if len(int_digits) > 1 and int_digits.startswith("0"):
        warn.append("leading zero")
    if frac and len(frac) > 2 and cur_key:
        warn.append(f"{len(frac)} digits after the decimal point")

    units = _CURRENCIES.get(cur_key or default_currency, _CURRENCIES["GH₵"]) if (cur_key or default_currency) else None
    whole = int(int_digits)
    words: str
    if units and (cur_key or frac == "" or len(frac) <= 2):
        major_s, major_p, minor_s, minor_p = units
        words = f"{number_to_words(whole)} {major_s if whole == 1 else major_p}"
        minor = int((frac + "00")[:2]) if frac else 0
        if minor:
            words += f", {number_to_words(minor)} {minor_s if minor == 1 else minor_p}"
    else:
        words = number_to_words(whole) + (" point " + " ".join(_ONES[int(d)] for d in frac) if frac else "")
    if sign:
        words = "minus " + words
    return AmountReading(text, words, spell_digits(raw), warn, value=f"{sign}{int_digits}{'.' + frac if frac else ''}")
