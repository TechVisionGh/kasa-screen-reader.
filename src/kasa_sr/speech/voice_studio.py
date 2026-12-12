"""Ten named voice slots (5 male, 5 female) applied over the Windows voices installed on the PC.

Kasa ships no recorded or generated voice data: a screen reader must speak arbitrary
text, which recorded clips cannot do. Each slot names a preferred installed voice and rate.
Any other installed SAPI5 voice (OneCore, RHVoice, eSpeak NG, natural-voice adapters) can be
chosen directly with the system-voice picker.
"""

from __future__ import annotations

import math
import struct
import sys
import wave
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, List


class SpeechProfileKind(str, Enum):
    FAST_NAVIGATION = "fast_navigation"
    LONG_FORM_READING = "long_form_reading"
    LANGUAGE_SWITCHING = "language_switching"


@dataclass(frozen=True)
class StudioVoice:
    voice_id: str
    display_name: str
    locale: str
    timbre: str
    origin_type: str
    license_status: str
    base_pitch_hz: float
    default_rate: float
    max_verified_rate: float
    description: str
    is_ai_generated: bool = False  # Kasa bundles no generative voice model
    system_voice_hints: tuple = ()  # substrings of installed voice names, in preference order

    @property
    def pitch_offset(self) -> int:
        return max(-10, min(10, round((self.base_pitch_hz - 145.0) / 8.0)))


# Ten named slots (5 male, 5 female) from the user's 10-voice manifest, plus the Windows default.
# Each slot prefers one installed Windows voice; slots whose voice is not installed are skipped when cycling.
# Pitch is left natural (145 Hz = no shift): pitch-shifting real voices made them sound worse.
STUDIO_VOICES: List[StudioVoice] = [
    StudioVoice(
        voice_id="studio_kwame_gh_en", display_name="Kwame (male, David) - everyday", locale="en-US", timbre="Male",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.39, max_verified_rate=3.0,
        description="Everyday navigation, banking and Ghanaian English workplace terms.", system_voice_hints=('David', 'Guy', 'George', 'Mark'),
    ),
    StudioVoice(
        voice_id="studio_kofi_tech", display_name="Kofi (male, George, UK) - formal and banking", locale="en-GB", timbre="Male",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.39, max_verified_rate=3.0,
        description="Formal documents, banking, reports.", system_voice_hints=('George', 'Ryan', 'David'),
    ),
    StudioVoice(
        voice_id="slot_kojo_ie", display_name="Kojo (male, Sean, Ireland) - terminal and code", locale="en-IE", timbre="Male",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.39, max_verified_rate=3.0,
        description="Terminal, PowerShell, code and SQL review.", system_voice_hints=('Sean', 'Mark', 'David'),
    ),
    StudioVoice(
        voice_id="slot_yaw_in", display_name="Yaw (male, Ravi, India) - fast tables", locale="en-IN", timbre="Male",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.73, max_verified_rate=3.0,
        description="Fast table and datasheet scanning.", system_voice_hints=('Ravi', 'Prabhat', 'David'),
    ),
    StudioVoice(
        voice_id="slot_mensah_us", display_name="Mensah (male, Mark) - long-form reading", locale="en-US", timbre="Male",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.25, max_verified_rate=3.0,
        description="Long-form reading.", system_voice_hints=('Mark', 'Richard', 'James', 'David'),
    ),
    StudioVoice(
        voice_id="studio_abena_gh_en", display_name="Abena (female, Zira) - fast navigation", locale="en-US", timbre="Female",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.73, max_verified_rate=3.0,
        description="Fast navigation and menus.", system_voice_hints=('Zira', 'Aria', 'Jenny'),
    ),
    StudioVoice(
        voice_id="studio_ama_editorial", display_name="Ama (female, Hazel, UK) - documents and PDFs", locale="en-GB", timbre="Female",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.25, max_verified_rate=3.0,
        description="Editorial, PDF and long document reading.", system_voice_hints=('Hazel', 'Libby', 'Sonia', 'Zira'),
    ),
    StudioVoice(
        voice_id="slot_akua_gb", display_name="Akua (female, Susan, UK) - CRM and telecom", locale="en-GB", timbre="Female",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.39, max_verified_rate=3.0,
        description="Customer-facing, CRM and telecom workflows.", system_voice_hints=('Susan', 'Hazel', 'Zira'),
    ),
    StudioVoice(
        voice_id="slot_efua_au", display_name="Efua (female, Catherine, Australia) - Access and SQL", locale="en-AU", timbre="Female",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.39, max_verified_rate=3.0,
        description="Microsoft Access and SQL review.", system_voice_hints=('Catherine', 'Natasha', 'Zira'),
    ),
    StudioVoice(
        voice_id="slot_adwoa_in", display_name="Adwoa (female, Heera, India) - clear articulation", locale="en-IN", timbre="Female",
        origin_type="Slot over installed Windows voice (offline)", license_status="Uses voices already licensed with Windows; Kasa redistributes no voice data",
        base_pitch_hz=145.0, default_rate=1.39, max_verified_rate=3.0,
        description="Clear articulation.", system_voice_hints=('Heera', 'Neerja', 'Zira'),
    ),
    StudioVoice(
        voice_id="win_native_studio", display_name="Windows default voice (fallback)", locale="en-US",
        timbre="Neutral", origin_type="Windows default SAPI5 / OneCore voice, unmodified",
        license_status="OS-provided (Windows 10/11 built-in)", base_pitch_hz=145.0, default_rate=1.39,
        max_verified_rate=3.0, description="Whatever voice Windows uses by default; used after audio recovery.",
        system_voice_hints=(),
    ),
]


class VoiceStudioManager:
    """Manages the five voice presets, speech profiles, and fallback routing."""

    def __init__(self) -> None:
        self._voices: Dict[str, StudioVoice] = {v.voice_id: v for v in STUDIO_VOICES}
        self._order: List[str] = [v.voice_id for v in STUDIO_VOICES]
        self.active_voice_id: str = "studio_kwame_gh_en"
        self.fallback_voice_id: str = "win_native_studio"
        self.profiles: Dict[SpeechProfileKind, Dict[str, object]] = {
            SpeechProfileKind.FAST_NAVIGATION: {
                "voice_id": "studio_abena_gh_en",
                "rate": 2.2,
                "punctuation": "some",
            },
            SpeechProfileKind.LONG_FORM_READING: {
                "voice_id": "studio_ama_editorial",
                "rate": 1.15,
                "punctuation": "none",
            },
            SpeechProfileKind.LANGUAGE_SWITCHING: {
                "voice_id": "win_native_studio",
                "rate": 1.25,
                "punctuation": "some",
            },
        }
        self.is_windows = sys.platform == "win32"

    def list_voices(self) -> List[StudioVoice]:
        return [self._voices[vid] for vid in self._order]

    def get_active_voice(self) -> StudioVoice:
        return self._voices[self.active_voice_id]

    def select_voice(self, voice_id: str) -> StudioVoice:
        if voice_id not in self._voices:
            raise KeyError(f"Unknown studio voice: {voice_id}")
        self.active_voice_id = voice_id
        return self._voices[voice_id]

    def cycle_voice(self, available=None) -> StudioVoice:
        """Next slot; ``available(voice) -> bool`` skips slots whose Windows voice is not installed."""
        idx = self._order.index(self.active_voice_id)
        for step in range(1, len(self._order) + 1):
            next_id = self._order[(idx + step) % len(self._order)]
            if available is None or available(self._voices[next_id]):
                self.active_voice_id = next_id
                return self._voices[next_id]
        return self._voices[self.active_voice_id]

    def apply_profile(self, kind: SpeechProfileKind) -> Dict[str, object]:
        cfg = self.profiles[kind]
        self.active_voice_id = str(cfg["voice_id"])
        return dict(cfg)

    def render_studio_preview_wav(self, voice_id: str, output_path: Path, duration_s: float = 0.35) -> Path:
        """
        Render a short tone at the preset's base pitch. Used as an earcon/identification cue
        and for audio-routing checks; it is not speech. Speech is rendered by the backend.
        """
        voice = self._voices[voice_id]
        sample_rate = 22050
        n_samples = int(sample_rate * duration_s)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(output_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            frames = bytearray()
            f0 = voice.base_pitch_hz
            for i in range(n_samples):
                t = i / sample_rate
                env = min(1.0, t / 0.03) * min(1.0, (duration_s - t) / 0.05)
                val = (
                    0.55 * math.sin(2.0 * math.pi * f0 * t)
                    + 0.28 * math.sin(2.0 * math.pi * (2.0 * f0) * t)
                    + 0.12 * math.sin(2.0 * math.pi * (3.0 * f0) * t)
                ) * env * 0.45
                sample = max(-32767, min(32767, int(val * 32767)))
                frames.extend(struct.pack("<h", sample))
            wf.writeframes(bytes(frames))
        return output_path
