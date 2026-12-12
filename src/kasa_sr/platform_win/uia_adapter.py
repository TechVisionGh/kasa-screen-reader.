"""Windows UI Automation, MSAA/IAccessible, IAccessible2, and UAC/Secure Desktop adapter.

All platform data flows through ``normalize_from_raw`` so that the same
normalisation is exercised by the Linux test-suite and by the live Windows
runtime. Live UIA reading lives in ``UIAReader``; it must be created on the
thread that uses it (COM apartment rules).
"""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..core.models import AccessibleNode, Bounds, Role, SemanticOrigin, State, TableCellInfo

# --- UIA ControlType IDs (UIAutomationClient.h, UIA_*ControlTypeId) ----------
UIA_CONTROL_TYPE_MAP: Dict[int, Role] = {
    50000: Role.BUTTON,       # Button
    50001: Role.TABLE,        # Calendar (grid of days)
    50002: Role.CHECKBOX,     # CheckBox
    50003: Role.COMBOBOX,     # ComboBox
    50004: Role.EDIT,         # Edit
    50005: Role.LINK,         # Hyperlink
    50006: Role.IMAGE,        # Image
    50007: Role.LIST_ITEM,    # ListItem
    50008: Role.LIST,         # List
    50009: Role.MENU,         # Menu
    50010: Role.MENU,         # MenuBar
    50011: Role.MENU_ITEM,    # MenuItem
    50012: Role.PROGRESS,     # ProgressBar
    50013: Role.RADIO,        # RadioButton
    50015: Role.SLIDER,       # Slider
    50016: Role.SLIDER,       # Spinner
    50017: Role.STATUS,       # StatusBar
    50018: Role.TAB_LIST,     # Tab (the container)
    50019: Role.TAB,          # TabItem
    50020: Role.TEXT,         # Text
    50023: Role.TREE,         # Tree
    50024: Role.TREE_ITEM,    # TreeItem
    50026: Role.REGION,       # Group
    50028: Role.TABLE,        # DataGrid
    50029: Role.ROW,          # DataItem
    50030: Role.DOCUMENT,     # Document
    50031: Role.BUTTON,       # SplitButton
    50032: Role.WINDOW,       # Window
    50033: Role.REGION,       # Pane
    50035: Role.HEADER,       # HeaderItem
    50036: Role.TABLE,        # Table
    # 50037 is TitleBar, NOT dialog. Dialogs are detected via UIA_IsDialogPropertyId.
}

# --- MSAA ROLE_SYSTEM_* constants (oleacc.h) ----------------------------------
MSAA_ROLE_MAP: Dict[int, Role] = {
    0x08: Role.ALERT,         # ROLE_SYSTEM_ALERT
    0x09: Role.WINDOW,        # ROLE_SYSTEM_WINDOW
    0x0A: Role.REGION,        # ROLE_SYSTEM_CLIENT
    0x0B: Role.MENU,          # ROLE_SYSTEM_MENUPOPUP
    0x0C: Role.MENU_ITEM,     # ROLE_SYSTEM_MENUITEM
    0x0E: Role.APPLICATION,   # ROLE_SYSTEM_APPLICATION
    0x0F: Role.DOCUMENT,      # ROLE_SYSTEM_DOCUMENT
    0x10: Role.REGION,        # ROLE_SYSTEM_PANE
    0x11: Role.CHART,         # ROLE_SYSTEM_CHART
    0x12: Role.DIALOG,        # ROLE_SYSTEM_DIALOG
    0x14: Role.REGION,        # ROLE_SYSTEM_GROUPING
    0x17: Role.STATUS,        # ROLE_SYSTEM_STATUSBAR
    0x18: Role.TABLE,         # ROLE_SYSTEM_TABLE
    0x19: Role.HEADER,        # ROLE_SYSTEM_COLUMNHEADER
    0x1A: Role.ROW_HEADER,    # ROLE_SYSTEM_ROWHEADER
    0x1C: Role.ROW,           # ROLE_SYSTEM_ROW
    0x1D: Role.CELL,          # ROLE_SYSTEM_CELL
    0x1E: Role.LINK,          # ROLE_SYSTEM_LINK
    0x21: Role.LIST,          # ROLE_SYSTEM_LIST
    0x22: Role.LIST_ITEM,     # ROLE_SYSTEM_LISTITEM
    0x23: Role.TREE,          # ROLE_SYSTEM_OUTLINE
    0x24: Role.TREE_ITEM,     # ROLE_SYSTEM_OUTLINEITEM
    0x25: Role.TAB,           # ROLE_SYSTEM_PAGETAB
    0x28: Role.IMAGE,         # ROLE_SYSTEM_GRAPHIC
    0x29: Role.TEXT,          # ROLE_SYSTEM_STATICTEXT
    0x2A: Role.EDIT,          # ROLE_SYSTEM_TEXT (editable text)
    0x2B: Role.BUTTON,        # ROLE_SYSTEM_PUSHBUTTON
    0x2C: Role.CHECKBOX,      # ROLE_SYSTEM_CHECKBUTTON
    0x2D: Role.RADIO,         # ROLE_SYSTEM_RADIOBUTTON
    0x2E: Role.COMBOBOX,      # ROLE_SYSTEM_COMBOBOX
    0x30: Role.PROGRESS,      # ROLE_SYSTEM_PROGRESSBAR
    0x33: Role.SLIDER,        # ROLE_SYSTEM_SLIDER
    0x34: Role.SLIDER,        # ROLE_SYSTEM_SPINBUTTON
    0x38: Role.BUTTON,        # ROLE_SYSTEM_BUTTONDROPDOWN
    0x3C: Role.TAB_LIST,      # ROLE_SYSTEM_PAGETABLIST
    0x3E: Role.BUTTON,        # ROLE_SYSTEM_SPLITBUTTON
}

# --- UIA property IDs used by the live reader ---------------------------------
UIA_VALUE_VALUE = 30045
UIA_VALUE_IS_READONLY = 30046
UIA_TOGGLE_STATE = 30086
UIA_EXPAND_COLLAPSE_STATE = 30070
UIA_SELECTION_ITEM_IS_SELECTED = 30079
UIA_IS_REQUIRED_FOR_FORM = 30025
UIA_GRID_ITEM_ROW = 30064
UIA_GRID_ITEM_COLUMN = 30065
UIA_POSITION_IN_SET = 30152
UIA_SIZE_OF_SET = 30153
UIA_HEADING_LEVEL = 30173
UIA_IS_DIALOG = 30174
UIA_ITEM_STATUS = 30026
UIA_ACCELERATOR_KEY = 30006
UIA_ACCESS_KEY = 30007
UIA_LEVEL = 30154
UIA_LOCALIZED_CONTROL_TYPE = 30004
UIA_CLASS_NAME = 30012
UIA_FRAMEWORK_ID = 30024
UIA_ARIA_ROLE = 30101
UIA_TABLE_ITEM_PATTERN = 10013


@dataclass
class SecurityBoundaryStatus:
    is_windows: bool
    is_elevated: bool
    has_ui_access: bool
    secure_desktop_active: bool
    note: str


class WindowsAccessibilityAdapter:
    """
    Unified normalisation for Windows UIA, MSAA/IAccessible, and IAccessible2.
    On non-Windows hosts it still normalises raw property dictionaries (used by tests).
    """

    def __init__(self) -> None:
        self.is_windows = sys.platform == "win32"
        self.arch = platform.machine() or "AMD64"

    # ------------------------------------------------------------------ security
    def check_security_boundary(self) -> SecurityBoundaryStatus:
        """Report elevation, uiAccess and Secure Desktop status. Never bypasses Windows access controls."""
        if not self.is_windows:
            return SecurityBoundaryStatus(
                False, False, False, False,
                "Running on non-Windows host (simulation mode). Windows UAC/Secure Desktop checks require Windows 10/11.",
            )
        try:
            import ctypes
            from ctypes import wintypes

            advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
            advapi32.GetTokenInformation.argtypes = [
                wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)
            ]
            TOKEN_QUERY, TOKEN_ELEVATION, TOKEN_UIACCESS = 0x0008, 20, 26

            token = wintypes.HANDLE()
            elevated = ui_access = False
            if advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
                val, ret = wintypes.DWORD(), wintypes.DWORD()
                if advapi32.GetTokenInformation(token, TOKEN_ELEVATION, ctypes.byref(val), 4, ctypes.byref(ret)):
                    elevated = bool(val.value)
                val = wintypes.DWORD()
                if advapi32.GetTokenInformation(token, TOKEN_UIACCESS, ctypes.byref(val), 4, ctypes.byref(ret)):
                    ui_access = bool(val.value)
                kernel32.CloseHandle(token)

            user32.OpenInputDesktop.restype = wintypes.HANDLE
            hdesk = user32.OpenInputDesktop(0, False, 0x0001)
            secure = not hdesk  # access to input desktop denied => Winlogon/Secure Desktop likely active
            if hdesk:
                user32.CloseDesktop(hdesk)
            note = (
                "uiAccess active: elevated windows and UAC prompts are readable."
                if ui_access else
                "uiAccess not active: elevated (admin) windows and UAC prompts cannot be read. "
                "Requires a signed build with uiAccess=true installed under Program Files."
            )
            return SecurityBoundaryStatus(True, elevated, ui_access, secure, note)
        except Exception as exc:  # pragma: no cover - Windows only
            return SecurityBoundaryStatus(True, False, False, False, f"Security boundary check fallback: {exc}")

    # ------------------------------------------------------------- normalisation
    def normalize_from_raw(
        self,
        raw: Dict[str, Any],
        origin: SemanticOrigin = SemanticOrigin.UIA,
    ) -> AccessibleNode:
        """Normalise a raw UIA/MSAA/IA2 property dictionary into an AccessibleNode preserving property origins."""
        if origin == SemanticOrigin.UIA and "control_type_id" in raw:
            role = UIA_CONTROL_TYPE_MAP.get(int(raw["control_type_id"]), Role.UNKNOWN)
        elif origin in (SemanticOrigin.MSAA, SemanticOrigin.IA2) and "msaa_role_id" in raw:
            role = MSAA_ROLE_MAP.get(int(raw["msaa_role_id"]), Role.UNKNOWN)
        else:
            role = Role(raw["role"]) if raw.get("role") in {r.value for r in Role} else Role.UNKNOWN
        if raw.get("is_dialog"):
            role = Role.DIALOG
        if raw.get("is_password") and role == Role.EDIT:
            role = Role.PASSWORD_EDIT

        flag_map = {
            "disabled": State.DISABLED, "selected": State.SELECTED, "checked": State.CHECKED,
            "mixed": State.MIXED, "expanded": State.EXPANDED, "collapsed": State.COLLAPSED,
            "required": State.REQUIRED, "invalid": State.INVALID, "readonly": State.READONLY,
            "is_password": State.PASSWORD, "focused": State.FOCUSED,
        }
        states = State.NONE
        for key, flag in flag_map.items():
            if raw.get(key):
                states |= flag

        bounds = None
        if all(k in raw for k in ("left", "top", "width", "height")):
            bounds = Bounds(int(raw["left"]), int(raw["top"]), int(raw["width"]), int(raw["height"]))

        table_cell = None
        if raw.get("grid_row") is not None and raw.get("grid_column") is not None:
            table_cell = TableCellInfo(
                row=int(raw["grid_row"]) + 1, column=int(raw["grid_column"]) + 1,
                column_header=raw.get("column_header"), row_header=raw.get("row_header"),
            )

        prop_origins = {
            prop: origin
            for prop in ("name", "role", "value", "states", "bounds")
            if prop in raw or prop in ("role", "states")
        }

        return AccessibleNode(
            runtime_id=str(raw.get("runtime_id", "node-0")),
            name=str(raw.get("name", "") or ""),
            role=role,
            app_name=str(raw.get("app_name", "") or ""),
            window_title=str(raw.get("window_title", "") or ""),
            dialog_title=raw.get("dialog_title"),
            value=raw.get("value"),
            description=raw.get("description") or None,
            states=states,
            bounds=bounds,
            table_cell=table_cell,
            heading_level=raw.get("heading_level"),
            position_in_set=raw.get("position_in_set"),
            set_size=raw.get("set_size"),
            actions=list(raw.get("actions", [])),
            origin=origin,
            property_origins=prop_origins,
            is_protected=bool(raw.get("is_password", False)),
            shortcut=_format_shortcut(raw.get("accelerator_key"), raw.get("access_key")),
            tree_level=raw.get("tree_level"),
            item_status=(raw.get("item_status") or None),
            localized_role=(raw.get("localized_role") or None),
            class_name=str(raw.get("class_name", "") or ""),
            framework_id=str(raw.get("framework_id", "") or ""),
            automation_id=str(raw.get("automation_id", "") or ""),
        )


def _format_shortcut(accelerator: Optional[str], access_key: Optional[str]) -> Optional[str]:
    """'Ctrl+S' and/or 'Alt+F'. A bare access key letter becomes 'Alt+<letter>' only on menu bars;
    elsewhere it is spoken as the letter to press while the menu is open."""
    parts = []
    for key in (access_key, accelerator):
        key = (key or "").strip()
        if key and key not in parts:
            parts.append(key)
    if not parts:
        return None
    return " ".join(p.replace("Ctrl+", "Control ").replace("Shift+", "Shift ").replace("Alt+", "Alt ")
                    .replace("+", " ") for p in parts)


def _clean_variant(value: Any, expected: tuple) -> Any:
    """UIA returns a 'not supported' COM sentinel for missing properties; keep only plain values."""
    return value if isinstance(value, expected) else None


class UIAReader:  # pragma: no cover - requires Windows + comtypes
    """Live UI Automation reader. Create and use on a single COM-initialised thread."""

    def __init__(self) -> None:
        import comtypes  # type: ignore
        import comtypes.client  # type: ignore

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # thread already initialised
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as UIA  # type: ignore

        # CUIAutomation8 (Windows 8+) supports time limits and notification events; the old CUIAutomation
        # object silently ignores them, which lets one slow app freeze the reader for many seconds.
        try:
            self._uia = comtypes.client.CreateObject(UIA.CUIAutomation8, interface=UIA.IUIAutomation)
            self.uia_version = 8
        except Exception:
            self._uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
            self.uia_version = 1
        # Bound how long a hung provider can stall this reader thread.
        try:
            from comtypes.gen.UIAutomationClient import IUIAutomation2  # type: ignore
            uia2 = self._uia.QueryInterface(IUIAutomation2)
            uia2.ConnectionTimeout = 1500
            uia2.TransactionTimeout = 2500
        except Exception:
            pass
        self.adapter = WindowsAccessibilityAdapter()

    # ------------------------------------------------------------ deep focus
    # Windows that report focus to UI Automation as "on me" while focus really moves inside an embedded web
    # page or island (WhatsApp Desktop = WinUI 3 + WebView2). See platform_win/winevents.py.
    HOST_CLASSES = frozenset({
        "Microsoft.UI.Content.DesktopChildSiteBridge", "Windows.UI.Composition.DesktopWindowContentBridge",
        "Chrome_WidgetWin_0", "Chrome_WidgetWin_1", "Chrome_RenderWidgetHostHWND", "Intermediate D3D Window",
        "Microsoft.UI.Xaml.Controls.WebView2",
    })
    HOST_CONTROL_TYPES = frozenset({50033, 50032, 50025, 50026})  # pane, window, custom, group

    winevents = None          # FocusWinEvents, set by the runtime
    last_nav_key = 0.0        # time of the last navigation key (Tab, arrows...), set by the runtime
    deep_source = ""          # "winevent" / "search" / "" for the last focused_node() (diagnostics)

    @classmethod
    def is_host_like(cls, class_name: str, control_type: int, name: str) -> bool:
        """True for an empty container that is only hosting the real focus (pure logic, unit tested)."""
        if class_name == "#32769":
            return True  # the desktop root: Windows has lost track of focus inside the foreground program
        return class_name in cls.HOST_CLASSES and control_type in cls.HOST_CONTROL_TYPES and not (name or "").strip()

    # Empty containers Windows sometimes reports for a moment while switching windows. Saying "region" for
    # them is noise; NVDA and JAWS stay quiet and wait for the real control.
    SILENT_CLASSES = frozenset({"Windows.UI.Input.InputSite.WindowClass", "ForegroundStaging", "#32769",
                                "ApplicationManager_DesktopShellWindow"})

    @classmethod
    def is_silent_container(cls, class_name: str, role_value: str, name: str) -> bool:
        if (name or "").strip() and class_name != "#32769":
            return False
        return role_value == "region" and (class_name in cls.SILENT_CLASSES or class_name in cls.HOST_CLASSES)

    def _is_host(self, el: Any) -> bool:
        try:
            return self.is_host_like(el.CurrentClassName or "", int(el.CurrentControlType or 0), el.CurrentName or "")
        except Exception:
            return False

    def _record_focus_event(self, el: Any) -> None:
        import threading as _th
        import time as _time
        lock = self.__dict__.setdefault("_fe_lock", _th.Lock())
        with lock:
            self._focus_event = (el, _time.monotonic()) if el is not None else None
            self.focus_event_count = getattr(self, "focus_event_count", 0) + 1

    def _take_focus_event(self, max_age: float = 3.0) -> Any:
        import time as _time
        lock = self.__dict__.get("_fe_lock")
        if lock is None:
            return None
        with lock:
            ev, self._focus_event = getattr(self, "_focus_event", None), None
        if ev is None or _time.monotonic() - ev[1] > max_age:
            return None
        return ev[0]

    WEB_HOST_PROCESSES = frozenset({"msedgewebview2", "chrome", "msedge", "firefox"})

    def _event_belongs_to_foreground(self, el: Any) -> bool:
        try:
            pid = int(el.CurrentProcessId)
        except Exception:
            return False
        fg = foreground_process_id()
        return pid == fg or process_name(pid).lower() in self.WEB_HOST_PROCESSES

    def focused_element(self, poll: bool = False) -> Any:
        """The focused UIA element, looking inside hosts that hide the real focus. Raises like GetFocusedElement."""
        import time as _time
        now = _time.monotonic()
        if poll:
            self.deep_source = ""
            # NVDA's way: the focus event names the element that took focus. Use it straight away; asking
            # Windows "what has focus?" afterwards can still return the old control (Alt+Tab switcher, menus,
            # web pages), which made Kasa late or silent until a key was released.
            ev = self._take_focus_event(max_age=1.0)
            if ev and not self._is_host(ev) and self._accept_event(ev):
                self._event_el, self._event_time = ev, now
                self._deep_el, self.deep_source = ev, "event"
                return ev
        last = getattr(self, "_event_el", None)
        if last and now - getattr(self, "_event_time", 0.0) < 1.5:
            return last  # no newer event: keep it rather than flip back to a stale answer
        el = self._uia.GetFocusedElement()
        if el and self._is_host(el):
            deep = self._deep_focus(el, poll)
            if deep:
                return deep
        return el

    SHELL_PROCESSES = frozenset({"explorer", "searchhost", "startmenuexperiencehost", "shellexperiencehost",
                                 "applicationframehost", "textinputhost", "lockapp"})

    def _accept_event(self, el: Any) -> bool:
        """Focus events from the foreground program, its web views, or Windows itself (Alt+Tab, Start)."""
        try:
            pid = int(el.CurrentProcessId)
        except Exception:
            return False
        if pid == foreground_process_id():
            return True
        name = process_name(pid).lower()
        return name in self.WEB_HOST_PROCESSES or name in self.SHELL_PROCESSES

    def _deep_focus(self, host: Any, poll: bool) -> Any:
        import time as _time
        try:
            from .winevents import foreground_window
            key = self.runtime_key(host) + "|" + str(foreground_window())
        except Exception:
            key = self.runtime_key(host)
        if key != getattr(self, "_deep_host", None):
            self._deep_host, self._deep_el = key, None
            self._searched_for, self._searches = 0.0, 0
            self._webview_el = None
            try:
                from .winevents import foreground_window, wake_web_accessibility
                wake_web_accessibility(foreground_window())
            except Exception:
                pass
            self._wake_webview(host)
        if not poll:
            return getattr(self, "_deep_el", None)
        self.deep_source = ""
        uev = self._take_focus_event()
        if uev is not None and not self._is_host(uev) and self._event_belongs_to_foreground(uev):
            self._deep_el, self.deep_source = uev, "event"
            return uev
        ev = self.winevents.take() if self.winevents is not None else None
        if ev is not None:
            el = self._element_from_winevent(ev)
            if el:
                self._deep_el, self.deep_source = el, "winevent"
                return el
        # No usable WinEvent: after a navigation key, look for the element that has keyboard focus.
        now, nav = _time.monotonic(), self.last_nav_key
        if nav and nav != self._searched_for:
            self._searched_for, self._searches = nav, 0
        if getattr(self, "_event_time", 0.0) >= nav:
            nav = 0.0  # focus events are arriving: no need to search (each search cost 50-200 ms per key)
        if nav and self._searches < 2 and now - nav >= (0.12 if self._searches == 0 else 0.6):
            self._searches += 1
            el = self._find_keyboard_focus()
            if el is not None and self.runtime_key(el) != self.runtime_key(getattr(self, "_deep_el", None) or host):
                self._deep_el, self.deep_source = el, "search"
        return getattr(self, "_deep_el", None)

    WEBVIEW_CLASSES = ("Microsoft.UI.Xaml.Controls.WebView2", "Chrome_RenderWidgetHostHWND", "Chrome_WidgetWin_0")

    def _wake_webview(self, host: Any) -> None:
        """Find the embedded web view and ask for its first child: that switches Chromium's accessibility on."""
        try:
            from .winevents import foreground_window
            if process_name(foreground_process_id()).lower() == "explorer":
                return  # the desktop and taskbar have no embedded web view
            top = self._uia.ElementFromHandle(foreground_window())
            conds = [self._uia.CreatePropertyCondition(30012, c) for c in self.WEBVIEW_CLASSES]
            cond = self._uia.CreateOrConditionFromArray(conds) if hasattr(self._uia, "CreateOrConditionFromArray") \
                else self._uia.CreateOrCondition(conds[0], conds[1])
            wv = top.FindFirst(4, cond)
            if wv:
                self._webview_el = wv
                walker = self._uia.RawViewWalker
                child = walker.GetFirstChildElement(wv)
                if child:
                    _ = child.CurrentName  # touching the content builds the page's accessibility tree
        except Exception as exc:
            self.last_error = f"web view wake failed: {exc}"

    def _element_from_winevent(self, ev) -> Any:
        hwnd, id_object, id_child, _t = ev
        try:
            from .winevents import foreground_window, root_window
            fg = foreground_window()
            if fg and root_window(hwnd) != fg:
                return None  # focus event from another window
            import ctypes
            from comtypes.automation import VARIANT  # type: ignore
            if not hasattr(self, "_IAccessible"):
                import comtypes.client  # type: ignore
                comtypes.client.GetModule("oleacc.dll")
                from comtypes.gen.Accessibility import IAccessible  # type: ignore
                self._IAccessible = IAccessible
            acc = ctypes.POINTER(self._IAccessible)()
            child = VARIANT()
            oleacc = ctypes.oledll.oleacc
            oleacc.AccessibleObjectFromEvent(ctypes.c_void_p(hwnd), ctypes.c_long(id_object),
                                             ctypes.c_long(id_child), ctypes.byref(acc), ctypes.byref(child))
            if not acc:
                return None
            child_id = child.value if isinstance(child.value, int) else 0
            el = self._uia.ElementFromIAccessible(acc, child_id)
            if not el or self._is_host(el):
                return None
            return el
        except Exception as exc:
            self.last_error = f"WinEvent focus not usable: {exc}"
            return None

    def _search_near_last_focus(self, cond) -> Any:
        """Arrowing through a list moves focus to a neighbour, so look two levels above the last focused item
        first: a few dozen elements instead of the whole web view (about 70 ms per key in WhatsApp)."""
        last = getattr(self, "_deep_el", None)
        if last is None:
            return None
        try:
            walker = self._uia.ControlViewWalker
            area = walker.GetParentElement(last)
            if area:
                grand = walker.GetParentElement(area)
                if grand and not self._is_host(grand):
                    area = grand
            if not area or self._is_host(area):
                return None
            found = area.FindAll(4, cond)
            best = None
            for i in range(found.Length if found else 0):
                el = found.GetElement(i)
                if not self._is_host(el):
                    best = el
            return best
        except Exception:
            return None  # the old item is gone: fall back to the full search

    def _find_keyboard_focus(self) -> Any:
        try:
            import time as _time
            t0 = _time.monotonic()
            cond = self._uia.CreatePropertyCondition(30008, True)  # HasKeyboardFocus
            near = self._search_near_last_focus(cond)
            if near is not None:
                self.last_error = (f"keyboard focus search: near last item, "
                                   f"{int((_time.monotonic() - t0) * 1000)} ms")
                return near
            from .winevents import foreground_window
            # Search only inside the web view when there is one: the whole window took 2.7 s in WhatsApp.
            top = getattr(self, "_webview_el", None) or self._uia.ElementFromHandle(foreground_window())
            found = top.FindAll(4, cond)  # TreeScope_Descendants
            best = None
            n = found.Length if found else 0
            for i in range(n):
                el = found.GetElement(i)
                if not self._is_host(el):
                    best = el  # document order: the deepest/last match is the real focus
            scope = "webview" if getattr(self, "_webview_el", None) is not None else "window"
            self.last_error = (f"keyboard focus search: {n} matches, scope={scope}, "
                               f"{int((_time.monotonic() - t0) * 1000)} ms, uia events={getattr(self, 'focus_event_count', 0)}, "
                               f"winevents={self.winevents.store.count if self.winevents is not None else 0}")
            return best
        except Exception as exc:
            self.last_error = f"keyboard focus search failed: {exc}"
            return None

    def focused_node(self) -> Optional[AccessibleNode]:
        try:
            el = self.focused_element(poll=True)
        except Exception as exc:
            self.last_error = f"GetFocusedElement failed: {exc}"
            return None
        if not el:
            return None
        self.last_focus_el = el
        return self.element_to_node(el)

    def nearest_buffer_index(self, buffer, el: Any = None) -> Optional[int]:
        """Where focus is in the browse copy when the focused element itself is not in it.

        Keeps browse mode where you are instead of jumping to the top: looks at the focused element's contents
        first (a focused group or editor -> its first line), then at its parents (a focused span -> its link).
        """
        el = el if el is not None else getattr(self, "last_focus_el", None)
        if el is None or buffer is None or not buffer.items:
            return None
        index = {}
        for i, it in enumerate(buffer.items):
            index.setdefault(it.key, i)
        walker = self._uia.ControlViewWalker
        try:
            queue_, seen = [el], 0
            while queue_ and seen < 40:
                cur = queue_.pop(0)
                seen += 1
                child = walker.GetFirstChildElement(cur)
                while child and seen < 40:
                    k = self.runtime_key(child)
                    if k in index:
                        return index[k]
                    queue_.append(child)
                    child = walker.GetNextSiblingElement(child)
            cur = walker.GetParentElement(el)
            for _ in range(20):
                if not cur:
                    break
                k = self.runtime_key(cur)
                if k in index:
                    return index[k]
                cur = walker.GetParentElement(cur)
        except Exception:
            return None
        return None

    # ------------------------------------------------------------ browse mode
    WEB_FRAMEWORKS = {"Chrome", "Gecko", "MicrosoftEdge"}
    _P_NAME, _P_TYPE, _P_VALUE, _P_HEADING, _P_TOGGLE, _P_EXPAND = 30005, 30003, 30045, 30173, 30086, 30070
    _P_PASSWORD, _P_REQUIRED, _P_LANDMARK, _P_LANDMARK_NAME, _P_FRAMEWORK = 30019, 30025, 30157, 30158, 30024
    MAX_BROWSE_ELEMENTS = 15000

    def web_document_for_focus(self):
        """(document element, focused element) when focus is inside a web page or web-based app."""
        try:
            el = self.focused_element()
        except Exception:
            return None, None
        if not el:
            return None, None
        try:
            if el.CurrentFrameworkId not in self.WEB_FRAMEWORKS:
                return None, el
        except Exception:
            return None, el
        walker = self._uia.ControlViewWalker
        cur, doc, depth = el, None, 0
        self.last_application_role = False
        while cur and depth < 80:
            try:
                if doc is None:
                    # role="application" (VS Code, Google Docs editors, games): the page handles its own keys,
                    # so it must stay in focus mode, as the ARIA specification requires.
                    try:
                        if str(cur.GetCurrentPropertyValue(UIA_ARIA_ROLE) or "").lower() == "application":
                            self.last_application_role = True
                    except Exception:
                        pass
                if cur.CurrentControlType == 50030 and cur.CurrentFrameworkId in self.WEB_FRAMEWORKS:
                    doc = cur  # keep climbing: the outermost web document is the page (iframes are inside)
                cur = walker.GetParentElement(cur)
            except Exception:
                break
            depth += 1
        return doc, el

    @staticmethod
    def runtime_key(el: Any) -> str:
        try:
            rid = el.GetRuntimeId()
            return ".".join(str(x) for x in rid) if rid else ""
        except Exception:
            return ""

    def build_browse_buffer(self, doc: Any):
        """Read the whole document once (one cross-process call with a cache request)."""
        from ..reading.browse_buffer import (BrowseBuffer, BrowseItem, BUTTON, CHECKBOX, COMBO, EDIT, GRAPHIC,
                                             HEADING, LANDMARK, LINK, LIST, LIST_ITEM, RADIO, SEPARATOR, TABLE, TEXT)
        type_kind = {50020: TEXT, 50005: LINK, 50000: BUTTON, 50031: BUTTON, 50004: EDIT, 50003: COMBO,
                     50002: CHECKBOX, 50013: RADIO, 50008: LIST, 50007: LIST_ITEM, 50006: GRAPHIC, 50036: TABLE,
                     50028: TABLE, 50038: SEPARATOR}
        cr = self._uia.CreateCacheRequest()
        for pid in (self._P_NAME, self._P_TYPE, self._P_VALUE, self._P_HEADING, self._P_TOGGLE, self._P_EXPAND,
                    self._P_PASSWORD, self._P_REQUIRED, self._P_LANDMARK, self._P_LANDMARK_NAME):
            cr.AddProperty(pid)
        elements = doc.FindAllBuildCache(4, self._uia.ContentViewCondition, cr)  # 4 = TreeScope_Descendants
        items: List[BrowseItem] = []
        container_text = ""
        count = min(elements.Length, self.MAX_BROWSE_ELEMENTS) if elements else 0

        def cached(e, pid, types):
            try:
                v = e.GetCachedPropertyValue(pid)
                return v if isinstance(v, types) else None
            except Exception:
                return None

        for i in range(count):
            e = elements.GetElement(i)
            ctype = cached(e, self._P_TYPE, (int,)) or 0
            name = (cached(e, self._P_NAME, (str,)) or "").strip()
            level = cached(e, self._P_HEADING, (int,)) or 0
            landmark = cached(e, self._P_LANDMARK, (int,)) or 0
            if landmark:
                lname = cached(e, self._P_LANDMARK_NAME, (str,)) or "landmark"
                items.append(BrowseItem(LANDMARK, f"{name} {lname}".strip(), key=self.runtime_key(e), handle=e))
            if 80051 <= level <= 80059:
                kind = HEADING
            else:
                kind = type_kind.get(ctype)
            if kind is None:
                continue
            if kind == TEXT:
                # Skip text that repeats its link/button/heading/list item ("Home link" then "Home").
                if not name or (container_text and name in container_text):
                    continue
            item = BrowseItem(kind, name, key=self.runtime_key(e), handle=e)
            if kind == HEADING:
                item.level = level - 80050
            if kind in (EDIT, COMBO):
                item.value = cached(e, self._P_VALUE, (str,))
                item.protected = bool(cached(e, self._P_PASSWORD, (bool,)))
                if cached(e, self._P_REQUIRED, (bool,)):
                    item.states.append("required")
            if kind in (CHECKBOX, RADIO):
                t = cached(e, self._P_TOGGLE, (int,))
                item.states.append({1: "checked", 2: "half checked"}.get(t, "not checked"))
            if kind == COMBO and cached(e, self._P_EXPAND, (int,)) == 1:
                item.states.append("expanded")
            container_text = name if kind in (LINK, BUTTON, HEADING, LIST_ITEM) and len(name) < 600 else ""
            items.append(item)
        title = ""
        try:
            title = doc.CurrentName or ""
        except Exception:
            pass
        return BrowseBuffer(items, title=title, doc_key=self.runtime_key(doc) + "|" + title)

    def activate(self, item: Any, focus_only: bool = False) -> str:
        """Press a link/button, toggle a checkbox, select an item, or move focus into a field."""
        el = item.handle
        if el is None:
            return "none"
        if focus_only:
            try:
                el.SetFocus()
                return "focused"
            except Exception:
                return "failed"
        from comtypes.gen.UIAutomationClient import (IUIAutomationInvokePattern,  # type: ignore
                                                     IUIAutomationSelectionItemPattern, IUIAutomationTogglePattern)
        for pid, iface, method in ((10015, IUIAutomationTogglePattern, "Toggle"),
                                   (10000, IUIAutomationInvokePattern, "Invoke"),
                                   (10010, IUIAutomationSelectionItemPattern, "Select")):
            try:
                pat = el.GetCurrentPattern(pid)
                if pat:
                    getattr(pat.QueryInterface(iface), method)()
                    return method.lower()
            except Exception:
                continue
        try:
            el.SetFocus()
            return "focused"
        except Exception:
            return "failed"

    def scroll_into_view(self, item: Any) -> None:
        """Keep the page scrolled to the browse cursor (shows low-vision users where it is, and makes
        social media feeds load more posts as you read down)."""
        try:
            from comtypes.gen.UIAutomationClient import IUIAutomationScrollItemPattern  # type: ignore
            pat = item.handle.GetCurrentPattern(10017)
            if pat:
                pat.QueryInterface(IUIAutomationScrollItemPattern).ScrollIntoView()
        except Exception:
            pass

    # ---------------------------------------------------------------- events
    def register_events(self, on_focus, on_notification, on_live_region) -> List[str]:
        """Subscribe to UIA events. Handlers run on UIA's threads and must only queue work.

        on_focus()                                   -> focus moved (Kasa re-reads focus at once)
        on_notification(pid, kind, processing, text) -> an app asked screen readers to announce text
        on_live_region(pid, text)                    -> a live region changed (chat messages, alerts)
        Returns the list of event types registered (some need newer Windows versions).
        """
        import comtypes  # type: ignore
        from comtypes import COMObject  # type: ignore
        from comtypes.gen import UIAutomationClient as UIA  # type: ignore

        registered: List[str] = []
        root = self._uia.GetRootElement()
        reader = self

        class FocusSink(COMObject):
            _com_interfaces_ = [UIA.IUIAutomationFocusChangedEventHandler]

            def HandleFocusChangedEvent(self, sender):  # noqa: N802 - COM name
                try:
                    # Keep the element the event is about (NVDA/JAWS work from it): some hosts never update
                    # GetFocusedElement (WhatsApp Desktop), but the web page inside still raises the event.
                    el = sender.QueryInterface(UIA.IUIAutomationElement) if sender else None
                    reader._record_focus_event(el)
                except Exception:
                    pass
                try:
                    on_focus()
                except Exception:
                    pass

        class NotificationSink(COMObject):
            _com_interfaces_ = [UIA.IUIAutomationNotificationEventHandler]

            def HandleNotificationEvent(self, sender, kind, processing, display, activity):  # noqa: N802
                try:
                    pid = sender.CurrentProcessId if sender else 0
                    on_notification(pid, int(kind), int(processing), str(display or ""))
                except Exception:
                    pass

        class EventSink(COMObject):
            _com_interfaces_ = [UIA.IUIAutomationEventHandler]

            def HandleAutomationEvent(self, sender, event_id):  # noqa: N802
                try:
                    if event_id in (20024, 20023) and sender:  # LiveRegionChanged, SystemAlert (role=alert)
                        text = sender.CurrentName or ""
                        if not text:
                            try:
                                text = sender.GetCurrentPropertyValue(UIA_VALUE_VALUE) or ""
                            except Exception:
                                text = ""
                        if not text:
                            # Web pages usually leave the region itself unnamed: read the text inside it.
                            try:
                                found = sender.FindAll(4, reader._uia.CreatePropertyCondition(30003, 50020))
                                parts = []
                                for i in range(min(found.Length if found else 0, 20)):
                                    t = (found.GetElement(i).CurrentName or "").strip()
                                    if t and t not in parts:
                                        parts.append(t)
                                text = " ".join(parts)[:400]
                            except Exception:
                                text = ""
                        on_live_region(sender.CurrentProcessId, str(text), event_id == 20023)
                except Exception:
                    pass

        self._sinks = [FocusSink(), NotificationSink(), EventSink()]
        try:
            self._uia.AddFocusChangedEventHandler(None, self._sinks[0])
            registered.append("focus")
        except Exception:
            pass
        try:
            uia5 = self._uia.QueryInterface(UIA.IUIAutomation5)
            uia5.AddNotificationEventHandler(root, 7, None, self._sinks[1])  # 7 = TreeScope_Subtree
            registered.append("notification")
        except Exception:
            pass
        try:
            self._uia.AddAutomationEventHandler(20024, root, 7, None, self._sinks[2])
            registered.append("live region")
        except Exception:
            pass
        try:
            self._uia.AddAutomationEventHandler(20023, root, 7, None, self._sinks[2])
            registered.append("alerts")
        except Exception:
            pass
        return registered

    def unregister_events(self) -> None:
        try:
            self._uia.RemoveAllEventHandlers()
        except Exception:
            pass

    def visible_text(self, el: Any = None) -> Optional[str]:
        """All visible text of a text control (used to watch terminals for new output)."""
        try:
            from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern  # type: ignore
            el = el or self.focused_element()
            pat = el.GetCurrentPattern(self.TEXT_PATTERN_ID)
            if not pat:
                return None
            ranges = pat.QueryInterface(IUIAutomationTextPattern).GetVisibleRanges()
            return "".join(ranges.GetElement(i).GetText(-1) for i in range(ranges.Length))
        except Exception:
            return None

    def _table_headers(self, el: Any) -> Dict[str, str]:
        """Column and row header names for a table or grid cell (Excel, Access datasheets, web tables)."""
        out: Dict[str, str] = {}
        try:
            from comtypes.gen.UIAutomationClient import IUIAutomationTableItemPattern  # type: ignore
            pat = el.GetCurrentPattern(UIA_TABLE_ITEM_PATTERN)
            if not pat:
                return out
            ti = pat.QueryInterface(IUIAutomationTableItemPattern)
            for attr, key in (("GetCurrentColumnHeaderItems", "column_header"), ("GetCurrentRowHeaderItems", "row_header")):
                arr = getattr(ti, attr)()
                names = [arr.GetElement(i).CurrentName for i in range(min(arr.Length, 3))] if arr else []
                names = [n for n in names if n]
                if names:
                    out[key] = " ".join(names)
        except Exception:
            pass
        return out

    def dialog_text(self, max_lines: int = 8) -> str:
        """Static text of the dialog that has focus (message boxes, warnings), like NVDA reads on open."""
        try:
            el = self.focused_element()
            walker = self._uia.ControlViewWalker
            cur, depth = el, 0
            dialog = None
            while cur and depth < 30:
                if cur.CurrentControlType == 50032 and (cur.CurrentClassName == "#32770" or
                                                         bool(cur.GetCurrentPropertyValue(UIA_IS_DIALOG) is True)):
                    dialog = cur
                    break
                cur = walker.GetParentElement(cur)
                depth += 1
            if dialog is None:
                return ""
            cond = self._uia.CreatePropertyCondition(30003, 50020)  # ControlType == Text
            texts = dialog.FindAll(4, cond)
            focused_name = el.CurrentName or ""
            lines: List[str] = []
            for i in range(min(texts.Length, 40)):
                name = (texts.GetElement(i).CurrentName or "").strip()
                if name and name != focused_name and name not in lines:
                    lines.append(name)
                if len(lines) >= max_lines:
                    break
            return " ".join(lines)[:600]
        except Exception:
            return ""

    TEXT_PATTERN_ID = 10014
    UNIT_CHARACTER, UNIT_WORD, UNIT_LINE = 0, 2, 3

    def read_caret(self, unit: int) -> Optional[str]:
        """Text at the caret of the focused control (character, word or line), or None if not exposed.

        Returns None for password fields: their contents are never read.
        """
        from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern  # type: ignore
        # The element Kasa last announced comes first: in WhatsApp and other WebView2 apps Windows can name the
        # empty host window as "focused" while the message box really has the caret.
        candidates = []
        last = getattr(self, "last_focus_el", None)
        if last:
            candidates.append(last)
        try:
            el = self.focused_element()
            if el:
                candidates.append(el)
        except Exception:
            pass
        for el in candidates:
            try:
                if el.CurrentIsPassword:
                    return None
                pat = el.GetCurrentPattern(self.TEXT_PATTERN_ID)
                if not pat:
                    continue
                pat = pat.QueryInterface(IUIAutomationTextPattern)
                rng = None
                sel = pat.GetSelection()
                if sel and sel.Length:
                    rng = sel.GetElement(0).Clone()
                if not rng:
                    try:  # TextPattern2.GetCaretRange: Chromium editors report the caret even with no selection
                        from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern2  # type: ignore
                        p2 = el.GetCurrentPattern(10024).QueryInterface(IUIAutomationTextPattern2)
                        rng, _active = p2.GetCaretRange()
                    except Exception:
                        rng = None
                if not rng:
                    continue
                rng.ExpandToEnclosingUnit(unit)
                return rng.GetText(-1)
            except Exception as exc:
                self.last_error = f"caret read failed: {exc}"
                continue
        if candidates:
            self.last_error = "caret read: no text pattern on the focused control"
        return None

    # Everything element_to_node reads, fetched in ONE cross-process call (NVDA/JAWS do the same). Dozens of
    # separate calls into a busy program (Explorer during Windows+D, a chat app) made Kasa and the program slow.
    NODE_PROPS = (30005, 30003, 30013, 30010, 30019, 30008, 30001, 30006, 30007, 30026, 30004, 30012, 30024,
                  30011, 30002, UIA_VALUE_VALUE, UIA_VALUE_IS_READONLY, UIA_TOGGLE_STATE, UIA_EXPAND_COLLAPSE_STATE,
                  UIA_SELECTION_ITEM_IS_SELECTED, UIA_IS_REQUIRED_FOR_FORM, UIA_IS_DIALOG, UIA_HEADING_LEVEL,
                  UIA_POSITION_IN_SET, UIA_SIZE_OF_SET, UIA_GRID_ITEM_ROW, UIA_GRID_ITEM_COLUMN, UIA_LEVEL)

    def _node_cache_request(self):
        cr = getattr(self, "_node_cr", None)
        if cr is None:
            cr = self._uia.CreateCacheRequest()
            for pid in self.NODE_PROPS:
                try:
                    cr.AddProperty(pid)
                except Exception:
                    pass
            self._node_cr = cr
        return cr

    def element_to_node(self, el: Any) -> AccessibleNode:
        raw: Dict[str, Any] = {}
        cached = False
        try:
            el = el.BuildUpdatedCache(self._node_cache_request())
            cached = True
        except Exception:
            pass

        def prop(pid: int, expected: tuple) -> Any:
            try:
                v = el.GetCachedPropertyValue(pid) if cached else el.GetCurrentPropertyValue(pid)
                return _clean_variant(v, expected)
            except Exception:
                return None

        def text(pid: int) -> str:
            return prop(pid, (str,)) or ""

        pid_proc = prop(30002, (int,)) or 0
        try:
            rid = el.GetRuntimeId()
            raw["runtime_id"] = ".".join(str(x) for x in rid) if rid else f"pid{pid_proc}-{id(el)}"
        except Exception:
            raw["runtime_id"] = f"anon-{id(el)}"
        raw["name"] = text(30005)
        raw["control_type_id"] = prop(30003, (int,)) or 0
        raw["description"] = text(30013)
        enabled = prop(30010, (bool,))
        raw["disabled"] = enabled is False
        raw["is_password"] = bool(prop(30019, (bool,)))
        raw["focused"] = bool(prop(30008, (bool,)))

        value = prop(UIA_VALUE_VALUE, (str,))
        if value is not None and not raw["is_password"]:
            raw["value"] = value
        raw["readonly"] = bool(prop(UIA_VALUE_IS_READONLY, (bool,))) and raw["control_type_id"] == 50004
        toggle = prop(UIA_TOGGLE_STATE, (int,))
        if toggle == 1:
            raw["checked"] = True
        elif toggle == 2:
            raw["mixed"] = True
        ec = prop(UIA_EXPAND_COLLAPSE_STATE, (int,))
        if ec == 0:
            raw["collapsed"] = True
        elif ec in (1, 2):
            raw["expanded"] = True
        raw["selected"] = bool(prop(UIA_SELECTION_ITEM_IS_SELECTED, (bool,)))
        raw["required"] = bool(prop(UIA_IS_REQUIRED_FOR_FORM, (bool,)))
        raw["is_dialog"] = bool(prop(UIA_IS_DIALOG, (bool,)))
        level = prop(UIA_HEADING_LEVEL, (int,))
        if level and 80051 <= level <= 80059:
            raw["role"] = Role.HEADING.value
            raw["heading_level"] = level - 80050
        pos, size = prop(UIA_POSITION_IN_SET, (int,)), prop(UIA_SIZE_OF_SET, (int,))
        if pos and size:
            raw["position_in_set"], raw["set_size"] = pos, size
        row, col = prop(UIA_GRID_ITEM_ROW, (int,)), prop(UIA_GRID_ITEM_COLUMN, (int,))
        if row is not None and col is not None:
            raw["grid_row"], raw["grid_column"] = row, col
        rect = prop(30001, (tuple, list))
        if rect and len(rect) == 4:
            raw.update(left=int(rect[0]), top=int(rect[1]), width=int(rect[2]), height=int(rect[3]))

        raw["accelerator_key"] = text(30006)
        raw["access_key"] = text(30007)
        raw["item_status"] = text(30026)
        raw["localized_role"] = text(30004)
        raw["class_name"] = text(30012)
        raw["framework_id"] = text(30024)
        raw["automation_id"] = text(30011)
        lvl = prop(UIA_LEVEL, (int,))
        if lvl:
            raw["tree_level"] = lvl
        if row is not None and col is not None:
            raw.update(self._table_headers(el))
        pid = pid_proc
        # The app is the program that owns the window, not the engine drawing inside it (WhatsApp, Teams and
        # the new Outlook draw with msedgewebview2.exe; that name would mean nothing to the user).
        fg_pid = foreground_process_id()
        raw["app_name"] = process_name(fg_pid or pid) if (fg_pid or pid) else ""
        raw["window_title"] = foreground_window_title()
        node = self.adapter.normalize_from_raw(raw, SemanticOrigin.UIA)
        if level and 80051 <= level <= 80059:
            node.role = Role.HEADING
        if raw.get("class_name") in TERMINAL_CLASSES:
            node.role = Role.TERMINAL  # PowerShell, Command Prompt, WSL: in Windows Terminal or the classic console
        return node


# ----------------------------------------------------------------- win32 helpers
def process_name(pid: int) -> str:  # pragma: no cover - Windows only
    if sys.platform != "win32" or not pid:
        return ""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            name = buf.value.rsplit("\\", 1)[-1]
            return name[:-4] if name.lower().endswith(".exe") else name
        return ""
    finally:
        kernel32.CloseHandle(h)


def foreground_process_id() -> int:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32")
    u32.GetForegroundWindow.restype = wintypes.HWND
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


#: Windows Terminal draws with TermControl; the classic console (conhost) is ConsoleWindowClass.
TERMINAL_CLASSES = ("ConsoleWindowClass", "TermControl", "WindowsTerminal.TermControl")

PLACE_NAMES = {"Progman": "Desktop", "WorkerW": "Desktop", "Shell_TrayWnd": "Taskbar",
               "Shell_SecondaryTrayWnd": "Taskbar"}


def foreground_window_title() -> str:  # pragma: no cover - Windows only
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return ""
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    place = PLACE_NAMES.get(cls.value)
    if place:
        return place  # "Program Manager" means nothing to a user: say where they are
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value
