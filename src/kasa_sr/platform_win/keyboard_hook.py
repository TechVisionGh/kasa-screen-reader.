"""Global keyboard handling: Kasa modifier key, gesture chords, and the Win32 low-level hook.

``ChordTracker`` holds all decision logic and is platform independent (unit-tested on Linux).
``Win32KeyboardHook`` only translates WH_KEYBOARD_LL callbacks into tracker calls. The hook
callback never speaks or touches UI Automation: it decides swallow/pass in microseconds and
hands work to a dispatcher thread, so Windows never removes the hook for being slow.
"""

from __future__ import annotations

import sys
import time
from typing import Callable, Dict, Optional, Set, Tuple

VK_BACK, VK_TAB, VK_RETURN, VK_SHIFT, VK_CONTROL, VK_MENU = 0x08, 0x09, 0x0D, 0x10, 0x11, 0x12
VK_CAPITAL, VK_ESCAPE, VK_SPACE, VK_INSERT, VK_DELETE = 0x14, 0x1B, 0x20, 0x2D, 0x2E
VK_LWIN, VK_RWIN = 0x5B, 0x5C
VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL, VK_LMENU, VK_RMENU = 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5

_MOD_OF: Dict[int, str] = {
    VK_SHIFT: "Shift", VK_LSHIFT: "Shift", VK_RSHIFT: "Shift",
    VK_CONTROL: "Ctrl", VK_LCONTROL: "Ctrl", VK_RCONTROL: "Ctrl",
    VK_MENU: "Alt", VK_LMENU: "Alt", VK_RMENU: "Alt",
}
from ..core.input_manager import MOD_ORDER as _MOD_ORDER, canonical_gesture  # noqa: E402

_KEY_NAMES: Dict[int, str] = {
    VK_BACK: "Backspace", VK_TAB: "Tab", VK_RETURN: "Enter", VK_ESCAPE: "Escape", VK_SPACE: "Space",
    0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home",
    0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
    VK_INSERT: "Insert", VK_DELETE: "Delete", VK_CAPITAL: "CapsLock",
    0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`",
    0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
}
for _i in range(26):
    _KEY_NAMES[0x41 + _i] = chr(0x41 + _i)
for _i in range(10):
    _KEY_NAMES[0x30 + _i] = str(_i)
    _KEY_NAMES[0x60 + _i] = f"Numpad{_i}"
for _i in range(24):
    _KEY_NAMES[0x70 + _i] = f"F{_i + 1}"

KASA_KEY_CHOICES = {"capslock": VK_CAPITAL, "insert": VK_INSERT}
# Caret-moving keys: after these the runtime reads the character / word / line at the caret.
NAV_VKS = {VK_BACK, VK_RETURN, VK_TAB, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, VK_DELETE}


def key_name(vk: int) -> str:
    return _KEY_NAMES.get(vk, f"VK{vk:02X}")


class ChordTracker:
    """Decides, for each physical key event, whether to swallow it and which gesture/action it forms."""

    DOUBLE_TAP_S = 0.4

    def __init__(
        self,
        is_bound: Callable[[str], bool],
        help_mode: Callable[[], bool] = lambda: False,
        pass_through_armed: Callable[[], bool] = lambda: False,
        kasa_vks: Optional[Set[int]] = None,
        mode: Callable[[], str] = lambda: "app",
        intercept: Callable[[int, Set[str]], Optional[str]] = lambda vk, mods: None,
    ) -> None:
        self.intercept = intercept  # app-specific keys (WhatsApp: Escape in the message box, Ctrl+W)
        self.mode = mode  # "browse" | "focus" (inside a web page) | "app"
        self.is_bound = is_bound
        self.help_mode = help_mode
        self.pass_through_armed = pass_through_armed
        self.kasa_vks: Set[int] = set(kasa_vks or {VK_CAPITAL, VK_INSERT})
        self.mods: Set[str] = set()
        self.kasa_down: Optional[int] = None
        self.kasa_used = False
        self._last_tap: Tuple[Optional[int], float] = (None, 0.0)
        self._swallowed_down: Set[int] = set()
        self._shift_clean = False
        self.win_down = False

    def on_key(self, vk: int, down: bool, injected: bool = False, now: Optional[float] = None
               ) -> Tuple[bool, Optional[str], Optional[str]]:
        """Return (swallow, gesture, action). gesture -> InputManager; action -> runtime built-ins."""
        now = time.monotonic() if now is None else now
        if injected:
            return False, None, None

        # Kasa modifier key
        if vk in self.kasa_vks:
            if down:
                if self.kasa_down is None:
                    self.kasa_down, self.kasa_used = vk, False
                return True, None, None
            if self.kasa_down == vk:
                self.kasa_down = None
                if not self.kasa_used:
                    last_vk, last_t = self._last_tap
                    if last_vk == vk and now - last_t <= self.DOUBLE_TAP_S:
                        self._last_tap = (None, 0.0)
                        return True, None, ("toggle_capslock" if vk == VK_CAPITAL else "send_insert")
                    self._last_tap = (vk, now)
            return True, None, None

        # Windows key: never Kasa's business. Win+D, Win+E... pass straight through with no echo or work.
        if vk in (VK_LWIN, VK_RWIN):
            self.win_down = down
            return False, None, None
        if self.win_down:
            return False, None, None

        # Ordinary modifiers
        mod = _MOD_OF.get(vk)
        if mod is not None:
            action = None
            if down:
                if mod not in self.mods and mod == "Ctrl" and self.kasa_down is None:
                    action = "stop_speech"
                if mod == "Shift" and "Shift" not in self.mods:
                    self._shift_clean = len(self.mods) == 0 and self.kasa_down is None
                self.mods.add(mod)
            else:
                self.mods.discard(mod)
                if mod == "Shift" and self._shift_clean:
                    action = "pause_resume_speech"
                self._shift_clean = False
            return False, None, action

        if down:
            self._shift_clean = False

        # Key up: swallow only if we swallowed its key down
        if not down:
            if vk in self._swallowed_down:
                self._swallowed_down.discard(vk)
                return True, None, None
            return False, None, None

        mods = set(self.mods)
        if self.kasa_down is not None:
            self.kasa_used = True
            mods.add("Kasa")
        gesture = canonical_gesture("+".join([m for m in _MOD_ORDER if m in mods] + [key_name(vk)])) \
            if mods else key_name(vk).lower()

        if self.pass_through_armed():
            return False, gesture, None  # InputManager clears the flag and the key reaches the app
        if self.help_mode() or ("Kasa" in mods and self.is_bound(gesture)):
            self._swallowed_down.add(vk)
            return True, gesture, None
        if "Kasa" in mods:
            # Unbound Kasa chord: swallow so stray chords never type into the app.
            self._swallowed_down.add(vk)
            return True, gesture, None
        special = self.intercept(vk, mods)
        if special:
            self._swallowed_down.add(vk)
            return True, special, None
        # Browse mode: navigation keys move Kasa's browse cursor and never reach the page.
        current_mode = self.mode()
        if current_mode == "ocr" and vk == VK_ESCAPE and not mods:
            self._swallowed_down.add(vk)
            return True, "browse:escape", None
        if current_mode in ("browse", "ocr") and "Alt" not in mods:
            g = self._browse_gesture(vk, mods)
            if g:
                self._swallowed_down.add(vk)
                return True, g, None
        elif current_mode == "focus" and vk == VK_ESCAPE and not mods:
            self._swallowed_down.add(vk)
            return True, "browse:escape", None
        # Ordinary key: always reaches the app; report it for typing echo and caret reading.
        if not ({"Ctrl", "Alt"} & mods):
            return False, None, f"key:{vk}"
        if mods == {"Ctrl"} and vk in NAV_VKS:
            return False, None, f"key:{vk}:ctrl"
        return False, None, None


    @staticmethod
    def _browse_gesture(vk: int, mods: Set[str]) -> Optional[str]:
        ctrl, shift = "Ctrl" in mods, "Shift" in mods
        if ctrl:
            return {0x24: "browse:top", 0x23: "browse:bottom"}.get(vk) if not shift else None
        if shift and vk in (0x25, 0x26, 0x27, 0x28):
            return None  # Shift+arrows: leave selection to the page
        simple = {0x26: "up", 0x28: "down", 0x25: "left", 0x27: "right", 0x24: "home", 0x23: "end",
                  0x21: "pageup", 0x22: "pagedown", VK_RETURN: "enter", VK_SPACE: "space"}
        if vk in simple:
            return "browse:" + simple[vk]
        if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
            return "browse:" + ("shift+" if shift else "") + chr(vk).lower()
        return None


def hook_seems_lost(last_input_tick: int, last_hook_tick: int, now_tick: int, last_repair_tick: int,
                    pointer_moved: bool, quiet_ms: int = 3000, repair_gap_ms: int = 10000) -> bool:
    """True when Windows saw input but Kasa's keyboard hook has heard nothing for a while.

    Windows silently removes a low-level hook that once answered too slowly; the screen reader then stops
    hearing keys until it restarts. Ticks are GetTickCount values (milliseconds, wrapping at 2**32).
    Mouse movement also counts as input, so a moving pointer is never taken as a sign of a lost hook, and
    repairs are at least ``repair_gap_ms`` apart so mouse clicks or wheel turns cannot cause a repair loop.
    """
    if pointer_moved:
        return False
    wrap = 0xFFFFFFFF
    input_after_hook = (last_input_tick - last_hook_tick) & wrap
    if input_after_hook > wrap // 2 or input_after_hook < quiet_ms:
        return False  # the hook heard input within the last few seconds of input: it is alive
    if ((now_tick - last_input_tick) & wrap) > 5000:
        return False  # only fresh input counts: someone is pressing keys right now and getting nothing
    return ((now_tick - last_repair_tick) & wrap) >= repair_gap_ms


class Win32KeyboardHook:  # pragma: no cover - Windows only
    WH_KEYBOARD_LL = 13
    WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP, WM_QUIT = 0x100, 0x101, 0x104, 0x105, 0x12
    LLKHF_INJECTED = 0x10

    def __init__(self, tracker: ChordTracker, on_event: Callable[[Optional[str], Optional[str]], None]) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Win32KeyboardHook requires Windows")
        import ctypes
        from ctypes import wintypes

        self.ctypes, self.wintypes = ctypes, wintypes
        self.tracker = tracker
        self.on_event = on_event
        self.thread_id = 0
        self._hook = None
        self.last_hook_tick = 0
        self.last_repair_tick = 0
        self.repairs = 0
        self._last_pointer = None

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        self.KBD = KBDLLHOOKSTRUCT
        LRESULT = ctypes.c_ssize_t
        self.HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u32.SetWindowsHookExW.argtypes = [ctypes.c_int, self.HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        u32.SetWindowsHookExW.restype = ctypes.c_void_p
        u32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        u32.CallNextHookEx.restype = LRESULT
        u32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        u32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
        u32.GetKeyState.argtypes = [ctypes.c_int]
        u32.GetKeyState.restype = ctypes.c_short
        u32.GetForegroundWindow.restype = wintypes.HWND
        u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
        u32.GetWindowThreadProcessId.restype = wintypes.DWORD
        u32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
        u32.GetKeyboardLayout.restype = ctypes.c_void_p
        u32.ToUnicodeEx.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_ubyte), wintypes.LPWSTR,
                                    ctypes.c_int, wintypes.UINT, ctypes.c_void_p]
        k32.GetTickCount.restype = wintypes.DWORD

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        self.LASTINPUTINFO = LASTINPUTINFO
        u32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
        u32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        k32.GetModuleHandleW.restype = wintypes.HMODULE
        k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        self.u32, self.k32 = u32, k32
        self._proc = self.HOOKPROC(self._callback)  # keep a reference: GC would crash the hook

    WM_APP_REHOOK = 0x8000 + 0x4B  # WM_APP + 'K'

    def _callback(self, n_code: int, w_param: int, l_param: int) -> int:
        try:
            self.last_hook_tick = self.k32.GetTickCount()
            if n_code == 0:
                kb = self.ctypes.cast(l_param, self.ctypes.POINTER(self.KBD)).contents
                down = w_param in (self.WM_KEYDOWN, self.WM_SYSKEYDOWN)
                swallow, gesture, action = self.tracker.on_key(
                    int(kb.vkCode), down, bool(kb.flags & self.LLKHF_INJECTED))
                if action and action.startswith("key:"):
                    action = self._translate(int(kb.vkCode), int(kb.scanCode), action)
                if gesture or action:
                    self.on_event(gesture, action)
                if swallow:
                    return 1
        except Exception:
            pass
        return self.u32.CallNextHookEx(None, n_code, w_param, l_param)

    def _translate(self, vk: int, scan: int, action: str) -> Optional[str]:
        """key:<vk> -> char:<c> for printable keys, nav:<vk>[:ctrl] for caret keys, else None."""
        if action.endswith(":ctrl"):
            return f"nav:{vk}:ctrl"
        if vk in NAV_VKS:
            return f"nav:{vk}"
        state = (self.ctypes.c_ubyte * 256)()
        if "Shift" in self.tracker.mods:
            state[VK_SHIFT] = 0x80
        if self.u32.GetKeyState(VK_CAPITAL) & 1:
            state[VK_CAPITAL] = 0x01
        hwnd = self.u32.GetForegroundWindow()
        layout = self.u32.GetKeyboardLayout(self.u32.GetWindowThreadProcessId(hwnd, None))
        buf = self.ctypes.create_unicode_buffer(8)
        # wFlags 0x4: do not change kernel keyboard state (keeps dead keys working for the app)
        n = self.u32.ToUnicodeEx(vk, scan, state, buf, 8, 0x4, layout)
        if n == 1 and buf.value and buf.value.isprintable():
            return f"char:{buf.value}"
        return None

    def send_key(self, vk: int) -> None:
        self.u32.keybd_event(vk, 0, 0, 0)
        self.u32.keybd_event(vk, 0, 0x0002, 0)  # KEYEVENTF_KEYUP

    def _install(self) -> None:
        self._hook = self.u32.SetWindowsHookExW(self.WH_KEYBOARD_LL, self._proc, self.k32.GetModuleHandleW(None), 0)
        if not self._hook:
            raise OSError(self.ctypes.get_last_error(), "SetWindowsHookExW failed")
        self.last_hook_tick = self.k32.GetTickCount()

    def check_alive(self) -> bool:
        """Called about once a second from the watchdog thread. Asks the hook thread to reinstall the hook
        when keys seem to have stopped reaching Kasa. Returns True when a repair was requested."""
        if not self.thread_id or not self._hook:
            return False
        info = self.LASTINPUTINFO()
        info.cbSize = self.ctypes.sizeof(info)
        if not self.u32.GetLastInputInfo(self.ctypes.byref(info)):
            return False
        pt = self.wintypes.POINT()
        self.u32.GetCursorPos(self.ctypes.byref(pt))
        pointer = (pt.x, pt.y)
        moved = self._last_pointer is not None and pointer != self._last_pointer
        self._last_pointer = pointer
        now = self.k32.GetTickCount()
        if not hook_seems_lost(int(info.dwTime), self.last_hook_tick, now, self.last_repair_tick, moved):
            return False
        self.last_repair_tick = now
        self.repairs += 1
        self.u32.PostThreadMessageW(self.thread_id, self.WM_APP_REHOOK, 0, 0)
        return True

    def run(self) -> None:
        """Install the hook and pump messages on this thread until stop()."""
        self.thread_id = self.k32.GetCurrentThreadId()
        self._install()
        msg = self.wintypes.MSG()
        try:
            while self.u32.GetMessageW(self.ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == self.WM_APP_REHOOK and not msg.hWnd:
                    old = self._hook
                    try:
                        self._install()  # the new hook first, so no key slips through
                    except OSError:
                        continue  # keep the old one
                    if old:
                        self.u32.UnhookWindowsHookEx(old)
                    continue
                self.u32.TranslateMessage(self.ctypes.byref(msg))
                self.u32.DispatchMessageW(self.ctypes.byref(msg))
        finally:
            self.u32.UnhookWindowsHookEx(self._hook)
            self._hook = None

    def stop(self) -> None:
        if self.thread_id:
            self.u32.PostThreadMessageW(self.thread_id, self.WM_QUIT, 0, 0)
