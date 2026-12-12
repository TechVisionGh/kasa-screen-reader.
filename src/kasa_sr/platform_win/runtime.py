"""Live Windows screen reader runtime.

Threads (each isolated so a slow part cannot freeze another):
  main        – low-level keyboard hook + message pump (never speaks, never calls UIA)
  dispatcher  – runs commands produced by key chords
  focus       – UI Automation focus/value watcher (COM MTA); hung apps stall only this thread
  speech      – SAPI5 backend inside BackendWorker
  watchdog    – restarts speech if the synthesizer hangs
"""

from __future__ import annotations

import queue
import re
import sys
import threading
import time
import traceback
from typing import TYPE_CHECKING, Optional

from ..core.event_pipeline import AccessibilityEvent, EventType
from ..core.models import AccessibleNode, CursorKind, Role
from ..core.screen_diff import new_lines, split_lines
from ..core.typing_echo import TypingEcho, speakable_char, speakable_text
from ..reading.browse_buffer import FOCUS_MODE_KINDS, hint_for
from ..speech.speech_engine import SpeechPriority
from .keyboard_hook import KASA_KEY_CHOICES, VK_CAPITAL, VK_INSERT, ChordTracker

if TYPE_CHECKING:  # pragma: no cover
    from ..__main__ import KasaScreenReader

_VALUE_ROLES = {Role.SLIDER, Role.COMBOBOX, Role.PROGRESS, Role.EDIT}
_TEXT_ROLES = {Role.EDIT, Role.DOCUMENT, Role.COMBOBOX, Role.TERMINAL} if hasattr(Role, "TERMINAL") else \
    {Role.EDIT, Role.DOCUMENT, Role.COMBOBOX}



# Key actions handled on their own thread so they always work at once.
URGENT_ACTIONS = frozenset({"stop_speech", "pause_resume_speech"})

class WindowsRuntime:  # pragma: no cover - drives real Windows APIs
    def __init__(self, sr: "KasaScreenReader", log=None) -> None:
        self.sr = sr
        self.log = log or (lambda msg: None)
        self._stop = threading.Event()
        self._commands: "queue.Queue[tuple]" = queue.Queue()
        self._urgent: "queue.Queue[str]" = queue.Queue()
        self._last_window = ""
        self.hook = None
        self._wake = threading.Event()  # set on every key so focus is checked immediately
        self._caret_requests: "queue.Queue[int]" = queue.Queue()
        self.echo = TypingEcho(sr.settings.echo_characters, sr.settings.echo_words)
        # Browse mode state. Written by the focus thread, read by the keyboard hook (simple attributes).
        self.mode = "app"          # "browse" | "focus" (inside a web page) | "app"
        self.buffer = None         # BrowseBuffer of the current page
        self._uia_requests: "queue.Queue[tuple]" = queue.Queue()
        self._char_pos = -1
        self._override_text: Optional[str] = None
        sr.typing_echo = self.echo

    # ------------------------------------------------------------------ helpers
    def say(self, text: str, priority: SpeechPriority = SpeechPriority.DIRECT_REQUEST, app: str = "") -> None:
        if text:
            # A single capital letter is spoken at a higher pitch, so "A" and "a" sound different.
            delta = self.sr.speech.capital_pitch if (len(text) == 1 and text.isupper()) else 0
            self.sr.speech.speak(text, priority=priority, app_name=app, pitch_delta=delta)

    def _register_runtime_handlers(self) -> None:
        im = self.sr.input_manager
        im.register_handler("quit", self._quit)
        im.register_handler("read_window_title", self._read_window_title)
        im.register_handler("toggle_browse_focus", self._toggle_mode_request)
        im.register_handler("ocr_focused", self._ocr_review_request)
        im.register_handler("ocr_watch", self._ocr_watch_toggle)
        im.register_handler("remember_app_mode", self._remember_app_mode)
        im.register_handler("excel_formula", self._excel_formula)
        im.register_handler("ai_recognize", lambda: self._ai_start(self._ai_recognize, "Looking at the screen."))
        im.register_handler("ai_describe", lambda: self._ai_start(self._ai_describe, "Describing."))
        im.register_handler("ai_ask", lambda: self._ai_start(self._ai_ask, ""))
        im.register_handler("ai_accept_label", self._ai_accept_label)
        im.register_handler("ai_cloud_toggle", self._ai_cloud_toggle)
        im.register_handler("ai_set_key", lambda: self._ai_start(self._ai_set_key, ""))
        im.register_handler("open_speech_history", lambda: (
            "Use Kasa plus Shift plus Up arrow and Down arrow to step through speech history."))
        # These features exist only as tested models so far. In the live reader they must never claim
        # to have done something they did not do (for example, darkening the screen for privacy).
        im.register_handler("check_update", self._update_request)
        im.register_handler("review_chat_messages", lambda: self._chat_request("inbox"))
        im.register_handler("chat_latest", lambda: self._chat_request("latest"))
        im.register_handler("chat_history", lambda: self._chat_request("history"))
        im.register_handler("chat_toggle", lambda: self._chat_toggle("chat_announcements", "WhatsApp announcements"))
        im.register_handler("chat_background", lambda: self._chat_toggle("chat_background",
                                                                         "WhatsApp reading in the background"))
        im.register_handler("describe_chat_media", lambda: self._ai_start(self._ai_describe, "Describing."))
        not_yet = {
            "toggle_screen_curtain": "Screen curtain is not available in this build yet. The screen is still visible.",
            "read_paper": "Read Paper camera capture is not available in this build yet.",
            "sync_view_braille_speech": "Braille and magnifier are not connected in this build yet.",
        }
        for cmd, msg in not_yet.items():
            im.register_handler(cmd, lambda m=msg: m)

    # ------------------------------------------------------------------ updates
    def _update_check_later(self) -> None:
        def run():
            time.sleep(8)  # after "Kasa ready" and the first announcement
            try:
                from .. import __version__
                from ..core.updater import check
                info = check(__version__)
            except Exception as exc:
                self.log(f"update check skipped: {type(exc).__name__}")
                return
            if info:
                self._update = info
                self.sr.speech.speak(f"Kasa version {info.version} is available. Press Kasa plus U to update.",
                                     priority=SpeechPriority.KEYBOARD_NAV, defer_if_busy=True)
        threading.Thread(target=run, name="kasa-update-check", daemon=True).start()

    def _update_request(self) -> str:
        def run():
            from .. import __version__
            from ..core import updater
            try:
                info = getattr(self, "_update", None) or updater.check(__version__)
            except Exception:
                self.say("Could not check for updates. Check the internet connection.", SpeechPriority.DIRECT_REQUEST)
                return
            if not info:
                self.say(f"Kasa is up to date, version {__version__}.", SpeechPriority.DIRECT_REQUEST)
                return
            self.say(f"Downloading Kasa {info.version}. Please wait.", SpeechPriority.DIRECT_REQUEST)
            try:
                path = updater.download(info)
            except Exception as exc:
                self.log(f"update download failed: {exc}")
                self.say("The update could not be downloaded. Kasa was not changed.", SpeechPriority.DIRECT_REQUEST)
                return
            self.say("Installing the update. Kasa will start again by itself.", SpeechPriority.DIRECT_REQUEST)
            time.sleep(2.5)
            updater.install(path)  # the installer closes this Kasa and starts the new one
        threading.Thread(target=run, name="kasa-update", daemon=True).start()
        return ""

    # ------------------------------------------------------------------ WhatsApp
    def _chat_request(self, cmd: str) -> str:
        chat = getattr(self, "chat", None)
        if chat is None:
            return "WhatsApp support is not running."
        chat.request(cmd)
        return ""

    def _chat_toggle(self, key: str, label: str) -> str:
        value = not getattr(self.sr.settings, key)
        setattr(self.sr.settings, key, value)
        if getattr(self, "chat", None) is not None:
            self.chat.tracker.reset()  # what is on screen now counts as read: no burst of old messages
        return f"{label} {'on' if value else 'off'}."

    def _chat_speak(self, text: str, urgent: bool) -> None:
        self.sr.speech.speak(text, priority=SpeechPriority.KEYBOARD_NAV, app_name="WhatsApp",
                             defer_if_busy=not urgent)

    def _show_lines(self, title: str, lines: list) -> None:
        """A list you arrow through (Escape to finish): chat inbox, recent announcements."""
        from ..reading.browse_buffer import TEXT, BrowseBuffer, BrowseItem
        if self.mode != "ocr":
            self._before_ocr = (self.mode, self.buffer)
        self.buffer = BrowseBuffer([BrowseItem(TEXT, ln, key=str(i)) for i, ln in enumerate(lines)], title=title)
        self.mode = "ocr"
        self.say(f"{title}, {len(lines)} items, newest first. Arrows to read, Escape to finish. {lines[0]}",
                 SpeechPriority.DIRECT_REQUEST)

    def _intercept_key(self, vk: int, mods) -> Optional[str]:
        """Runs in the keyboard hook: must only read flags. WhatsApp keys that Kasa handles itself."""
        if not getattr(self, "_wa_active", False) or self.mode == "ocr":
            return None
        chat = getattr(self, "chat", None)
        if vk == 0x1B and not mods and getattr(self, "_wa_composer", False) and chat is not None and chat.rows:
            return "chat:focus_messages"   # Escape in the message box: go to the messages, keep the chat open
        if vk == 0x57 and mods == {"Ctrl"}:
            return "chat:close_chat"       # Ctrl+W: close the chat
        return None

    def _read_window_title(self) -> str:
        from .uia_adapter import foreground_window_title
        return foreground_window_title() or "No window title."

    def _quit(self) -> str:
        self._stop.set()
        if self.hook is not None:
            self.hook.stop()
        return "Kasa Screen Reader exiting."

    # ---------------------------------------------------------------- keyboard
    def _on_key_event(self, gesture: Optional[str], action: Optional[str]) -> None:
        # Called inside the hook callback: enqueue only.
        self._last_key_time = time.monotonic()
        if action and action.startswith("nav:"):
            self._last_nav_key = self._last_key_time  # lets the reader look for focus hidden inside a host window
            try:
                self._last_nav_vk = int(action.split(":")[1])
            except ValueError:
                pass
        if action in URGENT_ACTIONS and not gesture:
            self._urgent.put(action)  # Ctrl and Shift act at once, even while a slow command is running
        else:
            self._commands.put((gesture, action))
        self._wake.set()

    def _focus_state(self):
        node = self.sr.place_tracker.get_cursor(CursorKind.FOCUS)
        protected = bool(node and node.is_protected) or self.sr.security.private_mode
        editable = bool(node and node.role in _TEXT_ROLES)
        return protected, editable

    def _handle_typing(self, action: str) -> None:
        protected, editable = self._focus_state()
        if action.startswith("char:"):
            if self.sr.settings.interrupt_on_typing:
                self.sr.speech.stop()  # you are typing: stop reading the long message, like NVDA does
            res = self.echo.on_char(action[5:], protected=protected)
        else:
            parts = action.split(":")
            res = self.echo.on_nav(int(parts[1]), ctrl=len(parts) > 2, protected=protected, editable=editable)
        if res.speak:
            self.say(res.speak, SpeechPriority.KEYBOARD_NAV)
        if res.caret_unit is not None:
            self._caret_requests.put(res.caret_unit)
            self._wake.set()

    def _urgent_worker(self) -> None:
        """Stop and pause speech on their own thread: never queued behind OCR, AI or a slow program."""
        while not self._stop.is_set():
            try:
                action = self._urgent.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if action == "stop_speech":
                    self.sr.speech.stop()
                elif action == "pause_resume_speech":
                    self.sr.speech.pause_or_resume()
            except Exception:
                self.log("urgent key error:\n" + traceback.format_exc())

    def _dispatcher(self) -> None:
        while not self._stop.is_set():
            try:
                gesture, action = self._commands.get(timeout=0.1)
            except queue.Empty:
                continue
            if self.sr.settings.debug_log and (gesture or (action and not action.startswith("char:"))):
                self.log(f"key gesture={gesture} action={action} mode={self.mode}")
            try:
                if action == "stop_speech":
                    self.sr.speech.stop()
                elif action == "pause_resume_speech":
                    self.sr.speech.pause_or_resume()
                elif action == "toggle_capslock":
                    self.hook.send_key(VK_CAPITAL)
                    time.sleep(0.05)
                    self.say(f"Caps lock {'on' if self._capslock_on() else 'off'}", SpeechPriority.KEYBOARD_NAV)
                elif action == "send_insert":
                    self.hook.send_key(VK_INSERT)
                elif action and action.startswith(("char:", "nav:")):
                    self._handle_typing(action)
                if gesture and gesture.startswith("chat:"):
                    self._chat_request(gesture[5:])
                elif gesture and gesture.startswith("browse:"):
                    self._handle_browse(gesture[7:])
                elif gesture:
                    result = self.sr.input_manager.process_gesture(gesture)
                    self._speak_result(result)
            except Exception:
                self.log("dispatcher error:\n" + traceback.format_exc())

    # ------------------------------------------------------------- browse mode
    def _request(self, *req) -> None:
        self._uia_requests.put(req)
        self._wake.set()

    def _toggle_mode_request(self) -> str:
        if self.mode == "app":
            node = self._focus_node()
            if getattr(self, "_suppressed_doc", None) is not None and node is not None:
                # Browse mode on request in an app that normally runs without it (e.g. read a WhatsApp chat).
                self._forced_browse_app = node.app_name
                self._request("force_browse")
                return "Browse mode."
            return "Not in a web page."
        self._request("toggle_mode")
        return ""

    # ------------------------------------------------------------------ OCR
    def _get_ocr(self):
        if getattr(self, "_ocr", None) is None:
            from ..vision_comm.windows_ocr import WindowsOcr
            self._ocr = WindowsOcr()
        return self._ocr

    def _ocr_review_request(self) -> str:
        threading.Thread(target=self._ocr_review, name="kasa-ocr", daemon=True).start()
        return "Reading screen."

    def _ocr_review(self) -> None:
        from ..reading.browse_buffer import TEXT, BrowseBuffer, BrowseItem
        from ..vision_comm.windows_ocr import foreground_window_rect
        try:
            hwnd, x, y, w, h = foreground_window_rect()
            lines = self._get_ocr().recognize(x, y, w, h)
        except Exception as exc:
            self.log("OCR failed:\n" + traceback.format_exc())
            self.say(f"OCR failed: {exc}", SpeechPriority.DIRECT_REQUEST)
            return
        if not lines:
            self.say("No text found.", SpeechPriority.DIRECT_REQUEST)
            return
        items = [BrowseItem(TEXT, ln.text, key=str(i), handle=ln.center) for i, ln in enumerate(lines)]
        if self.mode != "ocr":
            self._before_ocr = (self.mode, self.buffer)
        self.buffer = BrowseBuffer(items, title="OCR")
        self.mode = "ocr"
        self.say(f"OCR, {len(items)} lines. Arrows to read, Enter to click, Escape to finish. {items[0].name}",
                 SpeechPriority.DIRECT_REQUEST)

    def _leave_ocr(self) -> None:
        self.mode, self.buffer = getattr(self, "_before_ocr", ("app", None))

    def _ocr_watch_toggle(self) -> str:
        if getattr(self, "_ocr_watch_hwnd", None):
            self._ocr_watch_hwnd = None
            return "Automatic screen reading off."
        from ..vision_comm.windows_ocr import foreground_window_rect
        self._ocr_watch_hwnd = foreground_window_rect()[0]
        threading.Thread(target=self._ocr_watch_loop, name="kasa-ocr-watch", daemon=True).start()
        return "Automatic screen reading on. New text in this window will be read."

    def _ocr_watch_loop(self) -> None:
        """For programs with no accessible text (PuTTY, mintty, 3270 emulators, remote desktop)."""
        from ..vision_comm.windows_ocr import foreground_window_rect
        previous: list = []
        target = self._ocr_watch_hwnd
        while not self._stop.is_set() and self._ocr_watch_hwnd == target:
            try:
                hwnd, x, y, w, h = foreground_window_rect()
                if hwnd == target:
                    current = [ln.text for ln in self._get_ocr().recognize(x, y, w, h)]
                    if previous:
                        fresh = new_lines(previous, current, limit=8)
                        if fresh:
                            self.sr.terminal.append_output_lines(fresh)
                            self.sr.speech.speak("\n".join(fresh), priority=SpeechPriority.BACKGROUND)
                    previous = current
            except Exception:
                self.log("OCR watch error:\n" + traceback.format_exc())
                time.sleep(3)
            self._stop.wait(1.5)

    # ------------------------------------------------------- automatic image descriptions
    def _describe_image_later(self, key: str, name: str, bounds, app: str, protected: bool,
                              element=None, delay: float = 0.0) -> None:
        """Images get described as you reach them: no key to press (see ai/auto_image.py)."""
        from ..ai.auto_image import DescriptionCache, needs_description
        if not self.sr.settings.auto_describe_images or protected or not needs_description(name):
            return
        self._image_target = key
        cache = self.__dict__.setdefault("_img_cache", DescriptionCache())
        hit = cache.get(key)
        if hit:
            self.sr.speech.speak(hit, priority=SpeechPriority.KEYBOARD_NAV, app_name=app, defer_if_busy=True)
            return
        if getattr(self, "_img_busy", False):
            return  # one picture at a time; moving on cancels interest in the old one
        self._img_busy = True
        threading.Thread(target=self._describe_image, args=(key, bounds, app, element, delay, cache),
                         name="kasa-image", daemon=True).start()

    def _describe_image(self, key, bounds, app, element, delay, cache) -> None:
        from ..ai.auto_image import PROMPT_AUTO_IMAGE, ocr_sentence, tidy_description
        try:
            if delay:
                time.sleep(delay)  # browse mode: let the page scroll the picture into view
            if self._image_target != key:
                return
            if element is not None:
                r = element.CurrentBoundingRectangle
                bounds = (r.left, r.top, r.right - r.left, r.bottom - r.top)
            x, y, w, h = bounds
            if w < 24 or h < 24:
                return  # icons and spacers: nothing worth describing
            ocr = self._get_ocr()
            png, _ = ocr.capture_png(x, y, w, h)
            provider = self._router().choose(app, False, self.sr.security.private_mode)
            text = ""
            if provider is not None:
                try:
                    text = tidy_description(provider.ask(PROMPT_AUTO_IMAGE, png))
                except Exception as exc:
                    self.log(f"image description by {provider.name} failed: {exc}")
            if not text:
                text = ocr_sentence(" ".join(ln.text for ln in ocr.recognize(x, y, w, h)[:12]))
            if text:
                cache.put(key, text)
                if self._image_target == key:
                    self.sr.speech.speak(text, priority=SpeechPriority.KEYBOARD_NAV, app_name=app, defer_if_busy=True)
        except Exception:
            self.log("image description failed:\n" + traceback.format_exc())
        finally:
            self._img_busy = False

    # ------------------------------------------------------------------- AI
    def _router(self):
        from ..ai.providers import AIRouter
        st = self.sr.settings
        if getattr(self, "_ai_router", None) is None:
            self._ai_router = AIRouter(cloud_apps=st.ai_cloud_apps, cloud_provider=st.ai_cloud_provider,
                                       claude_model=st.ai_claude_model, gemini_model=st.ai_gemini_model,
                                       ollama_model=st.ai_ollama_model)
        self._ai_router.cloud_apps = st.ai_cloud_apps
        self._ai_router.cloud_provider = st.ai_cloud_provider
        return self._ai_router

    def _focus_node(self):
        return self.sr.place_tracker.get_cursor(CursorKind.FOCUS)

    def _ai_start(self, fn, message: str) -> str:
        threading.Thread(target=self._ai_guard, args=(fn,), name="kasa-ai", daemon=True).start()
        return message

    def _ai_guard(self, fn) -> None:
        try:
            fn()
        except Exception as exc:
            self.log("AI error:\n" + traceback.format_exc())
            self.say(f"AI could not finish: {exc}", SpeechPriority.DIRECT_REQUEST)

    def _ai_provider(self):
        node = self._focus_node()
        app = node.app_name if node else ""
        protected = bool(node and node.is_protected)
        return self._router().choose(app, protected, self.sr.security.private_mode), app

    def _window_shot(self):
        from ..vision_comm.windows_ocr import foreground_window_rect
        _, x, y, w, h = foreground_window_rect()
        png, scale = self._get_ocr().capture_png(x, y, w, h)
        return png, scale, x, y, int(w * scale), int(h * scale)

    def _show_text_for_review(self, title: str, text: str) -> None:
        """Long AI answers: spoken, and kept as lines you can arrow through (Escape to finish)."""
        from ..reading.browse_buffer import TEXT, BrowseBuffer, BrowseItem
        import re as _re
        lines = [ln.strip() for ln in _re.split(r"(?<=[.!?])\s+|\n+", text) if ln.strip()]
        if not lines:
            self.say("No answer.", SpeechPriority.DIRECT_REQUEST)
            return
        if self.mode != "ocr":
            self._before_ocr = (self.mode, self.buffer)
        self.buffer = BrowseBuffer([BrowseItem(TEXT, ln, key=str(i)) for i, ln in enumerate(lines)], title=title)
        self.mode = "ocr"
        self.say(text, SpeechPriority.DIRECT_REQUEST)

    def _ai_describe(self) -> None:
        from ..ai.providers import PROMPT_DESCRIBE
        provider, _ = self._ai_provider()
        node = self._focus_node()
        if provider is None:
            # No model: describe with what Windows OCR can see.
            from ..vision_comm.windows_ocr import foreground_window_rect
            _, x, y, w, h = foreground_window_rect()
            text = " ".join(ln.text for ln in self._get_ocr().recognize(x, y, w, h)[:25])
            self._show_text_for_review("Text on screen", text or "No text found. Install a local AI model or "
                                       "allow cloud AI for this app to get descriptions.")
            return
        if node is not None and node.bounds and node.bounds.width > 20 and node.bounds.height > 20:
            b = node.bounds
            png, _ = self._get_ocr().capture_png(b.left, b.top, b.width, b.height)
        else:
            png = self._window_shot()[0]
        answer = provider.ask(PROMPT_DESCRIBE, png)
        self._show_text_for_review("Description", f"{answer} (from {provider.name})")

    def _ai_recognize(self) -> None:
        """Screen recognition: turn a window that exposes nothing into buttons, fields and text you can use."""
        from ..ai.providers import parse_elements, prompt_recognize
        from ..reading.browse_buffer import (BUTTON, CHECKBOX, COMBO, EDIT, GRAPHIC, HEADING, LINK, RADIO, TEXT,
                                             BrowseBuffer, BrowseItem)
        provider, _ = self._ai_provider()
        if provider is None:
            self._ocr_review()  # no model available: OCR text is the best we can do
            return
        png, scale, x, y, iw, ih = self._window_shot()
        elements = parse_elements(provider.ask(prompt_recognize(iw, ih), png), scale, x, y)
        if not elements:
            self.say("The AI found nothing it could describe.", SpeechPriority.DIRECT_REQUEST)
            return
        kinds = {"button": BUTTON, "link": LINK, "edit": EDIT, "checkbox": CHECKBOX, "radio": RADIO,
                 "combo": COMBO, "heading": HEADING, "image": GRAPHIC, "tab": BUTTON, "menu": BUTTON}
        items = [BrowseItem(kinds.get(e.kind, TEXT), e.label, key=str(i), handle=e.center)
                 for i, e in enumerate(elements)]
        if self.mode != "ocr":
            self._before_ocr = (self.mode, self.buffer)
        self.buffer = BrowseBuffer(items, title="Screen recognition")
        self.mode = "ocr"
        self.say(f"Screen recognition by {provider.name}: {len(items)} items. Arrows to read, letters to jump, "
                 f"Enter to click. Positions are estimated. {items[0].speech()}", SpeechPriority.DIRECT_REQUEST)

    def _ask_user(self, message: str, title: str = "Kasa") -> str:
        """An ordinary Windows input box (readable with Kasa). Returns '' if cancelled."""
        import subprocess
        script = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
                  "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                  f"[Microsoft.VisualBasic.Interaction]::InputBox('{message.replace(chr(39), '')}', "
                  f"'{title.replace(chr(39), '')}', '')")
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, timeout=600,
                             creationflags=0x08000000)
        return out.stdout.decode("utf-8", "replace").strip()

    def _ai_ask(self) -> None:
        from ..ai.providers import PROMPT_ASK
        provider, app = self._ai_provider()
        if provider is None:
            self.say("No AI is available. Install Ollama with a vision model, or allow cloud AI for this app with "
                     "Kasa plus Shift plus C.", SpeechPriority.DIRECT_REQUEST)
            return
        png = self._window_shot()[0]  # take the picture before the question box covers the screen
        question = self._ask_user("Ask about the screen:", "Kasa AI")
        if not question:
            self.say("Cancelled.", SpeechPriority.DIRECT_REQUEST)
            return
        self.say("Thinking.", SpeechPriority.DIRECT_REQUEST)
        answer = provider.ask(PROMPT_ASK + question, png)
        self._show_text_for_review("Answer", f"{answer} (from {provider.name})")

    def _suggest_label(self, node: AccessibleNode) -> None:
        """Unlabelled button or field: guess a label (AI if available, else nearby OCR text)."""
        from ..ai.providers import PROMPT_LABEL, clean_label
        b = node.bounds
        if b is None or b.width < 4 or b.height < 4:
            return
        guess = ""
        provider, _ = self._ai_provider()
        try:
            if provider is not None:
                pad = 40
                png, _ = self._get_ocr().capture_png(b.left - pad, b.top - pad, b.width + 2 * pad, b.height + 2 * pad)
                guess = clean_label(provider.ask(PROMPT_LABEL, png))
            else:
                lines = self._get_ocr().recognize(max(0, b.left - 300), max(0, b.top - 30), b.width + 320, b.height + 40)
                near = sorted(lines, key=lambda ln: abs((ln.y + ln.height // 2) - (b.top + b.height // 2))
                              + max(0, b.left - (ln.x + ln.width)) // 4)
                guess = near[0].text[:60] if near else ""
        except Exception:
            self.log("label suggestion failed:\n" + traceback.format_exc())
        if guess and self._focus_node() is node:
            self._pending_label = (node, guess)
            self.say(f"Possibly {guess}. Kasa plus Shift plus L to keep this label.", SpeechPriority.BACKGROUND)

    def _ai_accept_label(self) -> str:
        pending = getattr(self, "_pending_label", None)
        if not pending:
            return "No suggested label."
        node, label = pending
        self.sr.settings.custom_labels.setdefault(node.app_name, {})[node.label_key()] = label
        self._pending_label = None
        return f"Label {label} saved for {node.app_name}."

    def _ai_cloud_toggle(self) -> str:
        node = self._focus_node()
        app = node.app_name if node else ""
        if not app:
            return "No application."
        apps = self.sr.settings.ai_cloud_apps
        if app in apps:
            apps.remove(app)
            return f"Cloud AI off for {app}. Only local AI will be used."
        apps.append(app)
        provider = self.sr.settings.ai_cloud_provider
        from ..ai.providers import load_key
        note = "" if load_key(provider) else " No API key yet: press Kasa plus Shift plus K."
        return (f"Cloud AI on for {app}. Screenshots of {app} will be sent to {provider.title()} when you use AI "
                f"commands. Password fields are never sent. Only do this if your employer allows it.{note}")

    def _ai_set_key(self) -> None:
        from ..ai.providers import save_key
        provider = self._ask_user("Which AI service? Type claude or gemini:", "Kasa AI").lower().strip()
        if provider not in ("claude", "gemini"):
            self.say("Cancelled. Type claude or gemini.", SpeechPriority.DIRECT_REQUEST)
            return
        previous = self.sr.security.private_mode
        self.sr.security.private_mode = True  # never echo the key aloud while it is typed
        try:
            key = self._ask_user(f"Paste your {provider.title()} API key:", "Kasa AI")
        finally:
            self.sr.security.private_mode = previous
        if not key:
            self.say("Cancelled.", SpeechPriority.DIRECT_REQUEST)
            return
        save_key(provider, key)
        self.sr.settings.ai_cloud_provider = provider
        self.say(f"{provider.title()} key saved in Windows Credential Manager.", SpeechPriority.DIRECT_REQUEST)

    def _remember_app_mode(self) -> str:
        node = self.sr.place_tracker.get_cursor(CursorKind.FOCUS)
        app = node.app_name if node else ""
        if not app:
            return "No application."
        mode = self.mode if self.mode in ("browse", "focus") else "app"
        self.sr.settings.per_app_mode[app] = mode
        words = {"browse": "browse mode", "focus": "focus mode", "app": "without browse mode"}
        return f"{app} will always start in {words[mode]}."

    def _excel_formula(self) -> str:
        try:
            import pythoncom  # type: ignore
            pythoncom.CoInitialize()
        except Exception:
            pass
        from ..enterprise.office_com import excel_formula
        return excel_formula()

    def _handle_browse(self, cmd: str) -> None:
        """Runs on the dispatcher thread: movement uses the buffer only (fast, no UI Automation)."""
        if cmd == "escape" and self.mode == "ocr":
            self._leave_ocr()
            self.say("OCR finished.", SpeechPriority.KEYBOARD_NAV)
            return
        if cmd in ("enter", "space") and self.mode == "ocr":
            item = self.buffer.current if self.buffer else None
            if item is not None and item.handle:
                from ..vision_comm.windows_ocr import click_at
                self._leave_ocr()
                click_at(*item.handle)
                self.say(f"Clicked {item.name}", SpeechPriority.KEYBOARD_NAV)
            return
        if cmd == "escape":
            self.mode = "browse"
            self._request("sync")
            self.say("Browse mode", SpeechPriority.KEYBOARD_NAV)
            return
        b = self.buffer
        if b is None or not b.items:
            self._request("refresh")
            self.say("Page is still loading.", SpeechPriority.KEYBOARD_NAV)
            return
        shift = cmd.startswith("shift+")
        key = cmd.split("+")[-1]
        item, text = None, ""
        if key in ("down", "up", "pagedown", "pageup"):
            item, text = b.move({"down": 1, "up": -1, "pagedown": 10, "pageup": -10}[key])
            if item is None and key in ("down", "pagedown") and self.mode == "browse":
                self._request("refresh_more")  # feeds load more posts as the page scrolls
        elif key == "top":
            item, text = b.top()
        elif key == "bottom":
            item, text = b.bottom()
        elif key in ("left", "right"):
            words = b.current.speech() if b.current else ""
            if words:
                self._char_pos = max(0, min(len(words) - 1, self._char_pos + (1 if key == "right" else -1)))
                self.say(speakable_char(words[self._char_pos]), SpeechPriority.KEYBOARD_NAV)
            return
        elif key in ("home", "end"):
            item, text = b.current, b.current.speech()
        elif key in ("enter", "space"):
            self._request("activate", b.current)
            return
        elif len(key) == 1:
            item, text = b.quick_nav(key, backwards=shift)
        if item is not None:
            self._char_pos = -1
            if item.kind == "graphic" and self.mode == "browse" and item.handle is not None:
                node = self._focus_node()
                self._describe_image_later(item.key, item.name, None, node.app_name if node else "",
                                           False, element=item.handle, delay=0.35)
            hint = hint_for(item)
            text = f"{text}. {hint}" if hint else text
            if self.mode == "browse":
                self._request("scroll", item)
                if b.index >= len(b.items) - 3:
                    self._request("refresh_more")
        if text:
            self.say(text, SpeechPriority.KEYBOARD_NAV)

    def _process_uia_requests(self, reader) -> None:
        """Runs on the focus thread, which owns UI Automation."""
        scroll_item = None
        while True:
            try:
                req = self._uia_requests.get_nowait()
            except queue.Empty:
                break
            op = req[0]
            try:
                if op == "scroll":
                    scroll_item = req[1]
                elif op == "activate":
                    self._activate(reader, req[1])
                elif op in ("refresh", "refresh_more"):
                    self._rebuild(reader, keep_position=True, announce_new=(op == "refresh_more"))
                elif op == "sync":
                    _, el = reader.web_document_for_focus()
                    if el is not None and self.buffer is not None:
                        self.buffer.sync_to_key(reader.runtime_key(el))
                elif op == "force_browse":
                    node = self._focus_node()
                    if node is not None:
                        self.buffer = None
                        self._update_document(reader, node)
                elif op == "toggle_mode":
                    if self.mode == "browse" and getattr(self, "_forced_browse_app", None):
                        self._forced_browse_app = None
                        self.mode, self.buffer = "app", None
                        self.say("Focus mode", SpeechPriority.KEYBOARD_NAV)
                    elif self.mode == "browse":
                        cur = self.buffer.current if self.buffer else None
                        if cur is not None and cur.kind in FOCUS_MODE_KINDS:
                            reader.activate(cur, focus_only=True)
                        self.mode = "focus"
                        self.say("Focus mode", SpeechPriority.KEYBOARD_NAV)
                    elif self.mode == "focus":
                        self.mode = "browse"
                        _, el = reader.web_document_for_focus()
                        if el is not None and self.buffer is not None:
                            self.buffer.sync_to_key(reader.runtime_key(el))
                        self.say("Browse mode", SpeechPriority.KEYBOARD_NAV)
            except Exception:
                self.log(f"browse request {op} failed:\n" + traceback.format_exc())
        if scroll_item is not None:
            reader.scroll_into_view(scroll_item)

    def _activate(self, reader, item) -> None:
        if item is None or self.buffer is None:
            return
        if item.kind in FOCUS_MODE_KINDS:
            reader.activate(item, focus_only=True)
            self.mode = "focus"
            self.say("Focus mode", SpeechPriority.KEYBOARD_NAV)
            return
        result = reader.activate(item)
        if result == "toggle" and item.kind in ("checkbox", "radio button"):
            new = "not checked" if "checked" in item.states else "checked"
            item.states = [s for s in item.states if s not in ("checked", "not checked", "half checked")] + [new]
            self.say(new, SpeechPriority.KEYBOARD_NAV)
        elif result == "failed":
            self.say("Could not activate.", SpeechPriority.KEYBOARD_NAV)

    def _rebuild(self, reader, keep_position: bool, announce_new: bool = False) -> None:
        doc, _ = reader.web_document_for_focus()
        if doc is None:
            return
        old = self.buffer
        keep = old.current.key if (old is not None and old.current is not None and keep_position) else None
        old_len = len(old.items) if old is not None else 0
        started = time.monotonic()
        new = reader.build_browse_buffer(doc)
        self.log(f"browse buffer rebuilt: {len(new.items)} items in {int((time.monotonic() - started) * 1000)} ms")
        if keep and not new.sync_to_key(keep) and old is not None and new.items:
            # The item you were on changed (live page, new posts): stay at the same place, never the top.
            new.index = min(old.index, len(new.items) - 1)
        self.buffer = new
        if announce_new and len(new.items) > old_len:
            self.say(f"{len(new.items) - old_len} more items", SpeechPriority.BACKGROUND)

    def _build_buffer_async(self, reader, doc, doc_key, focus_key, title, app, editable) -> None:
        started = time.monotonic()
        self.log(f"browse buffer: reading page '{title[:40]}'")
        try:
            buffer = reader.build_browse_buffer(doc)
        except Exception as exc:
            self.log(f"browse buffer failed after {int((time.monotonic() - started) * 1000)} ms: {exc}")
            if self._building_key == doc_key:
                self._building_key = None
                self.say("This page is too large for browse mode. Using focus mode.", SpeechPriority.BACKGROUND)
            return
        ms = int((time.monotonic() - started) * 1000)
        self.log(f"browse buffer: {len(buffer.items)} items in {ms} ms")
        if self._building_key != doc_key:
            return  # the user moved to another page meanwhile
        self._building_key = None
        buffer.doc_key = doc_key
        if not buffer.sync_to_key(focus_key):
            near = reader.nearest_buffer_index(buffer)
            if near is not None:
                buffer.index = near
        remembered = self.sr.settings.per_app_mode.get(app)
        if remembered in ("browse", "focus"):
            mode = remembered
        else:
            mode = "focus" if (self.sr.settings.auto_focus_mode and editable) else "browse"
        self.buffer, self.mode = buffer, mode
        first = buffer.current.speech() if buffer.current else "empty page"
        self.say(f"{title or 'Page'}. {mode.capitalize()} mode. {first}", SpeechPriority.KEYBOARD_NAV)

    def _update_document(self, reader, node) -> None:
        """On every focus change: enter, follow or leave browse mode."""
        if (node.framework_id or "") not in ("Chrome", "Gecko", "MicrosoftEdge", "WebView", "MSHTML"):
            # Native programs (Explorer, Office, dialogs) have no web page: skip the walk up the tree, which cost
            # up to 800 ms per focus change in File Explorer.
            if self.mode in ("browse", "focus"):
                self.mode, self.buffer = "app", None
            self._suppressed_doc = None
            return
        doc, el = reader.web_document_for_focus()
        app = node.app_name
        self._suppressed_doc = None
        off = any(a.lower() in app.lower() for a in self.sr.settings.browse_mode_off_apps if a)
        remembered = self.sr.settings.per_app_mode.get(app)
        if doc is not None and remembered != "browse" and (
                getattr(reader, "last_application_role", False) or off or remembered == "app"):
            self._suppressed_doc = doc  # web app with its own keys: focus mode; Kasa+Space can still browse
            if getattr(self, "_forced_browse_app", None) != app:
                doc = None
        if doc is None:
            if self.mode != "app":
                self.mode, self.buffer = "app", None
            return
        title = ""
        try:
            title = doc.CurrentName or ""
        except Exception:
            pass
        doc_key = reader.runtime_key(doc) + "|" + title
        if self.buffer is None or self.buffer.doc_key != doc_key:
            if getattr(self, "_building_key", None) == doc_key:
                return  # already being read in the background
            # Read the page in the background: a big page must never stop Kasa from speaking.
            # Until it is ready every key goes to the page, Escape included, so nothing is blocked.
            self.mode = "app"
            self.buffer = None
            self._building_key = doc_key
            editable = node.role in (Role.EDIT, Role.COMBOBOX)
            threading.Thread(target=self._build_buffer_async, args=(reader, doc, doc_key, node.runtime_id, title,
                                                                    app, editable),
                             name="kasa-browse-build", daemon=True).start()
            return
        if self.mode == "browse":
            # Focus moved (e.g. Tab) to something not in the copy yet: re-read the page, at most every 2 s.
            if not self.buffer.sync_to_key(node.runtime_id):
                near = reader.nearest_buffer_index(self.buffer)
                if near is not None:
                    self.buffer.index = near
                elif time.monotonic() - self.buffer.built_at > 2:
                    self._rebuild(reader, keep_position=True)
                    if not self.buffer.sync_to_key(node.runtime_id):
                        near = reader.nearest_buffer_index(self.buffer)
                        if near is not None:
                            self.buffer.index = near
        elif self.mode == "focus" and node.role not in (Role.EDIT, Role.COMBOBOX, Role.PASSWORD_EDIT) \
                and self.sr.settings.auto_browse_when_leaving_field:
            self.mode = "browse"
            self.buffer.sync_to_key(node.runtime_id)
            self._override_text = f"Browse mode. {node.to_summary()}"

    def _speak_result(self, result: Optional[str]) -> None:
        if not result or result.startswith(("PASS_THROUGH:", "UNBOUND:")):
            return
        if result.startswith("COMMAND:"):
            name = result.split(":", 1)[1].replace("_", " ")
            result = f"{name} is not available in this build yet."
        self.say(result, SpeechPriority.DIRECT_REQUEST)

    @staticmethod
    def _capslock_on() -> bool:
        import ctypes
        return bool(ctypes.WinDLL("user32").GetKeyState(VK_CAPITAL) & 1)

    # ------------------------------------------------------------------- focus
    def _focus_watcher(self) -> None:
        try:
            from .uia_adapter import UIAReader
            reader = UIAReader()
        except Exception as exc:
            self.log("UIA init failed:\n" + traceback.format_exc())
            self.say(f"UI Automation is unavailable: {exc}. Keyboard commands still work.", SpeechPriority.URGENT_ALERT)
            return
        try:
            events = reader.register_events(self._wake.set, self._on_uia_notification, self._on_live_region)
            self.log(f"UIA events registered: {', '.join(events) or 'none'}")
        except Exception:
            self.log("UIA event registration failed:\n" + traceback.format_exc())
        winevents = None
        try:
            from .winevents import FocusWinEvents
            winevents = FocusWinEvents(self._wake.set, log=self.log)
            if winevents.start():
                reader.winevents = winevents
                self.log("focus WinEvents registered")
        except Exception:
            self.log("focus WinEvent setup failed:\n" + traceback.format_exc())
        self._loop_state = {"last_id": None, "last_value": None, "last_node": None, "next_terminal": 0.0}
        pipe = self.sr.event_pipeline
        # Say where you landed only after "Kasa ready", so the two never cut each other off.
        ready = getattr(self, "_startup_done", None)
        if ready is not None:
            ready.wait(10)  # only until "Kasa ready" is queued; keys work from the first moment
        self._first_announce = True  # queued after "Kasa ready", never cutting it off and never waiting for it
        reader._take_focus_event()  # focus events from before Kasa moved focus off the taskbar are stale
        reader._event_el = None
        self._last_window = ""  # the first announcement always names the place: Desktop, Taskbar, a window
        errors = 0
        while not self._stop.is_set():
            try:
                self._focus_iteration(reader, pipe)
                errors = 0
            except Exception:
                errors += 1
                if errors <= 5 or errors % 100 == 0:
                    self.log(f"focus loop error #{errors}:\n" + traceback.format_exc())
                time.sleep(0.2)
            self._wake.wait(self._idle_wait())
        reader.unregister_events()
        if winevents is not None:
            winevents.stop()

    def _idle_wait(self) -> float:
        """How long the focus thread sleeps when nothing woke it.

        Kasa is event driven like NVDA and JAWS: focus events, WinEvents and key presses wake it at once. Asking
        the foreground program "where is focus?" 20 times a second slowed busy programs (Explorer during
        Windows+D), so without events it only checks a few times a second, faster just after a key press.
        """
        if not (self._caret_requests.empty() and self._uia_requests.empty()):
            return 0
        if time.monotonic() - getattr(self, "_last_key_time", 0.0) < 0.8:
            return 0.07
        last = getattr(self, "_loop_state", {}).get("last_node")
        if last is not None and last.role == Role.TERMINAL:
            return 0.25
        return 0.4

    def _focus_iteration(self, reader, pipe) -> None:
        """One pass of the focus watcher (kept separate so an error can never stop Kasa reading)."""
        st = self._loop_state
        if True:  # (indentation kept from the original loop body)
            self._wake.clear()
            try:
                unit = self._caret_requests.get_nowait()
            except queue.Empty:
                unit = None
            if unit is not None:
                time.sleep(0.03)  # let the application move its caret first
                text = speakable_text(reader.read_caret(unit))
                if text:
                    self.say(text, SpeechPriority.KEYBOARD_NAV)
            self._process_uia_requests(reader)
            started = time.monotonic()
            reader.last_nav_key = getattr(self, "_last_nav_key", 0.0)
            node = self._java_focus() or reader.focused_node()
            read_ms = int((time.monotonic() - started) * 1000)
            err = getattr(reader, "last_error", None)
            if err and err != st.get("last_error") and self.sr.settings.debug_log:
                st["last_error"] = err
                self.log(f"focus note: {err}")
            if node is not None:
                if node.runtime_id != st["last_id"]:
                    st["last_id"], st["last_value"], st["last_node"] = node.runtime_id, node.value, node
                    from ..apps.whatsapp import is_whatsapp
                    self._wa_active = is_whatsapp(node.app_name)
                    chat = getattr(self, "chat", None)
                    # Escape is Kasa's only in the chat's message box (not the chat-list search box).
                    self._wa_composer = self._wa_active and node.role == Role.EDIT
                    if self._wa_active and chat is not None:
                        chat.hint = getattr(reader, "last_focus_el", None)
                        chat.wake()
                    self.echo.reset()
                    try:
                        self._update_document(reader, node)
                    except Exception:
                        self.log("browse mode update failed:\n" + traceback.format_exc())
                    try:
                        self._enrich(reader, node)
                    except Exception:
                        self.log("enrich failed:\n" + traceback.format_exc())
                    if node.role == Role.TERMINAL:
                        self._terminal_lines = split_lines(reader.visible_text())  # baseline, not spoken
                    if self.sr.settings.debug_log:
                        self.log(f"focus app={node.app_name} role={node.role.value} class={node.class_name} "
                                 f"fw={node.framework_id} nameLen={len(node.name or '')} mode={self.mode} "
                                 f"via={getattr(reader, 'deep_source', '') or 'uia'} "
                                 f"read={read_ms}ms total={int((time.monotonic() - started) * 1000)}ms")
                    if not reader.is_silent_container(node.class_name, node.role.value, node.name) and not (
                            node.role == Role.UNKNOWN and not (node.name or "").strip()):
                        pipe.enqueue(AccessibilityEvent(EventType.FOCUS_CHANGED, node))
                        if node.role == Role.IMAGE and node.bounds is not None:
                            b = node.bounds
                            self._describe_image_later(node.runtime_id, node.name, (b.left, b.top, b.width, b.height),
                                                       node.app_name, node.is_protected)
                elif node.value != st["last_value"] and node.role in _VALUE_ROLES and not node.is_protected:
                    st["last_value"] = node.value
                    if node.role != Role.EDIT:  # typing echo for edits is handled by the app's caret, not value polling
                        pipe.enqueue(AccessibilityEvent(EventType.VALUE_CHANGED, node))
                pipe.drain_ready(self._handle_event)
            elif self.sr.settings.debug_log and not getattr(self, "_logged_no_focus", False):
                self._logged_no_focus = True
                self.log("focus: Windows reports no focused element")
            # Terminals (Windows Terminal and the classic console): compare the visible text for new output and
            # read it, like NVDA. Windows Terminal's own announcements are then skipped to avoid hearing it twice.
            now = time.monotonic()
            last_node = st["last_node"]
            if last_node is not None and last_node.role == Role.TERMINAL and now >= st["next_terminal"]:
                st["next_terminal"] = now + 0.25
                self._check_terminal(reader)

    # ------------------------------------------------------------ event sources
    @staticmethod
    def _foreground_pid() -> int:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.WinDLL("user32")
        u32.GetForegroundWindow.restype = wintypes.HWND
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
        return pid.value

    def _on_uia_notification(self, pid: int, kind: int, processing: int, text: str) -> None:
        """Apps asking screen readers to announce something (Windows Terminal output, 'Saved', results)."""
        if not text.strip() or (pid and pid != self._foreground_pid()):
            return
        last_node = getattr(self, "_loop_state", {}).get("last_node")
        if last_node is not None and last_node.role == Role.TERMINAL:
            return  # terminal output is read from the screen text (one source, no repeats)
        last = getattr(self, "_last_note", ("", 0.0))
        if last[0] == text and time.monotonic() - last[1] < 1.0:
            return
        self._last_note = (text, time.monotonic())
        important = processing in (0, 1)  # ImportantAll / ImportantMostRecent
        self.sr.speech.speak(text, priority=SpeechPriority.DIRECT_REQUEST, defer_if_busy=not important)
        self.sr.terminal.append_output_lines(split_lines(text))

    def _on_live_region(self, pid: int, text: str, alert: bool = False) -> None:
        """Live regions and alerts: new chat messages, form errors ("Wrong PIN"), status updates in web apps."""
        if getattr(self, "_wa_active", False) and getattr(self, "chat", None) is not None:
            self.chat.wake()  # WhatsApp's own reader handles chats: check now, speak once, no duplicates
            return
        if not text.strip():
            return
        if pid and pid != self._foreground_pid():
            from .uia_adapter import foreground_process_id, process_name
            web = {"chrome", "msedge", "firefox", "msedgewebview2", "brave", "opera"}
            # Browsers raise these from a helper process: accept them while a browser is in front.
            if not (process_name(pid).lower() in web and process_name(foreground_process_id()).lower() in web):
                return
        last = getattr(self, "_last_live", ("", 0.0))
        if last[0] == text and time.monotonic() - last[1] < 2.0:
            return
        self._last_live = (text, time.monotonic())
        if alert:
            self.say(text, SpeechPriority.DIRECT_REQUEST)  # errors must be heard, like NVDA
        else:
            self.sr.speech.speak(text, priority=SpeechPriority.KEYBOARD_NAV, defer_if_busy=True)

    def _check_terminal(self, reader) -> None:
        current = split_lines(reader.visible_text(getattr(reader, "last_focus_el", None)))
        if not current:
            return
        typed = reader.read_caret(3)  # line containing the caret = the command being typed
        fresh = new_lines(getattr(self, "_terminal_lines", []), current, typed_line=typed)
        self._terminal_lines = current
        if fresh:
            self.sr.terminal.append_output_lines(fresh)
            self.sr.speech.speak("\n".join(fresh), priority=SpeechPriority.DIRECT_REQUEST, defer_if_busy=True)

    def _enrich(self, reader, node: AccessibleNode) -> None:
        """Add what UI Automation misses: dialog text, Excel cell details, Access field names and records."""
        self._dialog_text = ""
        if node.window_title != self._last_window:
            self._dialog_text = reader.dialog_text()
        saved = self.sr.settings.custom_labels.get(node.app_name, {}).get(node.label_key())
        if saved and not node.name:
            node.name = saved
        elif (not node.name and self.sr.settings.ai_auto_labels and not node.is_protected
              and node.role in (Role.BUTTON, Role.LINK, Role.EDIT, Role.CHECKBOX, Role.IMAGE, Role.MENU_ITEM)):
            threading.Thread(target=self._suggest_label, args=(node,), name="kasa-label", daemon=True).start()
        app = node.app_name.lower()
        if app == "excel" and node.role in (Role.CELL, Role.ROW, Role.EDIT, Role.UNKNOWN):
            info = self._office("excel")
            if info and info.replace_name:
                self._override_text = info.replace_name
        elif app == "msaccess":
            info = self._office("access", node.name)
            if info:
                if info.replace_name:
                    node.name = info.replace_name
                if info.suffix:
                    node.item_status = ((node.item_status + " ") if node.item_status else "") + info.suffix

    def _office(self, which: str, current_name: str = ""):
        from ..enterprise.office_com import AccessTracker, excel_info
        try:
            if which == "excel":
                return excel_info(header_row=1 if self.sr.settings.excel_column_headers else None)
            if not hasattr(self, "_access"):
                self._access = AccessTracker()
            return self._access.info(current_name)
        except Exception:
            return None

    def _java_focus(self) -> Optional[AccessibleNode]:
        """Java programs: read focus through the Java Access Bridge instead of UI Automation."""
        from .java_bridge import foreground_window_class
        hwnd, cls = foreground_window_class()
        if not cls.startswith("SunAwt"):
            return None
        if getattr(self, "_jab", None) is None:
            if getattr(self, "_jab_failed", False):
                return None
            try:
                from .java_bridge import JavaAccessBridge
                self._jab = JavaAccessBridge()
            except Exception as exc:
                self._jab_failed = True
                self.log(f"Java Access Bridge unavailable: {exc}")
                return None
        if not self._jab.is_java_window(hwnd):
            if not getattr(self, "_jab_warned", False):
                self._jab_warned = True
                self.say("This is a Java program, but Java Access Bridge is switched off. Run jabswitch minus enable, "
                         "then restart the program.", SpeechPriority.DIRECT_REQUEST)
            return None
        raw = self._jab.focused_raw(hwnd)
        if not raw:
            return None
        from ..core.models import SemanticOrigin
        from .uia_adapter import foreground_window_title
        raw["window_title"] = foreground_window_title()
        raw["app_name"] = "Java"
        return self.sr.platform.normalize_from_raw(raw, SemanticOrigin.VENDOR_INTEGRATION)

    def _handle_event(self, event: AccessibilityEvent) -> None:
        node: AccessibleNode = event.node
        sr = self.sr
        if event.event_type == EventType.FOCUS_CHANGED:
            sr.place_tracker.set_cursor(CursorKind.FOCUS, node)
            sr.navigator.auto_switch_for_node(node)
            sr.braille.render_node(node)
            sr.magnifier.track_node(node)
            text = node.to_summary()
            from ..apps.chat_rows import is_marked_row, tidy_row_for_speech
            from ..apps.whatsapp import is_whatsapp
            wa = is_whatsapp(node.app_name)
            row = wa and is_marked_row(node.class_name)
            if wa and node.name:
                tidy = tidy_row_for_speech(node.name)
                if row and tidy:
                    text = tidy  # a message: just the message, no "press Enter" hint
                elif tidy and tidy != node.name.strip():
                    text = text.replace(node.name, tidy)
            prev = getattr(self, "_prev_spoken_node", None)
            self._prev_spoken_node = node
            if (not row and node.role in (Role.REGION, Role.LANDMARK, Role.DOCUMENT, Role.LIST)
                    and len(node.name or "") > 300):
                # A container whose name is the text of everything inside it (WhatsApp's message list, page
                # sections). Reading it all is a wall of speech; say where you are. Kasa+Up reads it in full.
                came_from_row = wa and prev is not None and is_marked_row(prev.class_name)
                vk = getattr(self, "_last_nav_vk", 0)
                if came_from_row and vk == 0x28:
                    text = "End of messages."
                elif came_from_row and vk == 0x26:
                    text = "Top of loaded messages."
                else:
                    first = re.split(r"(?<=[.!?\n])\s", node.name.strip(), maxsplit=1)[0][:160]
                    text = f"{first}… {node.role.value}"
            if self.mode == "browse" and node.role in (Role.EDIT, Role.COMBOBOX):
                text += ". Press Enter to " + ("type." if node.role == Role.EDIT else "choose.")
            override, self._override_text = self._override_text, None
            if override:
                text = override
            if sr.settings.debug_log:
                self.log(f"announce focus chars={len(text)} speech={sr.speech.backend_name}")
            if node.window_title and node.window_title != self._last_window:
                self._last_window = node.window_title
                dialog = getattr(self, "_dialog_text", "")
                if dialog and dialog not in text:
                    text = f"{dialog} {text}"
                if sr.settings.announce_window_changes and node.window_title != node.name:
                    text = f"{node.window_title}. {text}"
            if getattr(self, "_first_announce", False):
                self._first_announce = False
                self.sr.speech.speak(text, priority=SpeechPriority.KEYBOARD_NAV, app_name=node.app_name,
                                     defer_if_busy=True)
            else:
                self.say(text, SpeechPriority.KEYBOARD_NAV, app=node.app_name)
        elif event.event_type == EventType.VALUE_CHANGED and node.value:
            sr.place_tracker.set_cursor(CursorKind.FOCUS, node, record_history=False)
            self.say(node.value, SpeechPriority.KEYBOARD_NAV, app=node.app_name)

    @staticmethod
    def _make_dpi_aware() -> None:
        """Use real screen pixels, so UI Automation, OCR and mouse clicks agree at 125 or 150 percent scaling."""
        import ctypes
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)  # per-monitor aware
        except Exception:
            try:
                ctypes.WinDLL("user32").SetProcessDPIAware()
            except Exception:
                pass

    @staticmethod
    def _set_screen_reader_flag(on: bool) -> bool:
        """Tell Windows a screen reader is running (browsers then expose their full accessibility tree).
        Returns the previous value so it can be restored on exit."""
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.WinDLL("user32")
        prev = wintypes.BOOL()
        u32.SystemParametersInfoW(0x0046, 0, ctypes.byref(prev), 0)  # SPI_GETSCREENREADER
        u32.SystemParametersInfoW(0x0047, 1 if on else 0, None, 0x2)  # SPI_SETSCREENREADER, SPIF_SENDCHANGE
        return bool(prev.value)

    # ---------------------------------------------------------------- watchdog
    def _watchdog(self) -> None:
        while not self._stop.wait(1.0):
            try:
                hook = getattr(self, "hook", None)
                if hook is not None and hook.check_alive():
                    self.log(f"keyboard hook was not hearing keys: reinstalled (repair {hook.repairs})")
                msg = self.sr.speech.check_health()
                if msg:
                    self.log(msg)
                    self.say("Speech restarted after the voice stopped responding.", SpeechPriority.URGENT_ALERT)
                reloaded = self.sr.check_dictionaries()
                if reloaded:
                    self.say(reloaded, SpeechPriority.DIRECT_REQUEST)
            except Exception:
                self.log("watchdog error:\n" + traceback.format_exc())

    # --------------------------------------------------------------------- run
    def run(self) -> int:
        from .keyboard_hook import Win32KeyboardHook

        self._make_dpi_aware()
        sr = self.sr
        if sr.settings.startup_sound:
            from ..speech.earcons import play
            play("start")  # instant: you know Kasa heard Ctrl+Alt+K before speech is even loaded
        self._startup_done = threading.Event()
        from ..core import models as _models
        _models.SUMMARY_SEPARATOR = ", " if sr.settings.speech_gaps else " "
        backend = sr.start_speech()
        self.log(f"speech backend: {backend}; voices: {sr.speech.worker.voice_names if sr.speech.worker else []}")
        self.say("Loading Kasa Screen Reader, please wait.", SpeechPriority.URGENT_ALERT)
        self._register_runtime_handlers()

        keys = {KASA_KEY_CHOICES[k.strip()] for k in sr.settings.kasa_keys.split(",")
                if k.strip() in KASA_KEY_CHOICES} or {VK_CAPITAL, VK_INSERT}
        im = sr.input_manager
        tracker = ChordTracker(im.is_bound, lambda: im.keyboard_help_mode, lambda: im.pass_through_next, keys,
                               mode=lambda: self.mode, intercept=self._intercept_key)
        self.hook = Win32KeyboardHook(tracker, self._on_key_event)

        try:
            from .winevents import restore_focus_after_start
            restore_focus_after_start(self.log)
        except Exception:
            self.log("focus restore failed:\n" + traceback.format_exc())
        try:
            from ..apps.whatsapp import WhatsAppMonitor
            from .uia_adapter import foreground_process_id, process_name
            self.chat = WhatsAppMonitor(
                speak=self._chat_speak, log=self.log, settings=lambda: self.sr.settings,
                foreground_app=lambda: process_name(foreground_process_id()),
                composer_focused=lambda: getattr(self, "_wa_composer", False), show_lines=self._show_lines)
            self.chat.start()
        except Exception:
            self.chat = None
            self.log("WhatsApp support failed to start:\n" + traceback.format_exc())
        threads = [threading.Thread(target=f, name=n, daemon=True) for f, n in (
            (self._dispatcher, "kasa-dispatch"), (self._urgent_worker, "kasa-urgent"),
            (self._focus_watcher, "kasa-focus"), (self._watchdog, "kasa-watchdog"))]
        for t in threads:
            t.start()

        boundary = sr.platform.check_security_boundary()
        self.say("Kasa ready.", SpeechPriority.DIRECT_REQUEST)
        if getattr(self, "startup_notice", ""):
            self.say(self.startup_notice, SpeechPriority.DIRECT_REQUEST)
        self._startup_done.set()  # the focus thread now says where you are, after this message
        if sr.settings.check_updates and not getattr(self, "safe_mode", False):
            self._update_check_later()
        if not boundary.has_ui_access:
            self.log(boundary.note)
        previous_flag = self._set_screen_reader_flag(True)
        try:
            self.hook.run()  # blocks until Kasa+Q
        finally:
            self._set_screen_reader_flag(previous_flag)
            self._stop.set()
            if getattr(self, "chat", None) is not None:
                self.chat.stop()
            if sr.settings.startup_sound:
                from ..speech.earcons import play
                play("exit")
            time.sleep(1.2)  # let the goodbye message finish
            if sr.speech.worker:
                sr.speech.worker.close()
            if getattr(self, "_ocr", None) is not None:
                self._ocr.close()
        return 0
