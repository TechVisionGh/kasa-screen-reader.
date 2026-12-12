"""Priority speech engine with interruption tracking, audio recovery, and searchable history."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import IntEnum, Enum
from typing import Callable, Deque, Dict, List, Optional, Sequence

from .backends import BackendWorker, SpeechBackend, rate_multiplier_to_sapi
from .ghana_lexicon import GhanaSpeechLexicon, NormalizedSpeech, PunctuationLevel
from .text_cleanup import clean_for_speech
from .voice_studio import VoiceStudioManager


class SpeechPriority(IntEnum):
    BACKGROUND = 10
    CONTINUOUS_READING = 20
    DIRECT_REQUEST = 30
    KEYBOARD_NAV = 40
    URGENT_ALERT = 50


class UtteranceStatus(str, Enum):
    SPOKEN = "spoken"
    INTERRUPTED = "interrupted"
    DEFERRED = "deferred"
    GROUPED = "grouped"
    HELD_FOR_REVIEW = "held_for_review"


@dataclass
class UtteranceRecord:
    utterance_id: int
    original_text: str
    spoken_text: str
    priority: SpeechPriority
    status: UtteranceStatus
    voice_id: str
    audio_device: str
    app_name: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class SpeechEngine:
    """
    Core speech coordinator:
    - Priorities (Urgent Alert > Keyboard Nav > Direct Request > Continuous Reading > Background).
      Equal or higher priority interrupts. Lower priority never silently replaces what is
      speaking: it waits (default) or is held for review, per ``lower_priority_policy``.
    - Distinct operations: stop, pause/resume, repeat_last, repeat_interrupted, reset_speech.
    - Optional audio backend on a watchdog thread; synth hang / device loss -> fallback backend.
    - Searchable history preserving original text, with a review cursor.
    Thread-safe: keyboard, accessibility-event and backend threads may all call in.
    """

    def __init__(
        self,
        studio: Optional[VoiceStudioManager] = None,
        lexicon: Optional[GhanaSpeechLexicon] = None,
        history_retention: int = 200,
    ) -> None:
        self.studio = studio or VoiceStudioManager()
        self.lexicon = lexicon or GhanaSpeechLexicon()
        self.history_retention = history_retention
        self.history: Deque[UtteranceRecord] = deque(maxlen=history_retention)
        self.deferred_queue: Deque[UtteranceRecord] = deque(maxlen=100)
        self._lock = threading.RLock()

        self.current_utterance: Optional[UtteranceRecord] = None
        self.last_spoken: Optional[UtteranceRecord] = None
        self.last_interrupted: Optional[UtteranceRecord] = None
        self.paused: bool = False
        self.punctuation: PunctuationLevel = PunctuationLevel.SOME
        self.cap_cues: bool = False
        self.audio_ducking: bool = True
        self.lower_priority_policy: str = "wait"  # "wait" | "review"
        self.rate_multiplier: Optional[float] = None  # None = use the active preset's rate
        self.system_voice_override: Optional[str] = None  # exact installed voice chosen by the user
        self.user_pitch: int = 0    # -10..10 added to the voice's natural pitch
        self.capital_pitch: int = 4  # raise pitch for single capital letters (0 = off)
        self.long_numbers_as_digits: bool = True
        self.volume: int = 100      # 0..100

        self.primary_audio_device: str = "Default Audio Output"
        self.fallback_audio_device: str = "Internal Speakers (Realtek / Windows Default)"
        self.active_audio_device: str = self.primary_audio_device
        self.synth_healthy: bool = True
        self._next_id: int = 1
        self.recovery_events: Deque[str] = deque(maxlen=50)
        self.repeat_hang_window_s = 30.0   # the same voice hanging twice this close together: use the next one
        self.retry_preferred_after_s = 60.0
        self._last_hang_index: Optional[int] = None
        self._last_hang_at = 0.0
        self._left_preferred_at: Optional[float] = None
        self._preferred_index = 0
        self.history_review_index: Optional[int] = None

        self._backend_factories: List[Callable[[], SpeechBackend]] = []
        self._backend_index: int = 0
        self.worker: Optional[BackendWorker] = None

    # ------------------------------------------------------------- backends
    def attach_backends(self, factories: Sequence[Callable[[], SpeechBackend]]) -> str:
        """Start the first working backend in ``factories``; later entries are fallbacks."""
        self._backend_factories = list(factories)
        self._backend_index = 0
        self._preferred_index = 0
        self._left_preferred_at = None
        self._last_hang_index, self._last_hang_at = None, 0.0
        return self._start_backend()

    def _start_backend(self) -> str:
        while self._backend_index < len(self._backend_factories):
            worker = BackendWorker(self._backend_factories[self._backend_index], on_idle=self._on_backend_idle)
            if worker.start_error is None:
                old, self.worker = self.worker, worker
                if old is not None:
                    old.close()
                self._apply_voice_to_backend()
                worker.set_volume(self.volume)
                return worker.backend_name
            self.recovery_events.append(f"Backend failed to start: {worker.start_error}")
            self._backend_index += 1
        self.worker = None
        return "none"

    def _apply_voice_to_backend(self) -> None:
        if self.worker is not None:
            hints = ((self.system_voice_override,) if self.system_voice_override
                     else self.studio.get_active_voice().system_voice_hints)
            if hints:
                self.worker.select_voice(hints)

    def installed_voice_names(self) -> List[str]:
        return list(self.worker.voice_names) if self.worker is not None else []

    def _slot_available(self, voice) -> bool:
        names = self.installed_voice_names()
        if not names or not voice.system_voice_hints:
            return True
        primary = voice.system_voice_hints[0].lower()
        return any(primary in n.lower() for n in names)

    @property
    def backend_name(self) -> str:
        return self.worker.backend_name if self.worker is not None else "none"

    def _effective_pitch(self) -> int:
        return max(-10, min(10, self.studio.get_active_voice().pitch_offset + self.user_pitch))

    def adjust_pitch(self, step: int) -> str:
        with self._lock:
            self.user_pitch = max(-10, min(10, self.user_pitch + (1 if step > 0 else -1)))
            return f"Pitch {(self._effective_pitch() + 10) * 5} percent."

    def adjust_volume(self, step: int) -> str:
        with self._lock:
            self.volume = max(0, min(100, self.volume + (5 if step > 0 else -5)))
            if self.worker is not None:
                self.worker.set_volume(self.volume)
            return f"Volume {self.volume} percent."

    def switch_backends(self, factories) -> str:
        """Change speech driver (e.g. Windows voices -> Eloquence). Falls back if it fails to start."""
        with self._lock:
            self.system_voice_override = None
            return self.attach_backends(factories)

    def _effective_rate(self) -> int:
        mult = self.rate_multiplier or self.studio.get_active_voice().default_rate
        return rate_multiplier_to_sapi(mult)

    def _emit(self, rec: UtteranceRecord, pitch_delta: int = 0) -> None:
        if self.worker is None:
            return
        if not self.worker.is_healthy():
            self.recover_audio_or_synth("Synthesizer stopped responding")
            if self.worker is None:
                return
        pitch = max(-10, min(10, self._effective_pitch() + pitch_delta))
        self.worker.speak(rec.spoken_text, self._effective_rate(), pitch)

    def _on_backend_idle(self) -> None:
        with self._lock:
            self.current_utterance = None
            nxt = self._pop_deferred()
        if nxt is not None:
            self.speak(nxt.original_text, priority=nxt.priority, app_name=nxt.app_name)

    def _pop_deferred(self) -> Optional[UtteranceRecord]:
        if not self.deferred_queue:
            return None
        best = max(self.deferred_queue, key=lambda r: (r.priority, -r.utterance_id))
        self.deferred_queue.remove(best)
        return best

    def check_health(self) -> Optional[str]:
        """Watchdog tick: restart speech if the synthesizer hung. Returns a message if it recovered."""
        if self.worker is not None and not self.worker.is_healthy():
            return self.recover_audio_or_synth("Synthesizer hang detected by watchdog")
        return self.try_preferred_backend()

    # ---------------------------------------------------------------- speak
    def _record(self, norm, priority: SpeechPriority, status: UtteranceStatus, app_name: str) -> UtteranceRecord:
        rec = UtteranceRecord(
            utterance_id=self._next_id,
            original_text=norm.original_text,
            spoken_text=norm.spoken_text,
            priority=priority,
            status=status,
            voice_id=self.studio.active_voice_id,
            audio_device=self.active_audio_device,
            app_name=app_name,
        )
        self._next_id += 1
        self.history.append(rec)
        return rec

    def speak(
        self,
        text: str,
        priority: SpeechPriority = SpeechPriority.DIRECT_REQUEST,
        app_name: str = "",
        defer_if_busy: bool = False,
        pitch_delta: int = 0,
    ) -> UtteranceRecord:
        with self._lock:
            if not self.synth_healthy:
                self.recover_audio_or_synth("Synthesizer unresponsive before utterance")

            norm = self.lexicon.normalize(text, app_name=app_name, punctuation=self.punctuation,
                                          cap_cues=self.cap_cues, engine=self.backend_name)
            norm = NormalizedSpeech(norm.original_text,
                                    clean_for_speech(norm.spoken_text, long_numbers_as_digits=self.long_numbers_as_digits),
                                    norm.substitutions_applied)
            busy = self.current_utterance is not None and not self.paused
            if busy:
                current = self.current_utterance
                lower = priority < current.priority
                if lower or (defer_if_busy and priority == current.priority):
                    if self.lower_priority_policy == "review" and lower:
                        return self._record(norm, priority, UtteranceStatus.HELD_FOR_REVIEW, app_name)
                    rec = self._record(norm, priority, UtteranceStatus.DEFERRED, app_name)
                    self.deferred_queue.append(rec)
                    return rec
                current.status = UtteranceStatus.INTERRUPTED
                self.last_interrupted = current

            rec = self._record(norm, priority, UtteranceStatus.SPOKEN, app_name)
            self.current_utterance = rec
            self.last_spoken = rec
            self.paused = False
            self.history_review_index = None
            self._emit(rec, pitch_delta)
            return rec

    def finish_current(self) -> None:
        with self._lock:
            self.current_utterance = None

    def stop(self) -> None:
        # Silence first, without waiting for the lock: another thread may be in the middle of a slow speech
        # call or a voice restart, and Ctrl must still cut the voice off at once.
        w = self.worker
        if w is not None:
            w.cancel()
        with self._lock:
            if self.current_utterance is not None:
                self.current_utterance.status = UtteranceStatus.INTERRUPTED
                self.last_interrupted = self.current_utterance
                self.current_utterance = None
            self.paused = False
            if self.worker is not None:
                self.worker.cancel()

    def pause_or_resume(self) -> str:
        with self._lock:
            if self.current_utterance is None and not self.paused:
                return "Nothing is currently speaking."
            self.paused = not self.paused
            if self.worker is not None:
                (self.worker.pause if self.paused else self.worker.resume)()
            return "Speech paused." if self.paused else "Speech resumed."

    def repeat_last_spoken(self) -> Optional[UtteranceRecord]:
        last = self.last_spoken
        if last is None:
            return None
        return self.speak(last.original_text, priority=SpeechPriority.DIRECT_REQUEST, app_name=last.app_name)

    def repeat_interrupted(self) -> Optional[UtteranceRecord]:
        last = self.last_interrupted
        if last is None:
            return None
        return self.speak(last.original_text, priority=SpeechPriority.DIRECT_REQUEST, app_name=last.app_name)

    # -------------------------------------------------------------- recovery
    def reset_speech(self, preserve_state_cb: Optional[Callable[[], Dict[str, object]]] = None) -> Dict[str, object]:
        """Reset speech engine and audio routing while preserving active task, caret, and draft."""
        preserved = preserve_state_cb() if preserve_state_cb else {}
        with self._lock:
            self.current_utterance = None
            self.paused = False
            self.synth_healthy = True
            self.deferred_queue.clear()
            self.active_audio_device = self.fallback_audio_device
            self.studio.select_voice(self.studio.fallback_voice_id)
            self.system_voice_override = None
            if self._backend_factories:
                self._backend_index = 0
                self._start_backend()
            self.recovery_events.append("Speech engine reset; fallback voice & audio device active.")
        self.speak("Speech reset. Task and cursor preserved.", priority=SpeechPriority.URGENT_ALERT)
        return {
            "status": "reset_complete",
            "voice_id": self.studio.active_voice_id,
            "audio_device": self.active_audio_device,
            "preserved_state": preserved,
        }

    def handle_audio_device_drop(self, dropped_device: str) -> str:
        """Recover when a Bluetooth headset drops or audio routing changes (recreates the audio output)."""
        with self._lock:
            self.active_audio_device = self.fallback_audio_device
            self.studio.select_voice(self.studio.fallback_voice_id)
            if self._backend_factories:
                self._start_backend()
            msg = (f"Audio device '{dropped_device}' disconnected. Switched to {self.fallback_audio_device} "
                   f"with {self.studio.get_active_voice().display_name}.")
            self.recovery_events.append(msg)
            return msg

    def recover_audio_or_synth(self, reason: str) -> str:
        """Bring speech back after a hang. Never leaves the user silent if a voice that makes sound can start.

        1. A voice that hangs is first restarted as itself: a fresh copy usually works (for example after a
           Bluetooth headset reconnects).
        2. Only if the same voice hangs again within ``repeat_hang_window_s`` does Kasa move to the next one.
        3. Having left the chosen voice because of a hang, Kasa tries it again later (``check_health``).
        """
        with self._lock:
            self.synth_healthy = True
            self.active_audio_device = self.fallback_audio_device
            self.studio.select_voice(self.studio.fallback_voice_id)
            if self._backend_factories:
                now = time.monotonic()
                hung_index = self._backend_index
                again = (self._last_hang_index == hung_index
                         and now - self._last_hang_at < self.repeat_hang_window_s)
                self._last_hang_index, self._last_hang_at = hung_index, now
                # Abandon the hung worker (daemon thread) and start a fresh one.
                hung = self.worker
                self.worker = None
                if hung is not None:
                    hung.close()
                if again:
                    self._backend_index = (hung_index + 1) % len(self._backend_factories)
                if hung_index == self._preferred_index and self._backend_index != hung_index:
                    self._left_preferred_at = now  # left the chosen voice because it hung: try it again later
                self._start_backend()
                if self.worker is None and self._backend_factories:
                    self._backend_index = 0  # every voice failed to start: begin again from the top next time
            name = self.worker.backend_name if self.worker else "no audio backend"
            msg = f"Recovered from '{reason}' using {self.fallback_audio_device} ({name})."
            self.recovery_events.append(msg)
            return msg

    def try_preferred_backend(self) -> Optional[str]:
        """After a hang moved Kasa off the chosen voice, try the chosen voice again while nothing is speaking.
        Returns a message when it came back, else None. Called from check_health about once a second."""
        if self._left_preferred_at is None or self._backend_index == self._preferred_index:
            return None
        if time.monotonic() - self._left_preferred_at < self.retry_preferred_after_s:
            return None
        if self.current_utterance is not None:
            return None
        self._left_preferred_at = time.monotonic()  # whatever happens, wait before the next try
        factory = self._backend_factories[self._preferred_index]
        worker = BackendWorker(factory, on_idle=self._on_backend_idle)  # starts outside the lock
        if worker.start_error is not None:
            worker.close()
            return None
        with self._lock:
            old, self.worker = self.worker, worker
            self._backend_index = self._preferred_index
            self._left_preferred_at = None
            self._apply_voice_to_backend()
            worker.set_volume(self.volume)
        if old is not None:
            old.close()
        msg = f"Back on the chosen voice ({worker.backend_name})."
        self.recovery_events.append(msg)
        return msg

    # --------------------------------------------------------------- settings
    def adjust_rate(self, step: float) -> str:
        """step > 0 faster, < 0 slower; each call moves exactly one SAPI rate step (-10..10)."""
        with self._lock:
            current = self._effective_rate()
            new = max(-10, min(10, current + (1 if step > 0 else -1)))
            self.rate_multiplier = round(3 ** (new / 10.0), 3)
            return f"Rate {(new + 10) * 5} percent." + (" Maximum." if new == 10 else "")

    def select_preset(self, voice_id: str) -> str:
        with self._lock:
            v = self.studio.select_voice(voice_id)
            self.rate_multiplier = None
            self._apply_voice_to_backend()
            return v.display_name

    def cycle_preset(self) -> str:
        with self._lock:
            v = self.studio.cycle_voice(available=self._slot_available)
            self.rate_multiplier = None
            self.system_voice_override = None
            self._apply_voice_to_backend()
            return v.display_name

    def cycle_system_voice(self) -> str:
        """Step through every installed Windows voice, including ones no slot names."""
        with self._lock:
            names = self.installed_voice_names()
            if not names:
                return "No installed voices found."
            try:
                i = names.index(self.system_voice_override) + 1 if self.system_voice_override else 0
            except ValueError:
                i = 0
            self.system_voice_override = names[i % len(names)]
            self._apply_voice_to_backend()
            return f"{self.system_voice_override}. Voice {i % len(names) + 1} of {len(names)}."

    # ---------------------------------------------------------------- history
    def search_history(self, query: str) -> List[UtteranceRecord]:
        q = query.strip().lower()
        items = list(self.history)
        if not q:
            return items
        return [r for r in items if q in r.original_text.lower() or q in r.spoken_text.lower()]

    def review_history(self, step: int) -> str:
        """Step through past utterances (-1 = older, +1 = newer) without adding them to history."""
        with self._lock:
            items = [r for r in self.history if r.status != UtteranceStatus.DEFERRED]
            if not items:
                return "Speech history is empty."
            if self.history_review_index is None:
                self.history_review_index = len(items)
            self.history_review_index = max(0, min(len(items) - 1, self.history_review_index + step))
            rec = items[self.history_review_index]
            pos = self.history_review_index + 1
            text = f"{rec.original_text}. History {pos} of {len(items)}."
            if self.worker is not None:
                self.worker.speak(text, self._effective_rate(), self._effective_pitch())
            return text

    def drain_deferred(self) -> List[UtteranceRecord]:
        with self._lock:
            items = list(self.deferred_queue)
            self.deferred_queue.clear()
            return items
