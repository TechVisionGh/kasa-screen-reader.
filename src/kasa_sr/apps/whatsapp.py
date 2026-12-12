"""WhatsApp Desktop support: incoming and outgoing messages, typing / recording, voice notes, media, chat inbox.

Built on Chat Media Access 1.0.9, the NVDA add-on by Tech Vision GH (the author of Kasa), moved from NVDA's
IAccessible2 objects to UI Automation. What it does, without any key press:

* new messages in the open chat are spoken once, with the sender in groups ("Kofi: see you at 5");
* messages you send are confirmed ("You sent: on my way");
* "Ama is typing", "Kofi is recording audio", "Ama and Kofi are typing";
* voice notes with sender and length, stickers / photos / videos / GIFs by type;
* a per-chat inbox of messages received this session (Kasa+Shift+W), newest received (Kasa+Alt+W);
* Escape in the message box moves to the newest message, so the arrow keys read the conversation;
  Ctrl+W closes the chat.

Privacy (as in the add-on): only the open chat is read, nothing is written to disk, nothing is sent anywhere.
Background reading (another app in front) is off unless you turn it on.
"""
from __future__ import annotations

import queue
import threading
import time
import traceback
from collections import deque
from datetime import datetime
from typing import Any, Callable, List, Optional, Tuple

from . import chat_format as fmt
from .chat_rows import (activity_from_text, direction_from_classes, header_title_and_activity, is_marked_row,
                        recent_message_time, recent_outgoing_text, row_message)
from .chat_tracker import Message, Tracker

WHATSAPP_PROCESSES = ("whatsapp.root", "whatsapp", "whatsappdesktop")
MAIN_LANDMARK = 80002
P_NAME, P_TYPE, P_CLASS, P_AID, P_LANDMARK = 30005, 30003, 30012, 30011, 30157
T_TEXT, T_BUTTON, T_GROUP, T_LINK, T_EDIT, T_DATAITEM, T_IMAGE = 50020, 50000, 50026, 50005, 50004, 50029, 50006


def is_whatsapp(app_name: str) -> bool:
    return (app_name or "").lower() in WHATSAPP_PROCESSES


class CachedNode:
    """A plain snapshot of one element (read in one cross-process call for the whole chat)."""

    __slots__ = ("el", "name", "ctype", "cls", "aid", "children")

    def __init__(self, el, name, ctype, cls, aid, children):
        self.el, self.name, self.ctype, self.cls, self.aid, self.children = el, name, ctype, cls, aid, children


def parse_pane(pane: CachedNode) -> Tuple[str, Optional[Tuple[str, str]], List[Tuple[Message, Any]], bool]:
    """(title, activity, [(message, element)], has_composer) from a snapshot of WhatsApp's chat pane.

    Pure logic over CachedNode trees, so it is unit tested with hand-made trees.
    """
    top = pane
    while len(top.children) == 1:  # wrappers around the whole pane
        top = top.children[0]
    children = top.children

    def has_rows(n: CachedNode) -> bool:
        return any(is_marked_row(x.cls) or direction_from_classes(x.cls) is not None or x.ctype == T_EDIT
                   for x in _walk(n))

    header = children[0] if children and not has_rows(children[0]) else None
    rest = children[1:] if header is not None else children
    header_items: List[Tuple[str, str]] = []
    if header is not None:
        for n in _walk(header):
            kind = {T_TEXT: "text", T_BUTTON: "button", T_GROUP: "group", T_LINK: "group"}.get(n.ctype, "")
            if kind and n is not header:
                header_items.append((kind, n.name))
        if not header_items and header.name:
            header_items.append(("text", header.name))
    title, activity = header_title_and_activity(header_items)

    rows: List[Tuple[Message, Any]] = []
    has_composer = False
    marked_anywhere = any(is_marked_row(n.cls) for c in rest for n in _walk(c))
    loose_activity = None

    def visit(node: CachedNode, parents: List[str]) -> None:
        nonlocal has_composer, loose_activity
        if node.ctype == T_EDIT:
            has_composer = True
            return
        candidate = is_marked_row(node.cls) or direction_from_classes(node.cls) is not None or (
            node.ctype == T_DATAITEM and not marked_anywhere)
        if candidate and (node.name or node.children):
            controls, texts = [], []
            for leaf in _walk(node):
                if leaf is node or not leaf.name:
                    continue
                if leaf.ctype == T_BUTTON:
                    controls.append(leaf.name)
                elif leaf.ctype in (T_TEXT, T_IMAGE) and not leaf.children:
                    texts.append(leaf.name)
            msg = row_message(_key(node), node.name, node.cls, list(reversed(parents[-3:])), controls, texts,
                              grid=node.ctype == T_DATAITEM)
            if msg is not None:
                rows.append((msg, node.el))
                return
        if not node.children and node.ctype == T_TEXT and node.name:
            status = activity_from_text(node.name)  # group chats can show "Ama is typing…" below the messages
            if status and (loose_activity is None or status[1]):
                loose_activity = status
        for child in node.children:
            visit(child, parents + [node.cls])

    for child in rest:
        visit(child, [top.cls])
    return title, activity or loose_activity, rows, has_composer


def _walk(node: CachedNode):
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def _key(node: CachedNode) -> str:
    try:
        rid = node.el.GetRuntimeId()
        return ".".join(str(x) for x in rid)
    except Exception:
        return f"{node.cls}|{node.name}"


class WhatsAppMonitor:  # pragma: no cover - Windows only (logic above is tested)
    INTERVAL, BACKGROUND_INTERVAL = 1.0, 2.0

    def __init__(self, speak: Callable[[str, bool], None], log: Callable[[str], None],
                 settings: Callable[[], Any], foreground_app: Callable[[], str],
                 composer_focused: Callable[[], bool], show_lines: Callable[[str, List[str]], None]) -> None:
        self.speak, self.log, self.settings = speak, log, settings
        self.foreground_app, self.composer_focused, self.show_lines = foreground_app, composer_focused, show_lines
        self.tracker = Tracker()
        self.inbox: deque = deque(maxlen=50)      # (chat title, key, text, "HH:MM")
        self.history: deque = deque(maxlen=50)
        self.requests: "queue.Queue[str]" = queue.Queue()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.pane = None
        self.hint = None  # the element Kasa last announced in WhatsApp (message box or a message)
        self.pane_key = ""
        self.title = ""
        self.rows: List[Tuple[Message, Any]] = []
        self._last_find = 0.0
        self._errors = 0
        self.thread = threading.Thread(target=self._run, name="kasa-whatsapp", daemon=True)

    # ------------------------------------------------------------------ public
    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def wake(self) -> None:
        self._wake.set()

    def request(self, cmd: str) -> None:
        self.requests.put(cmd)
        self._wake.set()

    # ------------------------------------------------------------------ thread
    def _run(self) -> None:
        try:
            import comtypes  # type: ignore
            import comtypes.client  # type: ignore
            try:
                comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            except OSError:
                pass
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as UIA  # type: ignore
            try:
                self.uia = comtypes.client.CreateObject(UIA.CUIAutomation8, interface=UIA.IUIAutomation)
                uia2 = self.uia.QueryInterface(UIA.IUIAutomation2)
                uia2.ConnectionTimeout, uia2.TransactionTimeout = 1500, 2000
            except Exception:
                self.uia = comtypes.client.CreateObject(UIA.CUIAutomation, interface=UIA.IUIAutomation)
            cr = self.uia.CreateCacheRequest()
            for pid in (P_NAME, P_TYPE, P_CLASS, P_AID):
                cr.AddProperty(pid)
            cr.TreeScope = 7  # element, children and all descendants: the whole chat in ONE call
            self.cr = cr
        except Exception:
            self.log("WhatsApp support could not start:\n" + traceback.format_exc())
            return
        while not self._stop.is_set():
            try:
                self._handle_requests()
                self._tick()
            except Exception:
                err = traceback.format_exc()
                if err != getattr(self, "_last_err", ""):  # each different problem once, not every second
                    self._last_err = err
                    self.log("WhatsApp check failed:\n" + err)
                self.pane = None
            in_front = is_whatsapp(self.foreground_app())
            wait = self.INTERVAL if in_front else self.BACKGROUND_INTERVAL
            self._wake.wait(wait)
            self._wake.clear()

    def _tick(self) -> None:
        st = self.settings()
        if not getattr(st, "chat_announcements", True):
            return
        in_front = is_whatsapp(self.foreground_app())
        background = not in_front
        if background and not (getattr(st, "chat_background", False) and self.pane is not None):
            return
        since = time.monotonic() - self._last_find
        if in_front and ((self.pane is None and since > 2.5) or (since > 10 and not self.rows)):
            self._find_pane()  # rationed: searching the whole window is the slow part
        if self.pane is None:
            return
        t0 = time.monotonic()
        snap = self._snapshot(self.pane)
        if snap is None:
            self.pane = None
            return
        title, activity, rows, composer = parse_pane(snap)
        state = (self.pane_key, bool(rows), bool(title), composer)
        if state != getattr(self, "_logged_state", None):  # diagnostics only when something changes; no content
            self._logged_state = state
            self.log(f"whatsapp: chat pane read, rows={len(rows)} title={'yes' if title else 'no'} "
                     f"composer={'yes' if composer else 'no'} in {int((time.monotonic() - t0) * 1000)} ms")
        self.title, self.rows = title or self.title, rows
        self._process(title, activity, [m for m, _ in rows], st, background)

    # ------------------------------------------------------------------ UIA
    def _find_pane(self) -> None:
        import ctypes
        from ctypes import wintypes
        self._last_find = time.monotonic()
        u32 = ctypes.WinDLL("user32")
        u32.GetForegroundWindow.restype = wintypes.HWND
        top = self.uia.ElementFromHandle(u32.GetForegroundWindow())
        cond = self.uia.CreateOrCondition(self.uia.CreatePropertyCondition(P_AID, "main"),
                                          self.uia.CreatePropertyCondition(P_LANDMARK, MAIN_LANDMARK))
        pane = top.FindFirst(4, cond)
        how = "main"
        if not pane:
            pane, how = self._pane_from_ancestors(top), "composer"
        found = bool(pane)  # comtypes returns a NULL pointer, not None, when nothing matches
        if found != bool(getattr(self, "_logged_find", False)):
            self._logged_find = found
            self.log(f"whatsapp: open chat {'found via ' + how if found else 'not found'}")
        if found:
            key = ".".join(str(x) for x in (pane.GetRuntimeId() or []))
            if key != self.pane_key:
                self.pane_key = key
            self.pane = pane
        else:
            self.pane = None

    def _pane_from_ancestors(self, top):
        """The new WhatsApp has no id="main": start from the message box (or the message Kasa last read) and go
        up until the container also holds message rows. That container is the open chat."""
        starts = []
        hint = self.hint
        if hint:
            starts.append(hint)
        try:
            edits = top.FindAll(4, self.uia.CreatePropertyCondition(P_TYPE, T_EDIT))
            for i in range(min(edits.Length if edits else 0, 4)):
                starts.append(edits.GetElement(i))
        except Exception:
            pass
        walker = self.uia.ControlViewWalker
        for start in starts:
            cur = start
            for _level in range(9):
                try:
                    cur = walker.GetParentElement(cur)
                except Exception:
                    break
                if not cur:
                    break
                try:
                    snap = self._snapshot(cur)
                except Exception:
                    continue  # one container refusing to answer must not stop the search
                if snap is None:
                    continue
                _t, _a, rows, _c = parse_pane(snap)
                if any(is_marked_row(n.cls) for n in _walk(snap)) and rows:
                    return cur
                if len(list(_walk(snap))) > 6000:
                    break  # this is the whole window: the start was not inside a chat
        return None

    def _snapshot(self, pane) -> Optional[CachedNode]:
        el = pane.BuildUpdatedCache(self.cr)

        def build(e, depth: int) -> CachedNode:
            def get(pid, default=""):
                try:
                    v = e.GetCachedPropertyValue(pid)
                    return v if isinstance(v, type(default)) else default
                except Exception:
                    return default
            kids = []
            if depth < 30:
                try:
                    arr = e.GetCachedChildren()
                    for i in range(arr.Length if arr else 0):
                        kids.append(build(arr.GetElement(i), depth + 1))
                except Exception:
                    pass
            return CachedNode(e, (get(P_NAME) or "").strip(), get(P_TYPE, 0), get(P_CLASS), get(P_AID), kids)

        node = build(el, 0)
        return node if node.children else None

    # ------------------------------------------------------------------ speech
    def _process(self, title: str, activity, messages: List[Message], st, background: bool) -> None:
        now = time.monotonic()
        tracker = self.tracker
        tracker.update(
            ("whatsapp", self.pane_key), messages, now,
            media_announcement=fmt.media_announcement, text_announcement=fmt.text_announcement,
            outgoing_announcement=fmt.outgoing_announcement if getattr(st, "chat_announce_outgoing", True) else None,
            continuity=(title or "").casefold(), recent_incoming=recent_message_time,
            recent_outgoing=recent_outgoing_text if (not background and self.composer_focused()) else None,
        )
        stamp = datetime.now().strftime("%H:%M")
        seen = {(c, k) for c, k, _t, _s in self.inbox}
        for key, text in tracker.take_received():
            if (title, key) not in seen:
                self.inbox.append((title, key, text, stamp))
        for text in tracker.take_recorded():
            self.history.append(fmt.history_entry(title, text))
        parts, urgent = [], False
        if tracker.new_activity(activity, now):
            option = "chat_announce_typing" if activity[0] == "typing" else "chat_announce_recording"
            if getattr(st, option, True):
                parts.append(fmt.activity_announcement(activity))
                urgent = True
        if tracker.pending:
            parts.append(tracker.speech(summarize=False, summary=fmt.new_messages))
        if parts:
            text = ("WhatsApp. " if background else "") + " ".join(p for p in parts if p)
            self.speak(text, urgent)

    # ------------------------------------------------------------------ commands
    def _handle_requests(self) -> None:
        while True:
            try:
                cmd = self.requests.get_nowait()
            except queue.Empty:
                return
            getattr(self, "_cmd_" + cmd, lambda: None)()

    def _ensure_rows(self) -> bool:
        if self.pane is None:
            self._find_pane()
        if self.pane is None:
            return False
        snap = self._snapshot(self.pane)
        if snap is None:
            return False
        title, _a, rows, _c = parse_pane(snap)
        self.title, self.rows = title or self.title, rows
        return True

    def _cmd_focus_messages(self) -> None:
        """Escape in the message box: go to the newest message; arrows then read the conversation."""
        if not self._ensure_rows() or not self.rows:
            self.speak("No messages to read in this chat.", True)
            return
        message, el = self.rows[-1]
        try:
            el.SetFocus()
        except Exception:
            self.speak(self._row_text(message), True)

    def _cmd_close_chat(self) -> None:
        """Ctrl+W. WhatsApp closes a chat with Escape, but from a message the first Escape only leaves the
        message, so two are sent. No searching afterwards: that is what made closing slow."""
        import ctypes
        u32 = ctypes.WinDLL("user32")
        for _ in range(2):
            u32.keybd_event(0x1B, 0, 0, 0)
            u32.keybd_event(0x1B, 0, 2, 0)
            time.sleep(0.12)
        self.pane, self.rows, self.hint = None, [], None
        self.tracker.reset()
        self.speak("Chat closed.", True)

    def _cmd_latest(self) -> None:
        if not self._ensure_rows():
            self.speak("No open WhatsApp chat.", True)
            return
        incoming = [m for m, _ in self.rows if m.incoming]
        if not incoming:
            self.speak("No received message in this chat yet.", True)
            return
        self.speak(self._row_text(incoming[-1]), True)

    def _cmd_inbox(self) -> None:
        self._ensure_rows()
        items = [f"{s}. {t}" for c, _k, t, s in reversed(self.inbox) if c == self.title]
        if not items:
            self.speak("No incoming messages captured for this chat yet.", True)
            return
        self.show_lines(f"Inbox for {self.title}", items)

    def _cmd_history(self) -> None:
        if not self.history:
            self.speak("No chat announcements yet.", True)
            return
        self.show_lines("Recent chat announcements", list(reversed(self.history)))

    @staticmethod
    def _row_text(message: Message) -> str:
        if message.voice_note or message.media_kind:
            return fmt.media_announcement(message)
        text = fmt.text_announcement(message.text)
        return text if message.incoming else f"You: {text}"


__all__ = ["WhatsAppMonitor", "parse_pane", "CachedNode", "is_whatsapp", "activity_from_text"]
