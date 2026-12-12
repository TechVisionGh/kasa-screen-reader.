"""Second source of focus information: classic Windows (MSAA) focus events.

Why this exists
---------------
Some programs report focus correctly to old-style screen readers but not through UI Automation. The new
WhatsApp Desktop is the clearest case: it is a WinUI 3 window (class Microsoft.UI.Content.DesktopChildSiteBridge)
with a WebView2 web page inside. UI Automation keeps saying "focus is on the empty WinUI host" while Tab and
the arrow keys move focus around inside the web page. The web engine (Chromium) still raises the classic
EVENT_OBJECT_FOCUS WinEvent for every move, which is what NVDA listens to as well.

This module listens for that WinEvent on its own message-pumping thread and keeps only the newest one.
The UIA reader thread then turns it into a UI Automation element (IUIAutomation::ElementFromIAccessible),
so everything else in Kasa keeps working with one kind of element.

Nothing here reads names or text; it only records which window/object took focus and when.
"""
from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Optional, Tuple

EVENT_OBJECT_FOCUS = 0x8005
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
OBJID_CARET, OBJID_CURSOR = -8, -9
WM_QUIT = 0x0012

#: (hwnd, id_object, id_child, monotonic time)
FocusEvent = Tuple[int, int, int, float]


class FocusEventStore:
    """Thread-safe holder of the newest focus WinEvent (pure logic, testable anywhere)."""

    def __init__(self, max_age: float = 3.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._lock = threading.Lock()
        self._latest: Optional[FocusEvent] = None
        self.max_age = max_age
        self._clock = clock
        self.count = 0

    def record(self, hwnd: int, id_object: int, id_child: int) -> bool:
        if id_object in (OBJID_CARET, OBJID_CURSOR) or not hwnd:
            return False
        with self._lock:
            self._latest = (int(hwnd), int(id_object), int(id_child), self._clock())
            self.count += 1
        return True

    def take(self) -> Optional[FocusEvent]:
        """Newest event not yet used, or None. Events older than max_age are dropped (they are stale)."""
        with self._lock:
            ev, self._latest = self._latest, None
        if ev is None or self._clock() - ev[3] > self.max_age:
            return None
        return ev


class FocusWinEvents:  # pragma: no cover - Windows only
    """Runs SetWinEventHook(EVENT_OBJECT_FOCUS) out of context on a dedicated thread."""

    def __init__(self, on_event: Callable[[], None], log: Callable[[str], None] = lambda s: None) -> None:
        self.store = FocusEventStore()
        self._on_event = on_event
        self._log = log
        self._thread: Optional[threading.Thread] = None
        self._tid = 0
        self._proc = None  # keep the ctypes callback alive
        self.active = False

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready,), name="kasa-winevents", daemon=True)
        self._thread.start()
        ready.wait(2.0)
        return self.active

    def take(self) -> Optional[FocusEvent]:
        return self.store.take()

    def _run(self, ready: threading.Event) -> None:
        import ctypes
        from ctypes import wintypes

        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32")
        proc_type = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                       wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

        def callback(_hook, _event, hwnd, id_object, id_child, _thread, _time):
            try:
                if self.store.record(hwnd or 0, id_object, id_child):
                    self._on_event()
            except Exception:
                pass

        self._proc = proc_type(callback)
        u32.SetWinEventHook.restype = wintypes.HANDLE
        u32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, proc_type,
                                        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        hook = u32.SetWinEventHook(EVENT_OBJECT_FOCUS, EVENT_OBJECT_FOCUS, None, self._proc, 0, 0,
                                   WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        self._tid = k32.GetCurrentThreadId()
        self.active = bool(hook)
        if not hook:
            self._log(f"focus WinEvent hook failed: error {ctypes.get_last_error()}")
        ready.set()
        if not hook:
            return
        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
        u32.UnhookWinEvent(hook)
        self.active = False

    def stop(self) -> None:
        if self._tid:
            import ctypes
            ctypes.WinDLL("user32").PostThreadMessageW(self._tid, WM_QUIT, 0, 0)


def root_window(hwnd: int) -> int:  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32")
    u32.GetAncestor.restype = wintypes.HWND
    u32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    return int(u32.GetAncestor(hwnd, 2) or 0)  # GA_ROOT


def foreground_window() -> int:  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32")
    u32.GetForegroundWindow.restype = wintypes.HWND
    return int(u32.GetForegroundWindow() or 0)


WEB_CHILD_CLASSES = ("Chrome_RenderWidgetHostHWND", "Chrome_WidgetWin_0", "Chrome_WidgetWin_1",
                     "Intermediate D3D Window")


def wake_web_accessibility(top_hwnd: int) -> int:  # pragma: no cover - Windows only
    """Ask every embedded web engine window under top_hwnd to switch its accessibility tree on.

    Chromium/WebView2 builds its accessibility tree lazily: it starts when a client sends WM_GETOBJECT to its
    window. Inside a WinUI 3 host that request may never reach the web view, so Kasa sends it directly.
    Returns how many windows were asked.
    """
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32")
    found: list = []
    enum_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def visit(hwnd, _lparam):
        buf = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(hwnd, buf, 128)
        if buf.value in WEB_CHILD_CLASSES:
            found.append(hwnd)
        return True

    u32.EnumChildWindows(wintypes.HWND(top_hwnd), enum_proc(visit), 0)
    u32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, ctypes.c_ssize_t,
                                        wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    result = ctypes.c_size_t()
    for hwnd in found:
        for objid in (-4, -25):  # OBJID_CLIENT, UiaRootObjectId
            u32.SendMessageTimeoutW(hwnd, 0x003D, 0, objid, 0x0002, 250, ctypes.byref(result))
    return len(found)


SHELL_CLASSES = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")


def restore_focus_after_start(log=lambda s: None) -> str:  # pragma: no cover - Windows only
    """Give keyboard focus back to the program the user was in when they started Kasa.

    Starting a program from a desktop-shortcut hotkey can leave focus on the taskbar, so the first arrow keys
    did nothing and the user had to press Ctrl+Alt+K again. If the taskbar (or nothing) has focus, activate the
    top normal window, or the desktop when there is none. Returns the class name of the window activated.
    """
    import ctypes
    from ctypes import wintypes

    u32 = ctypes.WinDLL("user32")
    k32 = ctypes.WinDLL("kernel32")
    u32.GetForegroundWindow.restype = wintypes.HWND
    u32.GetWindow.restype = wintypes.HWND
    u32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    u32.GetTopWindow.restype = wintypes.HWND
    u32.FindWindowW.restype = wintypes.HWND
    u32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]

    def cls(h) -> str:
        buf = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(h, buf, 128)
        return buf.value

    fg = u32.GetForegroundWindow()
    if fg and cls(fg) not in SHELL_CLASSES:
        return ""
    dwm = ctypes.WinDLL("dwmapi")
    own_pid = k32.GetCurrentProcessId()
    target = None
    h = u32.GetTopWindow(None)
    while h:
        if u32.IsWindowVisible(h) and not u32.IsIconic(h) and not u32.GetWindow(h, 4):  # GW_OWNER: skip owned
            ex = u32.GetWindowLongW(h, -20)  # GWL_EXSTYLE
            cloaked = wintypes.DWORD()
            dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            c = cls(h)
            if not (ex & 0x80) and not cloaked.value and pid.value != own_pid and u32.GetWindowTextLengthW(h) > 0 \
                    and c not in SHELL_CLASSES and c not in ("Progman", "WorkerW"):
                target = h
                break
        h = u32.GetWindow(h, 2)  # GW_HWNDNEXT
    if target is None:
        target = u32.FindWindowW("Progman", None)  # the desktop
    if not target:
        return ""
    # Foreground rules: join the input of the current foreground thread so Windows allows the switch.
    fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
    me = k32.GetCurrentThreadId()
    attached = bool(fg_tid) and bool(u32.AttachThreadInput(me, fg_tid, True))
    try:
        u32.SetForegroundWindow(target)
    finally:
        if attached:
            u32.AttachThreadInput(me, fg_tid, False)
    name = cls(target)
    log(f"start: focus was on the taskbar; gave it back to {name}")
    return name
