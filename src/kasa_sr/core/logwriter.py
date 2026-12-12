"""Diagnostic log writer that never makes Kasa wait for the disk.

Kasa logs a line for many key presses and focus changes. Opening the file for every line made the key and
focus threads wait on the disk (and on antivirus scanning), and the log grew without limit (650 KB in one
day of use). This writer takes lines from any thread, writes them on its own thread, keeps the file under
``max_bytes`` by moving it to ``kasa.old.log``, and flushes what is left when Kasa closes.
Only errors and timings are logged, never screen content.
"""
from __future__ import annotations

import queue
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional


class LogWriter:
    def __init__(self, path: Path, max_bytes: int = 1_000_000, max_queue: int = 5000) -> None:
        self.path = Path(path)
        self.old_path = self.path.with_name(self.path.stem + ".old" + self.path.suffix)
        self.max_bytes = max_bytes
        self.dropped = 0
        self._q: "queue.Queue[Optional[str]]" = queue.Queue(maxsize=max_queue)
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def write(self, msg: str) -> None:
        """Queue one line. Never blocks: if the disk is far behind, the line is counted and dropped."""
        line = f"{datetime.now().isoformat(timespec='seconds')} {msg}\n"
        self._ensure_thread()
        try:
            self._q.put_nowait(line)
        except queue.Full:
            self.dropped += 1

    def close(self, timeout: float = 2.0) -> None:
        """Write everything still queued, then stop the writer thread."""
        t = self._thread
        if t is None:
            return
        try:
            self._q.put(None, timeout=timeout)
        except queue.Full:
            pass
        t.join(timeout)
        self._thread = None

    # ------------------------------------------------------------------ internals
    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="kasa-log", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            line = self._q.get()
            if line is None:
                return
            batch = [line]
            stop = False
            while len(batch) < 500:  # write whatever has piled up in one go
                try:
                    more = self._q.get_nowait()
                except queue.Empty:
                    break
                if more is None:
                    stop = True
                    break
                batch.append(more)
            if self.dropped:
                batch.append(f"{datetime.now().isoformat(timespec='seconds')} log: {self.dropped} lines dropped "
                             f"while the disk was busy\n")
                self.dropped = 0
            self._append("".join(batch))
            if stop:
                return

    def _append(self, text: str) -> None:
        if len(text) > self.max_bytes:  # a burst bigger than the whole log: keep its newest lines only
            cut = text.find("\n", len(text) - self.max_bytes)
            text = text[cut + 1:] if cut != -1 else text[-self.max_bytes:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if self.path.stat().st_size + len(text) > self.max_bytes:
                    self.old_path.unlink(missing_ok=True)
                    self.path.replace(self.old_path)
            except FileNotFoundError:
                pass
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(text)
        except OSError:
            pass  # logging must never stop the screen reader
