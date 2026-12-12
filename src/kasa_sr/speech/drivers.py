"""Speech driver registry: built-in drivers plus user plug-ins.

Built-in: ``sapi5`` (all Windows SAPI5 and OneCore voices), ``eloquence`` (ECI.DLL via a 32-bit
helper), ``espeak-ng`` (Linux development), ``console`` (always available, no audio).

Plug-ins: any ``*.py`` file in ``<config dir>/drivers/`` that defines ``DRIVER_NAME`` (str) and
``Driver`` (a ``SpeechBackend`` subclass whose constructor takes no arguments). This is how new
engines are added without rebuilding Kasa. Plug-ins run with Kasa's permissions, so only install
plug-ins you trust. See docs/WRITING_SPEECH_DRIVERS.md.
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .backends import ConsoleBackend, EspeakBackend, Sapi5Backend, SpeechBackend
from .eloquence import EloquenceBackend, find_eci_dll

Factory = Callable[[], SpeechBackend]


def plugin_dir() -> Path:
    from ..core.settings import default_config_dir
    return default_config_dir() / "drivers"


def load_plugins(directory: Optional[Path] = None) -> Dict[str, type]:
    directory = directory or plugin_dir()
    found: Dict[str, type] = {}
    if not directory.is_dir():
        return found
    for path in sorted(directory.glob("*.py")):
        try:
            spec = importlib.util.spec_from_file_location(f"kasa_driver_{path.stem}", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)  # type: ignore[union-attr]
            name, cls = getattr(mod, "DRIVER_NAME", None), getattr(mod, "Driver", None)
            if isinstance(name, str) and isinstance(cls, type) and issubclass(cls, SpeechBackend):
                found[name] = cls
        except Exception:
            continue  # a broken plug-in must never stop Kasa from speaking
    return found


def available_driver_names(settings, plugins: Optional[Dict[str, type]] = None) -> List[str]:
    names: List[str] = []
    if sys.platform == "win32":
        names.append("sapi5")
        if find_eci_dll(getattr(settings, "eloquence_dll", None)):
            names.append("eloquence")
    elif shutil.which("espeak-ng") or shutil.which("espeak"):
        names.append("espeak-ng")
    names.extend(sorted((plugins if plugins is not None else load_plugins()).keys()))
    names.append("console")
    return names


def factory_for(name: str, settings, plugins: Optional[Dict[str, type]] = None) -> Optional[Factory]:
    if name == "sapi5":
        return Sapi5Backend
    if name == "eloquence":
        return lambda: EloquenceBackend(getattr(settings, "eloquence_dll", None),
                                        int(getattr(settings, "eloquence_language", 65536)))
    if name == "espeak-ng":
        return EspeakBackend
    if name == "console":
        return ConsoleBackend
    cls = (plugins if plugins is not None else load_plugins()).get(name)
    return cls if cls is not None else None


def factories_for(settings, name: Optional[str] = None, plugins: Optional[Dict[str, type]] = None) -> List[Factory]:
    """The chosen driver first, then safe fallbacks, ending with the console driver."""
    chosen = name or getattr(settings, "speech_driver", "sapi5")
    order = [chosen]
    for fallback in (["sapi5"] if sys.platform == "win32" else ["espeak-ng"]) + ["console"]:
        if fallback not in order:
            order.append(fallback)
    out: List[Factory] = []
    for n in order:
        f = factory_for(n, settings, plugins)
        if f is not None:
            out.append(f)
    return out
