"""Eloquence (ECI) pronunciation dictionaries.

ECI loads up to three dictionary files per language: main (exact words and acronyms), root
(word stems, so plurals and suffixes follow) and abbreviation. Each line is
``word<TAB>replacement``; the replacement is a respelling ("jee igh eff ee cea") or IBM's
phonetic code (SPR) written as ```[.1ko.0fi]`` (digits mark stress: 1 primary, 2 secondary,
0 unstressed; '.' separates syllables).

Kasa merges, in order, so later entries win:
  1. community dictionaries: a copy the user installed (e.g. AltIBMTTSDictionaries enumain.dic / enuroot.dic)
     if there is one, otherwise the copy that ships inside Kasa (BUNDLED_DIR),
  2. Kasa's Ghanaian entries below,
  3. the user's own files kasa-main.dic / kasa-root.dic (edit with Kasa+Shift+D).

The Ghanaian SPR entries are first drafts made without listening; users should correct any
that sound wrong in their kasa-main.dic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

# The AltIBMTTSDictionaries set ships inside Kasa, so Eloquence sounds right from the first start.
BUNDLED_DIR = Path(__file__).resolve().parent / "dictionaries"

LANG_PREFIX = {65536: "enu", 65537: "eng", 131072: "esp", 131073: "esm", 196608: "fra", 196609: "frc",
               262144: "deu", 327680: "ita", 458752: "ptb", 589824: "fin"}

# Main dictionary: exact words. Letters use the community's spelling convention.
KASA_MAIN: Dict[str, str] = {
    # Ghana acronyms (spelled letter by letter)
    "GIFEC": "jee igh eff ee cea", "NCA": "en cea ay", "SSNIT": "ess ess en igh tea",
    "GRA": "jee ar ay", "USSD": "yue ess ess dee", "MTN": "em tea en", "ECG": "ee cea jee",
    "GCB": "jee cea bea", "NHIS": "en aitch igh ess", "GES": "jee ee ess", "KNUST": "keigh en yue ess tea",
    "UPSA": "yue pea ess ay", "GTP": "jee tea pea", "NIA": "en igh ay", "TIN": "tea igh en",
    "GHS": "Ghana cedis", "BOG": "Bank of Ghana", "MoMo": "moe moe", "MOMO": "moe moe",
    # Names
    "Kofi": "`[.1ko.0fi]", "Kojo": "`[.1ko.0Jo]", "Kwaku": "`[.1kwa.0ku]", "Kwabena": "`[kwa.1bE.0na]",
    "Kwesi": "`[.1kwE.0si]", "Yaw": "Yow", "Kwadwo": "`[.1kwa.0Jo]", "Kwasi": "`[.1kwa.0si]",
    "Ama": "`[.1a.0ma]", "Abena": "`[a.1bE.0na]", "Akua": "`[a.1ku.0a]", "Adwoa": "`[.1a.0Jwa]",
    "Efua": "`[E.1fu.0a]", "Akosua": "`[a.1ko.0su.0a]", "Afua": "`[a.1fu.0a]", "Esi": "`[.1E.0si]",
    "Yaa": "`[.1ya]", "Mensah": "`[.1mEn.0sa]", "Boateng": "`[.1bwa.0tEG]", "Owusu": "`[o.1wu.0su]",
    "Asante": "`[a.1san.0tE]", "Nkrumah": "`[n.1kru.0ma]", "Ofori": "`[o.1fo.0ri]",
    "Ofankor": "`[o.1fan.0kor]", "Appiah": "`[a.1pi.0a]", "Adjei": "`[a.1Je]", "Osei": "`[o.1se]",
    "Opoku": "`[o.1po.0ku]", "Agyeman": "`[.1a.0Je.0man]", "Amoah": "`[a.1mo.0a]", "Ankrah": "`[.1an.0kra]",
    "Acheampong": "Achampong", "Quaye": "`[.1kwe]", "Tetteh": "`[.1tE.0tE]",
    # Places
    "Kumasi": "`[ku.1ma.0si]", "Takoradi": "`[ta.ko.1ra.0di]", "Tamale": "`[ta.1ma.0lE]",
    "Winneba": "`[.1wI.0nE.0ba]", "Legon": "`[.1lE.0gan]", "Tema": "`[.1te.0ma]", "Osu": "`[.1o.0su]",
    "Kwabenya": "`[kwa.1bEn.0ya]", "Madina": "`[ma.1di.0na]", "Kasoa": "`[ka.1so.0a]",
    "Koforidua": "`[ko.fo.ri.1du.0a]", "Sunyani": "`[su.1nya.0ni]",
    "Dansoman": "`[dan.1so.0man]",
    # Twi and money
    "Akwaaba": "`[a.1kwa.0ba]", "Medaase": "`[mE.1da.0sE]", "pesewas": "`[pE.1sE.0waz]",
    "pesewa": "`[pE.1sE.0wa]", "cedi": "`[.1si.0di]", "cedis": "`[.1si.0diz]",
    "Kasa": "`[.1ka.0sa]",
}

KASA_ROOT: Dict[str, str] = {}

USER_MAIN_TEMPLATE = """\
; Kasa pronunciation dictionary for Eloquence (main dictionary: exact words).
; One entry per line:  word<TAB>how to say it
; The replacement can be a respelling, e.g.   Kwame\tKwahmee
; or IBM phonetic code, e.g.                  Kofi\t`[.1ko.0fi]
; Lines starting with ; are comments. Save the file: Kasa reloads it within a few seconds.
; Your entries override Kasa's built-in ones and the community dictionaries.
"""


def parse_dic(text: str) -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    for line in text.splitlines():
        line = line.strip("\r\n")
        if not line or line.lstrip().startswith(";") or "\t" not in line:
            continue
        word, repl = line.split("\t", 1)
        word, repl = word.strip(), repl.strip()
        if word and repl:
            out.append((word, repl))
    return out


def _read(path: Path) -> List[Tuple[str, str]]:
    try:
        return parse_dic(path.read_text(encoding="cp1252", errors="replace"))
    except OSError:
        return []


def merge_entries(*sources: Iterable[Tuple[str, str]]) -> Dict[str, str]:
    merged: Dict[str, str] = {}
    for src in sources:
        for word, repl in src:
            merged[word] = repl  # later sources win
    return merged


def write_dic(entries: Dict[str, str], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "".join(f"{w}\t{r}\r\n" for w, r in entries.items())
    path.write_bytes(body.encode("cp1252", errors="replace"))
    return path


def ensure_user_files(folder: Path) -> Tuple[Path, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    main, root = folder / "kasa-main.dic", folder / "kasa-root.dic"
    if not main.exists():
        main.write_text(USER_MAIN_TEMPLATE, encoding="cp1252")
    if not root.exists():
        root.write_text("; Kasa root dictionary for Eloquence: word stems (plurals and suffixes follow).\n",
                        encoding="cp1252")
    return main, root


def build_dictionaries(folder: Path, dialect: int, search_dirs: Iterable[Path] = ()) -> Dict[str, Optional[Path]]:
    """Merge community + Kasa + user entries into files ECI can load. Returns {'main','root','abbr'} paths."""
    prefix = LANG_PREFIX.get(dialect, "enu")
    user_main, user_root = ensure_user_files(folder)
    # A copy the user installed wins; the copy shipped inside Kasa is the fallback.
    dirs = [folder / "community"] + [Path(d) for d in search_dirs] + [BUNDLED_DIR]

    def community(kind: str) -> List[Tuple[str, str]]:
        for d in dirs:
            for name in (f"{prefix}{kind}.dic", f"{prefix}{kind}.DIC"):
                if (d / name).is_file():
                    return _read(d / name)
        return []

    english = prefix in ("enu", "eng")
    main = merge_entries(community("main"), KASA_MAIN.items() if english else (), _read(user_main))
    root = merge_entries(community("root"), KASA_ROOT.items() if english else (), _read(user_root))
    abbr = community("abbr")
    out: Dict[str, Optional[Path]] = {"main": None, "root": None, "abbr": None}
    built = folder / "built"
    if main:
        out["main"] = write_dic(main, built / f"{prefix}main.dic")
    if root:
        out["root"] = write_dic(root, built / f"{prefix}root.dic")
    if abbr:
        out["abbr"] = write_dic(dict(abbr), built / f"{prefix}abbr.dic")
    return out


def user_files_mtime(folder: Path) -> float:
    latest = 0.0
    for name in ("kasa-main.dic", "kasa-root.dic"):
        try:
            latest = max(latest, (folder / name).stat().st_mtime)
        except OSError:
            pass
    return latest
