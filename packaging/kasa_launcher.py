"""PyInstaller entry script. Imports the package absolutely (running __main__.py directly breaks
its relative imports) and gives windowed builds somewhere to write when there is no console."""

import os
import sys


def _ensure_streams() -> None:
    if sys.stdout is None or sys.stderr is None:  # --windowed build has no console
        base = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "KasaScreenReader")
        os.makedirs(base, exist_ok=True)
        stream = open(os.path.join(base, "console.log"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


_ensure_streams()

from kasa_sr.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
