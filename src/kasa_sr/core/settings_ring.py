"""Voice settings ring: Kasa+Ctrl+Left/Right picks a setting, Kasa+Ctrl+Up/Down changes it.

Settings: synthesizer (speech driver), voice, rate, pitch, volume, punctuation.
"""

from __future__ import annotations

from typing import Callable, List, Optional

from ..speech.ghana_lexicon import PunctuationLevel

ITEMS = ["synthesizer", "voice", "rate", "pitch", "volume", "punctuation"]


class SettingsRing:
    def __init__(
        self,
        engine,
        driver_names: Callable[[], List[str]],
        switch_driver: Callable[[str], str],
    ) -> None:
        self.engine = engine
        self.driver_names = driver_names
        self.switch_driver = switch_driver
        self.index = ITEMS.index("rate")

    @property
    def item(self) -> str:
        return ITEMS[self.index]

    def _value(self, item: Optional[str] = None) -> str:
        e = self.engine
        item = item or self.item
        if item == "synthesizer":
            return {"sapi5": "Windows voices", "eloquence": "Eloquence"}.get(e.backend_name, e.backend_name)
        if item == "voice":
            return e.system_voice_override or e.studio.get_active_voice().display_name
        if item == "rate":
            return f"{(e._effective_rate() + 10) * 5} percent"
        if item == "pitch":
            return f"{(e._effective_pitch() + 10) * 5} percent"
        if item == "volume":
            return f"{e.volume} percent"
        return e.punctuation.value

    def move(self, step: int) -> str:
        self.index = (self.index + (1 if step > 0 else -1)) % len(ITEMS)
        return f"{self.item.capitalize()}: {self._value()}"

    def change(self, step: int) -> str:
        e, item = self.engine, self.item
        if item == "rate":
            return e.adjust_rate(step)
        if item == "pitch":
            return e.adjust_pitch(step)
        if item == "volume":
            return e.adjust_volume(step)
        if item == "punctuation":
            levels = list(PunctuationLevel)
            e.punctuation = levels[(levels.index(e.punctuation) + (1 if step > 0 else -1)) % len(levels)]
            return f"Punctuation {e.punctuation.value}"
        if item == "voice":
            names = e.installed_voice_names()
            if not names:
                return "No voices available"
            current = e.system_voice_override
            i = names.index(current) if current in names else -1
            e.system_voice_override = names[(i + (1 if step > 0 else -1)) % len(names)]
            e._apply_voice_to_backend()
            return e.system_voice_override
        # synthesizer
        names = [n for n in self.driver_names() if n != "console"] or ["console"]
        current = e.backend_name
        i = names.index(current) if current in names else -1
        target = names[(i + (1 if step > 0 else -1)) % len(names)]
        started = self.switch_driver(target)
        label = {"sapi5": "Windows voices", "eloquence": "Eloquence"}
        if started != target:
            return f"{label.get(target, target)} could not start. Using {label.get(started, started)}."
        return label.get(started, started)
