"""Short sounds ("earcons") so you know at once that Kasa started or stopped, before any speech.

The sounds are generated here (no audio files to ship or license): a soft rising three-note chime for start,
the same falling for exit. They are written once as WAV files to Kasa's settings folder.
"""
from __future__ import annotations

import io
import math
import struct
import sys
import wave
from pathlib import Path
from typing import List, Optional, Tuple

RATE = 22050

START_NOTES: List[Tuple[float, float]] = [(523.25, 0.0), (659.25, 0.11), (783.99, 0.22), (1046.5, 0.33)]
EXIT_NOTES: List[Tuple[float, float]] = [(1046.5, 0.0), (783.99, 0.1), (523.25, 0.2)]


def chime(notes: List[Tuple[float, float]], length: float = 0.95, volume: float = 0.32) -> bytes:
    """16-bit mono WAV bytes: each note is a bell-like tone (fundamental + soft overtone, fast decay)."""
    n = int(RATE * length)
    buf = [0.0] * n
    for freq, start in notes:
        s0 = int(start * RATE)
        for i in range(s0, n):
            t = (i - s0) / RATE
            env = math.exp(-t * 6.0) * min(1.0, t * 400)  # 2.5 ms attack, bell decay
            buf[i] += env * (math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(4 * math.pi * freq * t))
    peak = max(1e-9, max(abs(x) for x in buf))
    scale = volume * 32767 / peak
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(x * scale)) for x in buf))
    return out.getvalue()


def ensure_sound(folder: Path, name: str) -> Path:
    path = folder / f"{name}.wav"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(chime(START_NOTES if name == "start" else EXIT_NOTES))
    return path


def play(name: str, folder: Optional[Path] = None, wait: bool = False) -> bool:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return False
    try:
        import winsound
        from ..core.settings import default_config_dir
        path = ensure_sound((folder or default_config_dir()) / "sounds", name)
        flags = winsound.SND_FILENAME | winsound.SND_NODEFAULT | (0 if wait else winsound.SND_ASYNC)
        winsound.PlaySound(str(path), flags)
        return True
    except Exception:
        return False
