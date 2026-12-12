"""English (Ghanaian, US, UK) and documented-language pronunciation normalizer."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List


class PunctuationLevel(str, Enum):
    NONE = "none"
    SOME = "some"
    MOST = "most"
    ALL = "all"


@dataclass
class NormalizedSpeech:
    original_text: str
    spoken_text: str
    substitutions_applied: int


SUPPORTED_DOCUMENTED_LOCALES: List[str] = [
    "en-GH",  # Ghanaian English
    "en-US",  # US English
    "en-GB",  # UK English
    "fr-FR",  # French
    "es-ES",  # Spanish
    "de-DE",  # German
    "ar-SA",  # Arabic
]


class GhanaSpeechLexicon:
    """
    Normalizes English (including Ghanaian English names, towns, GH₵/GHS cedi amounts,
    DD/MM/YYYY dates, +233 phone numbers, and workplace abbreviations) and supports
    well-documented international locales, while preserving exact original text.
    """

    # Respellings for SAPI/OneCore and other generic voices: one word, no hyphens (hyphens make
    # voices pause mid-word). Eloquence uses its own phonetic dictionary instead (eloquence_dict.py).
    DEFAULT_LEXICON: Dict[str, str] = {
        "Kwabenya": "Kwahbenyah", "Winneba": "Winnehbah", "Takoradi": "Tahkorahdee", "Kumasi": "Koomahsee",
        "Tamale": "Tahmahleh", "Osu": "Ohsoo", "Legon": "Lehgon", "Tema": "Tehmah",
        "Ofankor": "Ohfahnkor", "Ofori": "Ohforee", "Nkrumah": "Nkroomah", "Boateng": "Bwahteng",
        "Asante": "Ahsahnteh", "Adjei": "Ahjay", "Owusu": "Ohwoosoo", "Appiah": "Ahpeeah",
    }
    # Acronyms: matched with exact capitals only, so ordinary words ("bog") are never changed.
    ACRONYMS: Dict[str, str] = {
        "GIFEC": "G I F E C", "NCA": "N C A", "BOG": "Bank of Ghana", "SSNIT": "S S N I T",
        "GRA": "G R A", "USSD": "U S S D", "NHIS": "N H I S", "KNUST": "K N U S T",
    }

    SYMBOL_NAMES: Dict[str, str] = {
        ".": "dot",
        ",": "comma",
        ";": "semicolon",
        ":": "colon",
        "!": "bang",
        "?": "question",
        "/": "slash",
        "\\": "backslash",
        "|": "pipe",
        "-": "dash",
        "_": "underscore",
        "@": "at",
        "#": "hash",
        "$": "dollar",
        "%": "percent",
        "&": "ampersand",
        "*": "star",
        "+": "plus",
        "=": "equals",
        "(": "left paren",
        ")": "right paren",
        "[": "left bracket",
        "]": "right bracket",
        "{": "left brace",
        "}": "right brace",
        "<": "less than",
        ">": "greater than",
        '"': "double quote",
        "'": "single quote",
        "`": "backtick",
        "~": "tilde",
    }

    # Which symbols are named at each punctuation level. Lower levels let the voice phrase naturally.
    PUNCTUATION_SETS: Dict["PunctuationLevel", frozenset] = {}

    _CEDI_RE = re.compile(r"(?:GH[₵¢S]|GHS)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)", re.IGNORECASE)
    _PHONE_RE = re.compile(r"(\+233[\s-]?\d{2}[\s-]?\d{3}[\s-]?\d{4}|\b0[235]\d[\s-]?\d{3}[\s-]?\d{4}\b)")
    _DATE_RE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")

    _MONTHS = {
        1: "January", 2: "February", 3: "March", 4: "April",
        5: "May", 6: "June", 7: "July", 8: "August",
        9: "September", 10: "October", 11: "November", 12: "December",
    }

    def __init__(self, active_locale: str = "en-GH") -> None:
        self.active_locale = active_locale if active_locale in SUPPORTED_DOCUMENTED_LOCALES else "en-GH"
        self.per_app_dicts: Dict[str, Dict[str, str]] = {}
        self.user_lexicon: Dict[str, str] = dict(self.DEFAULT_LEXICON)
        self._lexicon_cache: Dict[tuple, tuple] = {}
        self._lexicon_version = 0
        self._acronym_re = re.compile(r"\b(?:" + "|".join(map(re.escape, self.ACRONYMS)) + r")\b") \
            if self.ACRONYMS else None

    def _compiled_lexicon(self, app_name: str, skip_defaults: bool = False):
        key = (app_name.lower(), skip_defaults)
        cached = self._lexicon_cache.get(key)
        if cached is not None and cached[0] == self._lexicon_version:
            return cached[1], cached[2]
        base = ({k: v for k, v in self.user_lexicon.items()
                 if not (k in self.DEFAULT_LEXICON and self.DEFAULT_LEXICON[k] == v)}
                if skip_defaults else self.user_lexicon)
        merged = {**base, **self.per_app_dicts.get(app_name.lower(), {})}
        mapping = {term.lower(): pron for term, pron in merged.items()}
        pattern = None
        if mapping:
            alternation = "|".join(re.escape(t) for t in sorted(merged, key=len, reverse=True))
            pattern = re.compile(rf"\b(?:{alternation})\b", re.IGNORECASE)
        self._lexicon_cache[key] = (self._lexicon_version, pattern, mapping)
        return pattern, mapping

    def add_user_entry(self, term: str, pronunciation: str) -> None:
        self.user_lexicon[term] = pronunciation
        self._lexicon_version += 1

    def set_locale(self, locale: str) -> str:
        if locale not in SUPPORTED_DOCUMENTED_LOCALES:
            raise ValueError(f"Locale '{locale}' is not in supported documented locales: {SUPPORTED_DOCUMENTED_LOCALES}")
        self.active_locale = locale
        return self.active_locale

    def add_app_dictionary_entry(self, app_name: str, term: str, pronunciation: str) -> None:
        self.per_app_dicts.setdefault(app_name.lower(), {})[term] = pronunciation
        self._lexicon_version += 1

    def normalize(
        self,
        text: str,
        app_name: str = "",
        punctuation: PunctuationLevel = PunctuationLevel.SOME,
        cap_cues: bool = False,
        engine: str = "",
    ) -> NormalizedSpeech:
        original = text
        spoken = text
        subs = 0

        # 1. Cedi currency normalization
        def _replace_cedi(match: re.Match[str]) -> str:
            nonlocal subs
            subs += 1
            amt = match.group(1).replace(",", "")
            if "." in amt:
                cedis, pesewas = amt.split(".", 1)
                p_int = int(pesewas.ljust(2, "0")[:2])
                unit = "Ghana cedi" if cedis == "1" else "Ghana cedis"
                if p_int > 0:
                    pes = "pesewa" if p_int == 1 else "pesewas"
                    return f"{cedis} {unit} and {p_int} {pes}"
                return f"{cedis} {unit}"
            return f"{amt} {'Ghana cedi' if amt == '1' else 'Ghana cedis'}"

        spoken = self._CEDI_RE.sub(_replace_cedi, spoken)

        # 2. Ghanaian phone number grouping
        def _replace_phone(match: re.Match[str]) -> str:
            nonlocal subs
            subs += 1
            digits = re.sub(r"[\s-]", "", match.group(1))
            if digits.startswith("+233"):
                rest = digits[4:]
                return f"plus 2 3 3, {' '.join(rest[:2])}, {' '.join(rest[2:5])}, {' '.join(rest[5:])}"
            return f"{' '.join(digits[:3])}, {' '.join(digits[3:6])}, {' '.join(digits[6:])}"

        spoken = self._PHONE_RE.sub(_replace_phone, spoken)

        # 3. DD/MM/YYYY date expansion
        def _replace_date(match: re.Match[str]) -> str:
            nonlocal subs
            d, m, y = int(match.group(1)), int(match.group(2)), match.group(3)
            if 1 <= m <= 12 and 1 <= d <= 31:
                subs += 1
                return f"{d} {self._MONTHS[m]} {y}"
            return match.group(0)

        spoken = self._DATE_RE.sub(_replace_date, spoken)

        # 4. Punctuation naming by level (before the lexicon, so pronunciation hints stay intact)
        level_symbols = self.PUNCTUATION_SETS.get(punctuation, frozenset())
        if level_symbols:
            out_chars = []
            for ch in spoken:
                if ch in level_symbols:
                    out_chars.append(f" {self.SYMBOL_NAMES[ch]} ")
                elif cap_cues and punctuation == PunctuationLevel.ALL and ch.isupper():
                    out_chars.append(f"cap {ch}")
                else:
                    out_chars.append(ch)
            spoken = re.sub(r"[ \t]+", " ", "".join(out_chars)).strip()

        # 5. Per-app dictionary, then user/Ghanaian place & name lexicon (one compiled pass)
        if engine != "eloquence" and self._acronym_re is not None:
            spoken, n = self._acronym_re.subn(lambda m: self.ACRONYMS[m.group(0)], spoken)
            subs += n
        pattern, mapping = self._compiled_lexicon(app_name, skip_defaults=(engine == "eloquence"))
        if pattern is not None:
            def _replace_term(match: "re.Match[str]") -> str:
                nonlocal subs
                subs += 1
                return mapping[match.group(0).lower()]
            spoken = pattern.sub(_replace_term, spoken)

        return NormalizedSpeech(
            original_text=original,
            spoken_text=spoken,
            substitutions_applied=subs,
        )

    def spell_exact(self, text: str) -> str:
        """Exact character-by-character spelling preserving original text."""
        tokens = []
        for ch in text:
            if ch == " ":
                tokens.append("space")
            elif ch == "\t":
                tokens.append("tab")
            elif ch == "\n":
                tokens.append("newline")
            elif ch in self.SYMBOL_NAMES:
                tokens.append(self.SYMBOL_NAMES[ch])
            elif ch.isupper():
                tokens.append(f"cap {ch}")
            else:
                tokens.append(ch)
        return ", ".join(tokens)


_SOME = frozenset("#$%&*@^_|~\\<>=")
_MOST = _SOME | frozenset("()[]{}/\"`+;:")
GhanaSpeechLexicon.PUNCTUATION_SETS = {
    PunctuationLevel.NONE: frozenset(),
    PunctuationLevel.SOME: _SOME,
    PunctuationLevel.MOST: _MOST,
    PunctuationLevel.ALL: frozenset(GhanaSpeechLexicon.SYMBOL_NAMES),
}
