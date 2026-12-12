"""Keyboard layouts, remappable gestures, conflict detection, keyboard help, pass-through, and touch/mouse exploration."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Dict, List, Optional, Tuple


MOD_ORDER = ("Kasa", "Ctrl", "Alt", "Shift")


def canonical_gesture(gesture: str) -> str:
    """Order modifiers consistently so 'Shift+Kasa+r' == 'Kasa+Shift+R'."""
    parts = [p.strip() for p in gesture.split("+") if p.strip()]
    if not parts:
        return ""
    aliases = {"control": "Ctrl", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "kasa": "Kasa"}
    if len(parts) == 1:
        return aliases.get(parts[0].lower(), parts[0]).lower()
    *mods, key = parts
    norm_mods = {aliases.get(m.lower(), m) for m in mods}
    ordered = [m for m in MOD_ORDER if m in norm_mods] + sorted(m for m in norm_mods if m not in MOD_ORDER)
    return "+".join(ordered + [key]).lower()



class KeyboardLayout(str, Enum):
    DESKTOP = "desktop"
    LAPTOP = "laptop"


@dataclass
class GestureBinding:
    gesture: str
    command: str
    description: str
    layout: Optional[KeyboardLayout] = None  # None = shared across layouts


class InputManager:
    """Manages keymaps, conflict detection, keyboard help, pass-through, and touch/mouse exploration."""

    def __init__(self, layout: KeyboardLayout = KeyboardLayout.DESKTOP) -> None:
        self.layout = layout
        self.keyboard_help_mode = False
        self.pass_through_next = False
        self.bindings: Dict[str, GestureBinding] = {}
        self._handlers: Dict[str, Callable[..., str]] = {}
        self._load_default_bindings()

    def _load_default_bindings(self) -> None:
        defaults = [
            GestureBinding("Kasa+Space", "toggle_browse_focus", "Toggle between Browse mode and Focus mode"),
            GestureBinding("Kasa+Tab", "where_am_i", "Announce application, window, dialog, focused control, and position"),
            GestureBinding("Kasa+W", "what_changed", "Report recent UI, dialog, or status changes"),
            GestureBinding("Kasa+Backspace", "return_to_last_place", "Return to the previous verified focus/caret location"),
            GestureBinding("Kasa+1", "toggle_keyboard_help", "Toggle Keyboard Help mode"),
            GestureBinding("Kasa+F2", "pass_through_next", "Pass the next keystroke directly to the active application"),
            GestureBinding("Control", "stop_speech", "Stop speech immediately"),
            GestureBinding("Shift", "pause_resume_speech", "Pause or resume current speech (tap Shift)"),
            GestureBinding("Kasa+R", "repeat_last_spoken", "Repeat the last spoken item"),
            GestureBinding("Kasa+Ctrl+R", "repeat_interrupted", "Repeat the last interrupted speech item"),
            GestureBinding("Kasa+Alt+R", "reset_speech", "Reset speech engine while preserving task, caret, and draft"),
            GestureBinding("Kasa+V", "cycle_studio_voice", "Cycle through the 5 natural Studio Voices"),
            GestureBinding("Kasa+H", "open_speech_history", "Open searchable speech history review"),
            GestureBinding("Kasa+Shift+P", "read_paper", "One-command Read Paper camera capture and recognition"),
            GestureBinding("Kasa+O", "ocr_focused", "Run local OCR / description on focused control or region"),
            GestureBinding("Kasa+Shift+M", "toggle_private_mode", "Toggle Private Mode to suppress echoing protected input"),
            GestureBinding("Kasa+M", "sync_view_braille_speech", "Bring speech, braille, and magnifier view to the same place"),
            GestureBinding("Kasa+Alt+C", "toggle_screen_curtain", "Toggle Screen Curtain with accessible restore"),
            GestureBinding("Kasa+Shift+W", "review_chat_messages", "WhatsApp: inbox of messages received in this chat"),
            GestureBinding("Kasa+Alt+W", "chat_latest", "WhatsApp: read the newest received message"),
            GestureBinding("Kasa+Ctrl+W", "chat_toggle", "WhatsApp: automatic chat announcements on or off"),
            GestureBinding("Kasa+Ctrl+Shift+W", "chat_background", "WhatsApp: read chats while another app is in front"),
            GestureBinding("Kasa+Alt+H", "chat_history", "WhatsApp: recent chat announcements from every chat"),
            GestureBinding("Kasa+F1", "open_help_search", "Open searchable keyboard command help"),
            GestureBinding("Kasa+T", "read_window_title", "Read the title of the foreground window"),
            GestureBinding("Kasa+Shift+T", "time_and_battery", "Say the time, date and battery level"),
            GestureBinding("Kasa+Up", "say_focus", "Re-read the focused control"),
            GestureBinding("Kasa+Shift+Up", "speech_history_older", "Step back through speech history"),
            GestureBinding("Kasa+Shift+Down", "speech_history_newer", "Step forward through speech history"),
            GestureBinding("Kasa+PageUp", "speech_rate_up", "Speak faster"),
            GestureBinding("Kasa+PageDown", "speech_rate_down", "Speak slower"),
            GestureBinding("Kasa+P", "cycle_punctuation", "Cycle punctuation level: none, some, most, all"),
            GestureBinding("Kasa+4", "verify_amount", "Verify the amount in the focused field: words and digits"),
            GestureBinding("Kasa+F12", "log_barrier", "Log an accessibility barrier at this exact place"),
            GestureBinding("Kasa+Shift+F12", "log_barrier_sighted_help", "Log a barrier where sighted help was needed"),
            GestureBinding("Kasa+Q", "quit", "Exit Kasa Screen Reader"),
            GestureBinding("Kasa+U", "check_update", "Check for a Kasa update and install it"),
            GestureBinding("Kasa+2", "toggle_echo_characters", "Typing echo: speak each character on or off"),
            GestureBinding("Kasa+3", "toggle_echo_words", "Typing echo: speak each word on or off"),
            GestureBinding("Kasa+Shift+V", "cycle_system_voice", "Choose any voice of the current synthesizer"),
            GestureBinding("Kasa+Shift+D", "open_dictionary", "Open the pronunciation dictionary in Notepad"),
            GestureBinding("Kasa+Shift+O", "ocr_watch", "Keep reading new text in this window with OCR (on/off)"),
            GestureBinding("Kasa+Shift+Space", "remember_app_mode", "Always start this app in the current mode"),
            GestureBinding("Kasa+Shift+F", "excel_formula", "Excel: read the formula of the current cell"),
            GestureBinding("Kasa+Shift+R", "ai_recognize", "AI: find every button, field and text in this window"),
            GestureBinding("Kasa+Shift+I", "ai_describe", "AI: describe the focused item, image or window"),
            GestureBinding("Kasa+Shift+A", "ai_ask", "AI: ask a question about the screen"),
            GestureBinding("Kasa+Shift+L", "ai_accept_label", "Keep the suggested label for this control"),
            GestureBinding("Kasa+Shift+C", "ai_cloud_toggle", "Allow or stop cloud AI for this app"),
            GestureBinding("Kasa+Shift+K", "ai_set_key", "Enter a Claude or Gemini API key"),
            GestureBinding("Kasa+Alt+Up", "terminal_review_previous", "Terminal: previous output line"),
            GestureBinding("Kasa+Alt+Down", "terminal_review_next", "Terminal: next output line"),
            GestureBinding("Kasa+Alt+End", "terminal_review_last", "Terminal: last output line"),
            GestureBinding("Kasa+Ctrl+Right", "settings_ring_next", "Voice settings: next setting"),
            GestureBinding("Kasa+Ctrl+Left", "settings_ring_previous", "Voice settings: previous setting"),
            GestureBinding("Kasa+Ctrl+Up", "settings_ring_increase", "Voice settings: increase or next value"),
            GestureBinding("Kasa+Ctrl+Down", "settings_ring_decrease", "Voice settings: decrease or previous value"),
        ]
        for b in defaults:
            self.bindings[canonical_gesture(b.gesture)] = b

    def is_bound(self, gesture: str) -> bool:
        return canonical_gesture(gesture) in self.bindings

    def register_handler(self, command: str, handler: Callable[..., str]) -> None:
        self._handlers[command] = handler

    def remap_gesture(self, old_gesture: str, new_gesture: str, force: bool = False) -> Tuple[bool, str]:
        old_key = canonical_gesture(old_gesture)
        new_key = canonical_gesture(new_gesture)
        if old_key not in self.bindings:
            return False, f"Gesture '{old_gesture}' is not bound."
        if new_key in self.bindings and not force:
            existing = self.bindings[new_key]
            return False, f"Conflict: '{new_gesture}' is already bound to '{existing.command}' ({existing.description})."
        binding = self.bindings.pop(old_key)
        binding.gesture = new_gesture
        self.bindings[new_key] = binding
        return True, f"Remapped '{binding.command}' to '{new_gesture}'."

    def detect_conflicts(self) -> List[str]:
        seen_cmds: Dict[str, List[str]] = {}
        for g, b in self.bindings.items():
            seen_cmds.setdefault(b.command, []).append(b.gesture)
        return [
            f"Command '{cmd}' has multiple bindings: {', '.join(gestures)}"
            for cmd, gestures in seen_cmds.items()
            if len(gestures) > 1
        ]

    def search_help(self, query: str) -> List[GestureBinding]:
        q = query.strip().lower()
        if not q:
            return list(self.bindings.values())
        return [
            b for b in self.bindings.values()
            if q in b.gesture.lower() or q in b.command.lower() or q in b.description.lower()
        ]

    def process_gesture(self, gesture: str) -> str:
        if self.pass_through_next:
            self.pass_through_next = False
            return f"PASS_THROUGH:{gesture}"

        binding = self.bindings.get(canonical_gesture(gesture))
        if self.keyboard_help_mode:
            if canonical_gesture(gesture) == "kasa+1":
                self.keyboard_help_mode = False
                return "Keyboard help off."
            if binding:
                return f"{binding.gesture}: {binding.description} (command: {binding.command})"
            return f"{gesture}: unassigned."

        if not binding:
            return f"UNBOUND:{gesture}"

        if binding.command == "toggle_keyboard_help":
            self.keyboard_help_mode = not self.keyboard_help_mode
            return "Keyboard help on." if self.keyboard_help_mode else "Keyboard help off."
        if binding.command == "pass_through_next":
            self.pass_through_next = True
            return "Pass-through armed for next keystroke."

        handler = self._handlers.get(binding.command)
        if handler:
            return handler()
        return f"COMMAND:{binding.command}"

    def handle_touch_or_mouse_explore(
        self,
        x: int,
        y: int,
        hit_test: Callable[[int, int], Optional[str]],
        interrupt_speech: Callable[[], None],
        speak: Callable[[str], None],
    ) -> Optional[str]:
        """Touch/mouse exploration must interrupt current speech and respond promptly to the hovered item."""
        item_label = hit_test(x, y)
        if item_label:
            interrupt_speech()
            speak(item_label)
        return item_label
