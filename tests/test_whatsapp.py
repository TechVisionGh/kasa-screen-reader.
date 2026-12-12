"""WhatsApp reading (logic ported from the Chat Media Access NVDA add-on by Tech Vision GH)."""
from kasa_sr.apps import chat_format as fmt
from kasa_sr.apps.chat_rows import activity_from_text, chat_list_activity, row_message, tidy_row_for_speech
from kasa_sr.apps.chat_tracker import Message, Tracker
from kasa_sr.apps.whatsapp import CachedNode, is_whatsapp, parse_pane

T_TEXT, T_BUTTON, T_GROUP, T_EDIT, T_LIST = 50020, 50000, 50026, 50004, 50007


def n(name="", ctype=T_GROUP, cls="", children=()):
    return CachedNode(None, name, ctype, cls, "", list(children))


def test_typing_and_recording_status():
    assert activity_from_text("Ama is typing…") == ("typing", "Ama")
    assert activity_from_text("typing...") == ("typing", "")
    assert activity_from_text("~ Kofi is recording audio") == ("recording", "Kofi")
    assert fmt.activity_announcement(("typing", "Ama and Kofi")) == "Ama and Kofi are typing."
    assert fmt.activity_announcement(("recording", "")) == "Someone is recording audio."
    assert chat_list_activity("Ama, typing…", "Ama") == ("typing", "")


def test_rows_incoming_outgoing_voice_media():
    inc = row_message("1", "Kofi: See you at 5 10:15 AM", "focusable-list-item")
    assert inc.incoming and fmt.text_announcement(inc.text) == "Kofi: See you at 5"
    out = row_message("2", "You: on my way 10:16 AM", "focusable-list-item")
    assert not out.incoming and fmt.outgoing_announcement(out) == "You sent: on my way"
    out2 = row_message("3", "thanks 10:17", "", parent_classes=["message-out"])
    assert out2.incoming is False
    voice = row_message("4", "Ama voice message 0:42 10:20 AM", "focusable-list-item")
    assert voice.voice_note and fmt.media_announcement(voice) == "Incoming voice message from Ama. 42 seconds."
    photo = row_message("5", "Ama photo 10:21 AM", "focusable-list-item")
    assert photo.media_kind == "image" and fmt.media_announcement(photo) == "Image from Ama."
    assert row_message("6", "TODAY", "focusable-list-item") is None  # date divider


def test_tidy_focus_speech():
    assert tidy_row_for_speech("Kofi: hi 10:15 AM, for more options press Enter") == "Kofi: hi 10:15 AM"


def test_parse_pane_reads_header_rows_and_composer():
    pane = n(children=[
        n(children=[n("Accra Team", T_TEXT), n("Ama is typing…", T_TEXT)]),
        n(children=[
            n("Kofi: hello 10:15 AM", T_LIST, "focusable-list-item"),
            n("You: hi 10:16 AM", T_LIST, "focusable-list-item"),
        ]),
        n(children=[n("Type a message", T_EDIT)]),
    ])
    title, activity, rows, composer = parse_pane(pane)
    assert title == "Accra Team" and activity == ("typing", "Ama") and composer
    assert [m.incoming for m, _ in rows] == [True, False]


def test_tracker_speaks_only_new_messages_once():
    t, ctx = Tracker(), ("whatsapp", "pane")
    first = [Message("a", "Kofi: hello 10:15", True)]
    t.update(ctx, first, 0.0, text_announcement=fmt.text_announcement, continuity="team")
    assert not t.pending                      # what was on screen when you opened the chat is not re-read
    second = first + [Message("b", "Ama: lunch? 10:16", True)]
    t.update(ctx, second, 1.0, text_announcement=fmt.text_announcement, continuity="team")
    assert t.speech(summarize=False, summary=fmt.new_messages) == "Ama: lunch?"
    t.update(ctx, second, 2.0, text_announcement=fmt.text_announcement, continuity="team")
    assert not t.pending


def test_whatsapp_process_names():
    assert is_whatsapp("WhatsApp.Root") and not is_whatsapp("chrome")


def test_intercept_keys_in_chord_tracker():
    from kasa_sr.platform_win.keyboard_hook import ChordTracker
    seen = {}
    t = ChordTracker(lambda g: False, intercept=lambda vk, mods: "chat:close_chat" if (vk, mods) == (0x57, {"Ctrl"}) else None)
    t.on_key(0xA2, True)  # left Ctrl
    assert t.on_key(0x57, True) == (True, "chat:close_chat", None)
    assert t.on_key(0x57, False)[0] is True   # its key-up is swallowed too


def test_tidy_keeps_rows_that_are_only_the_hint():
    assert tidy_row_for_speech("Photo, for more options press Enter") == "Photo"
    assert tidy_row_for_speech("For more options, press Enter. Sticker 10:20") != ""
