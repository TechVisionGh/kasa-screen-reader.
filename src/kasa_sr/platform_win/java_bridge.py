"""Java Access Bridge client: speech for Java desktop programs (Swing/AWT), e.g. Oracle Forms clients,
Java banking and telecom back-office tools, SAP GUI for Java, IntelliJ-based IDEs.

Java programs do not use UI Automation; they expose accessibility through the Java Access Bridge DLL
(WindowsAccessBridge-64.dll, shipped with Java 7u6 and later). The bridge must be switched on once per
user with ``jabswitch -enable`` (in the Java bin folder). The bridge needs a message loop on the thread
that started it, so all calls run on one dedicated thread.
"""

from __future__ import annotations

import glob
import os
import queue
import sys
import threading
from typing import Any, Dict, Optional

from ..core.models import Role

ROLE_MAP: Dict[str, Role] = {
    "push button": Role.BUTTON, "toggle button": Role.BUTTON, "check box": Role.CHECKBOX,
    "radio button": Role.RADIO, "text": Role.EDIT, "password text": Role.PASSWORD_EDIT,
    "combo box": Role.COMBOBOX, "list": Role.LIST, "list item": Role.LIST_ITEM, "menu": Role.MENU,
    "menu item": Role.MENU_ITEM, "check box menu item": Role.MENU_ITEM, "radio button menu item": Role.MENU_ITEM,
    "menu bar": Role.MENU, "popup menu": Role.MENU, "page tab": Role.TAB, "page tab list": Role.TAB_LIST,
    "tree": Role.TREE, "table": Role.TABLE, "label": Role.TEXT, "dialog": Role.DIALOG, "frame": Role.WINDOW,
    "slider": Role.SLIDER, "spin box": Role.SLIDER, "progress bar": Role.PROGRESS, "hyperlink": Role.LINK,
    "panel": Role.REGION, "scroll pane": Role.REGION, "tool bar": Role.REGION, "status bar": Role.STATUS,
    "alert": Role.ALERT, "heading": Role.HEADING, "paragraph": Role.TEXT,
}


def raw_from_info(name: str, description: str, role_en: str, states_en: str, index: int, children: int,
                  x: int, y: int, w: int, h: int, value: Optional[str] = None) -> Dict[str, Any]:
    """Translate Java accessibility information into Kasa's normal property dictionary."""
    states = {s.strip() for s in states_en.lower().split(",") if s.strip()}
    role = ROLE_MAP.get(role_en.lower().strip(), Role.UNKNOWN)
    raw: Dict[str, Any] = {
        "runtime_id": f"jab:{role_en}:{name}:{index}:{x},{y},{w},{h}",
        "name": name, "role": role.value, "description": description or None,
        "left": x, "top": y, "width": w, "height": h,
        "disabled": "enabled" not in states and bool(states),
        "checked": "checked" in states, "expanded": "expanded" in states,
        "collapsed": "collapsed" in states and "expanded" not in states, "selected": "selected" in states,
        "readonly": role in (Role.EDIT,) and "editable" not in states,
        "is_password": role == Role.PASSWORD_EDIT, "localized_role": role_en,
    }
    if value and role != Role.PASSWORD_EDIT:
        raw["value"] = value
    return raw


def find_bridge_dll() -> Optional[str]:
    win = os.environ.get("WINDIR", r"C:\Windows")
    candidates = [os.path.join(win, "System32", "WindowsAccessBridge-64.dll")]
    for base in (os.environ.get("JAVA_HOME", ""), os.environ.get("ProgramFiles", r"C:\Program Files")):
        if base:
            candidates += glob.glob(os.path.join(base, "bin", "WindowsAccessBridge-64.dll"))
            candidates += glob.glob(os.path.join(base, "*", "*", "bin", "WindowsAccessBridge-64.dll"))
            candidates += glob.glob(os.path.join(base, "*", "bin", "WindowsAccessBridge-64.dll"))
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


class JavaAccessBridge:  # pragma: no cover - needs Windows + Java
    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Java Access Bridge needs Windows")
        self.dll_path = find_bridge_dll()
        if not self.dll_path:
            raise RuntimeError("Java Access Bridge not found (install Java 8 or later)")
        self._requests: "queue.Queue[tuple]" = queue.Queue()
        self._ready = threading.Event()
        self.error: Optional[str] = None
        threading.Thread(target=self._run, name="kasa-java-bridge", daemon=True).start()
        self._ready.wait(5)
        if self.error:
            raise RuntimeError(self.error)

    def _run(self) -> None:
        import ctypes
        import time
        from ctypes import wintypes
        try:
            jobject = ctypes.c_int64
            dll = ctypes.CDLL(self.dll_path)

            class ContextInfo(ctypes.Structure):
                _fields_ = [("name", ctypes.c_wchar * 1024), ("description", ctypes.c_wchar * 1024),
                            ("role", ctypes.c_wchar * 256), ("role_en_US", ctypes.c_wchar * 256),
                            ("states", ctypes.c_wchar * 256), ("states_en_US", ctypes.c_wchar * 256),
                            ("indexInParent", ctypes.c_int), ("childrenCount", ctypes.c_int),
                            ("x", ctypes.c_int), ("y", ctypes.c_int), ("width", ctypes.c_int), ("height", ctypes.c_int),
                            ("accessibleComponent", wintypes.BOOL), ("accessibleAction", wintypes.BOOL),
                            ("accessibleSelection", wintypes.BOOL), ("accessibleText", wintypes.BOOL),
                            ("accessibleInterfaces", wintypes.BOOL)]

            class TextInfo(ctypes.Structure):
                _fields_ = [("charCount", ctypes.c_int), ("caretIndex", ctypes.c_int), ("indexAtPoint", ctypes.c_int)]

            dll.Windows_run.restype = None
            dll.isJavaWindow.argtypes = [wintypes.HWND]
            dll.isJavaWindow.restype = wintypes.BOOL
            dll.getAccessibleContextWithFocus.argtypes = [wintypes.HWND, ctypes.POINTER(ctypes.c_long), ctypes.POINTER(jobject)]
            dll.getAccessibleContextWithFocus.restype = wintypes.BOOL
            dll.getAccessibleContextInfo.argtypes = [ctypes.c_long, jobject, ctypes.POINTER(ContextInfo)]
            dll.getAccessibleContextInfo.restype = wintypes.BOOL
            dll.getAccessibleTextInfo.argtypes = [ctypes.c_long, jobject, ctypes.POINTER(TextInfo), ctypes.c_int, ctypes.c_int]
            dll.getAccessibleTextInfo.restype = wintypes.BOOL
            dll.getAccessibleTextRange.argtypes = [ctypes.c_long, jobject, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p, ctypes.c_short]
            dll.getAccessibleTextRange.restype = wintypes.BOOL
            dll.releaseJavaObject.argtypes = [ctypes.c_long, jobject]
            dll.releaseJavaObject.restype = None
            dll.Windows_run()
        except Exception as exc:
            self.error = f"Java Access Bridge failed to load: {exc}"
            self._ready.set()
            return
        user32 = ctypes.WinDLL("user32")
        msg = wintypes.MSG()

        def pump(seconds: float) -> None:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                time.sleep(0.01)

        pump(0.5)  # the bridge finishes connecting to running Java programs through window messages
        self._ready.set()
        while True:
            pump(0.02)
            try:
                op, hwnd, reply = self._requests.get_nowait()
            except queue.Empty:
                continue
            result = None
            try:
                if op == "is_java":
                    result = bool(dll.isJavaWindow(hwnd))
                elif op == "focus":
                    vm, ac = ctypes.c_long(), jobject()
                    if dll.getAccessibleContextWithFocus(hwnd, ctypes.byref(vm), ctypes.byref(ac)):
                        info = ContextInfo()
                        if dll.getAccessibleContextInfo(vm, ac, ctypes.byref(info)):
                            value = None
                            if info.accessibleText and "password" not in info.role_en_US.lower():
                                ti = TextInfo()
                                if dll.getAccessibleTextInfo(vm, ac, ctypes.byref(ti), 0, 0) and ti.charCount > 0:
                                    n = min(ti.charCount, 500)
                                    buf = ctypes.create_unicode_buffer(n + 2)
                                    if dll.getAccessibleTextRange(vm, ac, 0, n - 1, buf, n + 1):
                                        value = buf.value
                            result = raw_from_info(info.name, info.description, info.role_en_US, info.states_en_US,
                                                   info.indexInParent, info.childrenCount, info.x, info.y,
                                                   info.width, info.height, value)
                        dll.releaseJavaObject(vm, ac)
            except Exception:
                result = None
            reply.put(result)

    def _call(self, op: str, hwnd: int, timeout: float = 0.5):
        reply: "queue.Queue[Any]" = queue.Queue()
        self._requests.put((op, hwnd, reply))
        try:
            return reply.get(timeout=timeout)
        except queue.Empty:
            return None

    def is_java_window(self, hwnd: int) -> bool:
        return bool(self._call("is_java", hwnd))

    def focused_raw(self, hwnd: int) -> Optional[Dict[str, Any]]:
        return self._call("focus", hwnd)


def foreground_window_class():  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32")
    u32.GetForegroundWindow.restype = wintypes.HWND
    hwnd = u32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, buf, 256)
    return hwnd, buf.value
