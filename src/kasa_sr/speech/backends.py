"""Audio speech backends and a watchdog-protected worker thread.

* ``Sapi5Backend``   – Windows SAPI5 (plus OneCore voices where the registry exposes them).
* ``EspeakBackend``  – espeak-ng for Linux development hosts.
* ``ConsoleBackend`` – writes speech to a text stream (tests, CLI demo, no audio hardware).

Every backend runs inside ``BackendWorker`` so a hung synthesizer can never block
keyboard processing or the accessibility event pipeline. The worker reports a hang
when a command has been running longer than ``hang_timeout_s``; the speech engine
then restarts speech on the fallback backend.
"""

from __future__ import annotations

import math
import queue
import shutil
import subprocess
import sys
import threading
import time
from typing import Callable, List, Optional, Sequence, TextIO
from xml.sax.saxutils import escape


def rate_multiplier_to_sapi(multiplier: float) -> int:
    """SAPI rate -10..10 is roughly logarithmic: +10 ~ 3x, -10 ~ 1/3x."""
    if multiplier <= 0:
        return 0
    return max(-10, min(10, round(10 * math.log(multiplier) / math.log(3))))


def pitch_hz_to_offset(base_pitch_hz: float, neutral_hz: float = 145.0) -> int:
    return max(-10, min(10, round((base_pitch_hz - neutral_hz) / 8.0)))


class SpeechBackend:
    """Interface every audio backend implements. Methods are only called on the worker thread."""

    name = "abstract"

    def speak(self, text: str, rate: int, pitch: int) -> None:
        raise NotImplementedError

    def cancel(self) -> None:
        raise NotImplementedError

    def pause(self) -> None:
        pass

    def resume(self) -> None:
        pass

    def is_speaking(self) -> bool:
        return False

    def set_volume(self, volume: int) -> None:
        """0..100. Optional: drivers without volume control ignore it."""

    def list_voices(self) -> List[str]:
        return []

    def select_voice(self, hints: Sequence[str]) -> Optional[str]:
        return None

    def close(self) -> None:
        pass


class ConsoleBackend(SpeechBackend):
    name = "console"

    _STDOUT = object()

    def __init__(self, stream=_STDOUT, prefix: str = "[speech] ") -> None:
        self.stream = sys.stdout if stream is ConsoleBackend._STDOUT else stream
        self.prefix = prefix
        self.spoken: List[str] = []

    def speak(self, text: str, rate: int, pitch: int) -> None:
        self.spoken.append(text)
        if self.stream is not None:
            try:
                self.stream.write(f"{self.prefix}{text}\n")
                self.stream.flush()
            except Exception:
                pass

    def cancel(self) -> None:
        pass


class EspeakBackend(SpeechBackend):
    name = "espeak-ng"

    def __init__(self) -> None:
        self.exe = shutil.which("espeak-ng") or shutil.which("espeak")
        if not self.exe:
            raise RuntimeError("espeak-ng not installed")
        self._proc: Optional[subprocess.Popen] = None

    def speak(self, text: str, rate: int, pitch: int) -> None:
        self.cancel()
        wpm = int(175 * (3 ** (rate / 10.0)))
        self._proc = subprocess.Popen(
            [self.exe, "-s", str(wpm), "-p", str(50 + pitch * 4), "--", text],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def cancel(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.kill()
        self._proc = None

    def is_speaking(self) -> bool:
        return bool(self._proc and self._proc.poll() is None)


class Sapi5Backend(SpeechBackend):  # pragma: no cover - Windows only
    """Windows SAPI5 through late-bound COM (pywin32), which freezes cleanly with PyInstaller."""

    name = "sapi5"
    SVSF_ASYNC, SVSF_PURGE, SVSF_XML = 1, 2, 8
    ONECORE_KEY = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"

    def __init__(self) -> None:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore

        pythoncom.CoInitialize()
        self._client = win32com.client
        self.voice = win32com.client.Dispatch("SAPI.SpVoice")
        self._tokens = self._enumerate_tokens()

    def _enumerate_tokens(self) -> list:
        tokens = []
        try:
            for t in self.voice.GetVoices():
                tokens.append(t)
        except Exception:
            pass
        try:  # OneCore voices (the ones Narrator uses) are often usable through SAPI tokens.
            cat = self._client.Dispatch("SAPI.SpObjectTokenCategory")
            cat.SetId(self.ONECORE_KEY, False)
            for t in cat.EnumerateTokens():
                tokens.append(t)
        except Exception:
            pass
        return tokens

    def speak(self, text: str, rate: int, pitch: int) -> None:
        self.voice.Rate = rate
        if pitch:
            xml = f'<pitch absmiddle="{pitch}">{escape(text)}</pitch>'
            self.voice.Speak(xml, self.SVSF_ASYNC | self.SVSF_PURGE | self.SVSF_XML)
        else:  # plain text: no XML parsing, fastest start
            self.voice.Speak(text, self.SVSF_ASYNC | self.SVSF_PURGE | 16)  # 16 = SVSFIsNotXML

    def cancel(self) -> None:
        self.voice.Speak("", self.SVSF_ASYNC | self.SVSF_PURGE)

    def set_volume(self, volume: int) -> None:
        self.voice.Volume = max(0, min(100, int(volume)))

    def pause(self) -> None:
        self.voice.Pause()

    def resume(self) -> None:
        self.voice.Resume()

    def is_speaking(self) -> bool:
        return self.voice.Status.RunningState == 2  # SRSEIsSpeaking

    def list_voices(self) -> List[str]:
        names = []
        for t in self._tokens:
            try:
                names.append(t.GetDescription())
            except Exception:
                pass
        return names

    def select_voice(self, hints: Sequence[str]) -> Optional[str]:
        for hint in hints:
            for t in self._tokens:
                try:
                    desc = t.GetDescription()
                    if hint.lower() in desc.lower():
                        self.voice.Voice = t
                        return desc
                except Exception:
                    continue
        return None


def default_backend_factories() -> List[Callable[[], SpeechBackend]]:
    """Preferred backend order for this platform; the last entry never fails."""
    factories: List[Callable[[], SpeechBackend]] = []
    if sys.platform == "win32":
        factories.append(Sapi5Backend)
    elif shutil.which("espeak-ng") or shutil.which("espeak"):
        factories.append(EspeakBackend)
    factories.append(ConsoleBackend)
    return factories


class BackendWorker:
    """Owns one backend on a dedicated thread; detects hangs; discards obsolete commands."""

    def __init__(
        self,
        factory: Callable[[], SpeechBackend],
        on_idle: Optional[Callable[[], None]] = None,
        hang_timeout_s: float = 2.0,
        poll_s: float = 0.04,
    ) -> None:
        self.factory = factory
        self.on_idle = on_idle
        self.hang_timeout_s = hang_timeout_s
        self.poll_s = poll_s
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._busy_since: Optional[float] = None
        self._speaking = False
        self._seen_speaking = False
        self._speak_started = 0.0
        self.start_grace_s = 0.0 if getattr(factory, "name", "") == "console" else 0.6
        self._stop = threading.Event()
        self._ready = threading.Event()
        self.backend: Optional[SpeechBackend] = None
        self.backend_name = "starting"
        self.start_error: Optional[str] = None
        self.voice_names: List[str] = []
        self.selected_voice: Optional[str] = None
        self._thread = threading.Thread(target=self._run, name="kasa-speech", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5.0)

    # ---------------------------------------------------------------- public API
    def speak(self, text: str, rate: int = 0, pitch: int = 0, interrupt: bool = True) -> None:
        if interrupt:
            self._drain_pending()
        self._q.put(("speak", text, rate, pitch))

    def cancel(self) -> None:
        self._drain_pending()
        self._q.put(("cancel",))

    def pause(self) -> None:
        self._q.put(("pause",))

    def resume(self) -> None:
        self._q.put(("resume",))

    def select_voice(self, hints: Sequence[str]) -> None:
        self._q.put(("select_voice", list(hints)))

    def set_volume(self, volume: int) -> None:
        self._q.put(("volume", int(volume)))

    def is_healthy(self) -> bool:
        if self.start_error is not None or not self._thread.is_alive():
            return False
        busy = self._busy_since
        return busy is None or (time.monotonic() - busy) < self.hang_timeout_s

    def close(self) -> None:
        self._stop.set()
        self._q.put(("close",))

    # ------------------------------------------------------------------- worker
    def _drain_pending(self) -> None:
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass

    def _run(self) -> None:
        try:
            self.backend = self.factory()
            self.backend_name = self.backend.name
            self.voice_names = self.backend.list_voices()
        except Exception as exc:
            self.start_error = f"{type(exc).__name__}: {exc}"
            self._ready.set()
            return
        self._ready.set()
        while not self._stop.is_set():
            try:
                cmd = self._q.get(timeout=self.poll_s)
            except queue.Empty:
                cmd = None
            if cmd is not None:
                self._busy_since = time.monotonic()
                try:
                    self._execute(cmd)
                except Exception:
                    pass
                finally:
                    self._busy_since = None
                if cmd[0] == "close":
                    break
            if self._speaking:
                try:
                    still = self.backend.is_speaking()
                except Exception:
                    still = False
                if still:
                    self._seen_speaking = True
                # Async engines may report "not speaking" for a moment before audio starts.
                started_long_ago = time.monotonic() - self._speak_started > self.start_grace_s
                if not still and self._q.empty() and (self._seen_speaking or started_long_ago):
                    self._speaking = False
                    if self.on_idle:
                        try:
                            self.on_idle()
                        except Exception:
                            pass
        try:
            self.backend.close()
        except Exception:
            pass

    def _execute(self, cmd: tuple) -> None:
        b = self.backend
        name = cmd[0]
        if name == "speak":
            b.speak(cmd[1], cmd[2], cmd[3])
            self._speaking = True
            self._seen_speaking = False
            self._speak_started = time.monotonic()
        elif name == "cancel":
            b.cancel()
            self._speaking = False
        elif name == "pause":
            b.pause()
        elif name == "resume":
            b.resume()
        elif name == "select_voice":
            self.selected_voice = b.select_voice(cmd[1])
        elif name == "volume":
            b.set_volume(cmd[1])
