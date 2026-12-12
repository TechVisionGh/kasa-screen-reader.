"""Focus hidden inside host windows (WhatsApp Desktop: WinUI 3 + WebView2)."""
from kasa_sr.platform_win.uia_adapter import UIAReader
from kasa_sr.platform_win.winevents import FocusEventStore, OBJID_CARET


def test_whatsapp_bridge_is_host():
    assert UIAReader.is_host_like("Microsoft.UI.Content.DesktopChildSiteBridge", 50033, "")


def test_named_or_real_controls_are_not_hosts():
    assert not UIAReader.is_host_like("Chrome_WidgetWin_1", 50032, "Google Chrome")
    assert not UIAReader.is_host_like("Microsoft.UI.Content.DesktopChildSiteBridge", 50000, "")  # a button
    assert not UIAReader.is_host_like("Button", 50033, "")


def test_store_keeps_newest_and_consumes():
    t = [100.0]
    store = FocusEventStore(clock=lambda: t[0])
    store.record(1, -4, 5)
    store.record(2, -4, 6)
    assert store.take()[:3] == (2, -4, 6)
    assert store.take() is None


def test_store_ignores_caret_and_stale_events():
    t = [100.0]
    store = FocusEventStore(max_age=3.0, clock=lambda: t[0])
    assert not store.record(1, OBJID_CARET, 0)
    store.record(1, -4, 0)
    t[0] = 104.0
    assert store.take() is None


def test_webview2_control_and_desktop_root_are_hosts():
    assert UIAReader.is_host_like("Microsoft.UI.Xaml.Controls.WebView2", 50033, "")
    assert UIAReader.is_host_like("#32769", 50033, "Desktop 1")


def test_transient_containers_are_not_announced():
    assert UIAReader.is_silent_container("Windows.UI.Input.InputSite.WindowClass", "region", "")
    assert UIAReader.is_silent_container("#32769", "region", "Desktop 1")
    assert not UIAReader.is_silent_container("Microsoft.UI.Content.DesktopChildSiteBridge", "region", "Chats")
    assert not UIAReader.is_silent_container("", "list item", "")


def test_windows_key_combos_pass_through_untouched():
    from kasa_sr.platform_win.keyboard_hook import ChordTracker, VK_LWIN
    t = ChordTracker(lambda g: False)
    assert t.on_key(VK_LWIN, True) == (False, None, None)
    assert t.on_key(0x44, True) == (False, None, None)   # D while Windows key held: no echo, no work
    assert t.on_key(VK_LWIN, False) == (False, None, None)
    assert t.on_key(0x44, True)[2] == "key:68"           # plain D afterwards is normal typing again
