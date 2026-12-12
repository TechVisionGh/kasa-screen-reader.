"""Notice when Kasa did not close properly last time.

Kasa writes a small marker file when it starts and removes it when it closes normally. If the marker is still
there at the next start, Kasa was ended by a crash, a power cut, Task Manager or a frozen computer. Kasa then
says so once, so the user knows why it went silent and that it is running again.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

MARKER_NAME = "running.txt"


def begin(folder: Path, version: str) -> Optional[str]:
    """Record that Kasa is running. Returns the previous run's start line if it never closed, else None."""
    marker = Path(folder) / MARKER_NAME
    previous = None
    try:
        if marker.is_file():
            previous = marker.read_text(encoding="utf-8", errors="replace").strip() or "unknown"
    except OSError:
        previous = "unknown"
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(f"{version} started {datetime.now().isoformat(timespec='seconds')}\n", encoding="utf-8")
    except OSError:
        pass
    return previous


def end(folder: Path) -> None:
    """Kasa closed normally: remove the marker."""
    try:
        (Path(folder) / MARKER_NAME).unlink(missing_ok=True)
    except OSError:
        pass


def notice(previous: Optional[str]) -> str:
    """What Kasa says at start after an unexpected stop ('' when the last run closed normally)."""
    if not previous:
        return ""
    return "Kasa did not close properly last time. It is running again."
