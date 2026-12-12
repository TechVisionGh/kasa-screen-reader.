"""Turn WhatsApp's accessible labels into messages, senders and live status (pure logic, unit tested).

Ported from Chat Media Access 1.0.9 (browser.py) by Tech Vision GH, the author of Kasa. The NVDA version reads
IAccessible2 objects; Kasa reads the same Chromium page through UI Automation, where the HTML class attribute is
the element's ClassName and the HTML id is its AutomationId. Only the parsing lives here.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Iterable, List, Optional, Tuple

from .chat_format import clean_sender
from .chat_tracker import Message
from . import chat_voice as voice

USAGE_HINT = re.compile(r"\bfor more options\b.*$", re.IGNORECASE)
OUTGOING_LABEL = re.compile(r"^(?:you\s*[:,]|(?:message )?sent by you\b)", re.IGNORECASE)
SENT_ROW_LABEL = re.compile(
    r"^you\s+(?P<body>.+\s+\d{1,2}:[0-5]\d(?:\s*[AP]M)?)\s+(?:sent|delivered|read|pending)$",
    re.IGNORECASE | re.DOTALL,
)
MESSAGE_TIME = re.compile(r"\b[0-2]?\d:[0-5]\d\b")
STATUS_WORDS = {"read", "delivered", "sent", "pending", "msg-dblcheck", "msg-check", "msg-time"}

ACTIVITY_STATUS = re.compile(
    r"^(?:(?P<sender>[^\r\n]+?)\s+(?:(?:is|are)\s+)?)?"
    r"(?P<activity>typing(?: a message)?|recording(?: (?:audio|(?:a )?voice (?:message|note)))?)[ .…]*$",
    re.IGNORECASE,
)
MEDIA_KIND = {"sticker": "sticker", "photo": "image", "image": "image",
              "picture": "image", "video": "video", "gif": "gif"}
MEDIA_LABEL = re.compile(r"^(?:(?P<sender>.+?)\s+)?(?P<kind>sticker|photo|image|picture|video|gif)"
                         r"[ ,.:]+[0-2]?\d:[0-5]\d(?:\s*[AP]M)?$", re.IGNORECASE)
MEDIA_CONTROL = re.compile(
    r"^(?:(?:open|view|show|play)\s+(?:(?:the|a|an)\s+)?)?(?:animated\s+)?(photo|image|picture|sticker|video|gif)"
    r"(?:\s+message)?(?:\s*(?:[,.:]\s*)?[0-2]?\d:[0-5]\d(?:\s*[AP]M)?)?$",
    re.IGNORECASE,
)
PICTURE_IN_PICTURE = re.compile(r"^picture[- ]in[- ]picture(?:\b|$)", re.IGNORECASE)
NAMED_MEDIA = re.compile(
    r"^(?:animated\s+)?(?P<kind>sticker|gif)\s+(?:from|by)\s+(?P<sender>.+?)(?:\s+[0-2]?\d:[0-5]\d)?$",
    re.IGNORECASE,
)
EMOJI_SYMBOL = re.compile(r"[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF☀-➿⃣]")
EMOJI_ONLY = re.compile(r"^[\s#*0-9‍️⃣\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF☀-➿]+$")
DIRECTION_MARKS = dict.fromkeys(map(ord, "‎‏‪‫‬‭‮⁦⁧⁨⁩"))
INFO_BUTTON = re.compile(r"^(?:group info|contact info|profile details|community info)[\s:,]+(?P<name>.+)$",
                         re.IGNORECASE)
UNREAD_PREFIX = re.compile(r"^(?:view status\s+)?(\d+) unread messages?\s+(.+)$", re.IGNORECASE)


def direction_from_classes(classes: str) -> Optional[bool]:
    """True incoming, False outgoing, None unknown (WhatsApp marks rows message-in / message-out)."""
    parts = (classes or "").split()
    if "message-out" in parts:
        return False
    if "message-in" in parts:
        return True
    return None


def is_marked_row(classes: str) -> bool:
    return "focusable-list-item" in (classes or "").split()


def exposed_media(value: str, controls: Iterable[str], text: Iterable[str]) -> Tuple[str, str]:
    match = MEDIA_LABEL.fullmatch(value) or NAMED_MEDIA.fullmatch(value)
    if match:
        kind = match["kind"].lower()
        sender = clean_sender(match["sender"] or "")
        sender = re.sub(rf"\s+{re.escape(kind)}$", "", sender, flags=re.IGNORECASE)
        return MEDIA_KIND[kind], sender
    for item in (*controls, *text):
        name = " ".join(item.split()).strip(" .")
        named = NAMED_MEDIA.fullmatch(name)
        if named:
            return MEDIA_KIND[named["kind"].lower()], clean_sender(named["sender"])
        control = MEDIA_CONTROL.fullmatch(name)
        kind = MEDIA_KIND[control[1].lower()] if control else ""
        if not kind and PICTURE_IN_PICTURE.match(name):
            kind = "image"
        if kind:
            timestamp = MESSAGE_TIME.search(value)
            sender = value[:timestamp.start()] if timestamp else ""
            return kind, clean_sender(sender)
    return "", ""


def activity_from_text(value: str) -> Optional[Tuple[str, str]]:
    """('typing'|'recording', sender) from a status such as 'Ama is typing…' or 'recording audio'."""
    candidate = " ".join((value or "").translate(DIRECTION_MARKS).split())
    match = ACTIVITY_STATUS.fullmatch(candidate)
    if not match:
        return None
    sender = clean_sender(match["sender"] or "")
    kind = "typing" if match["activity"].lower().startswith("typing") else "recording"
    return kind, sender


def title_candidate(name: str) -> bool:
    folded = (name or "").casefold()
    return bool(name) and not activity_from_text(name) and folded != "online" \
        and not folded.startswith("last seen") and folded != "click here for group info"


def header_title_and_activity(items: List[Tuple[str, str]]) -> Tuple[str, Optional[Tuple[str, str]]]:
    """items: (kind, name) for each element in the chat header; kind is 'text', 'button' or 'group'."""
    title, named, info_name = "", "", ""
    activity = None
    for kind, name in items:
        name = (name or "").strip()
        status = activity_from_text(name)
        if status and (activity is None or status[1]):
            activity = status
        if not title_candidate(name):
            continue
        if not title and kind == "text":
            title = name
        elif not info_name and kind == "button":
            m = INFO_BUTTON.match(name)
            if m and m["name"].strip():
                info_name = " ".join(m["name"].split())
        elif not named and kind == "group":
            named = name
    if info_name:
        title = info_name
    elif named and (not title or title.count(",") >= 1):
        title = named  # a comma list of participants is a group subtitle, not its name
    return title, activity


def chat_list_activity(preview: str, title: str) -> Optional[Tuple[str, str]]:
    """Typing / recording shown in the open chat's chat-list row ('Ama, typing…')."""
    preview = " ".join((preview or "").translate(DIRECTION_MARKS).split())
    title = " ".join((title or "").translate(DIRECTION_MARKS).split())
    if not title:
        return None
    preview = re.sub(r"^view status\s+", "", preview, flags=re.IGNORECASE)
    unread = UNREAD_PREFIX.fullmatch(preview)
    if unread:
        preview = unread[2]
    match = re.fullmatch(
        rf"{re.escape(title)}(?:\s*[,–-]\s*|\s+)(?:(\d{{1,2}}:[0-5]\d(?:\s*[AP]M)?|yesterday)\s+)?(.+)",
        preview, re.IGNORECASE,
    )
    if not match:
        return None
    status = match[2].strip()
    explicit = re.fullmatch(
        r".+?\s+(?:is|are)\s+(?:typing(?: a message)?|recording(?: audio| a voice message| a voice note)?)",
        status, re.IGNORECASE,
    )
    if not status.endswith(("…", "...")) and not explicit:
        return None
    return activity_from_text(status)


def recent_message_time(message: Message, now: Optional[datetime] = None) -> bool:
    stamp = re.search(r"\b(\d{1,2}:[0-5]\d)(?:\s*([AP]M))?\s*$", message.text, re.IGNORECASE)
    if stamp is None or not message.text[:stamp.start()].strip():
        return False
    now = now or datetime.now()
    fmt = "%I:%M%p" if stamp[2] else "%H:%M"
    value = stamp[1].zfill(5) + (stamp[2] or "").upper()
    return any(value == (now - timedelta(minutes=offset)).strftime(fmt) for offset in (0, 1))


def recent_outgoing_text(message: Message, now: Optional[datetime] = None) -> bool:
    if message.incoming or message.voice_note or message.media_kind:
        return False
    return recent_message_time(message, now)


def row_message(key: str, label: str, classes: str = "", parent_classes: Iterable[str] = (),
                controls: Iterable[str] = (), texts: Iterable[str] = (), *, grid: bool = False) -> Optional[Message]:
    """One chat row -> Message, or None when the row is a date divider or notice.

    label: the row's accessible name; classes / parent_classes: HTML classes of the row and up to 3 wrappers;
    controls: names of buttons inside; texts: names of text/graphic leaves inside (oldest first).
    """
    controls, texts = list(controls), list(texts)
    direction = direction_from_classes(classes)
    for pc in parent_classes:
        if direction is not None:
            break
        direction = direction_from_classes(pc)
    if direction is None and any((t or "").casefold() in STATUS_WORDS for t in texts + controls):
        direction = False  # only messages you sent show a delivery tick
    value = USAGE_HINT.sub("", label or (" ".join(texts) if grid else "")).strip(" ,.;")
    if not value and not texts:
        return None
    sent_label = SENT_ROW_LABEL.fullmatch(value)
    if sent_label and direction is not True:
        direction = False
        value = "You: " + sent_label["body"]
    note = voice.details(value, controls, texts)
    media_kind, sender = exposed_media(value, controls, texts)
    emoji_only = bool(EMOJI_SYMBOL.search(value) and EMOJI_ONLY.fullmatch(value))
    if not (note or media_kind or MESSAGE_TIME.search(value) or emoji_only or (grid and value)):
        return None
    incoming = direction if direction is not None else not OUTGOING_LABEL.match(value)
    if note is not None:
        n_sender, seconds = note
        return Message(str(key), incoming=bool(incoming), voice_note=True, sender=n_sender,
                       duration_seconds=seconds)
    if media_kind:
        return Message(str(key), value[:6000], bool(incoming), sender=sender, media_kind=media_kind)
    return Message(str(key), value[:6000], bool(incoming))


def tidy_row_for_speech(label: str) -> str:
    """What Kasa says when focus lands on a message row: no 'for more options press Enter' hint."""
    text = " ".join(USAGE_HINT.sub("", label or "").split()).strip(" ,.;")
    if not text:  # the label was only the hint (rows with a photo or sticker): keep the rest of it
        text = " ".join(re.sub(r"(?i)\bfor more options[^.,]*[.,]?", "", label or "").split()).strip(" ,.;")
    return text
