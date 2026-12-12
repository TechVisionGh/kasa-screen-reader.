import unittest

from kasa_sr.core.input_manager import InputManager
from kasa_sr.platform_win.keyboard_hook import VK_CAPITAL, ChordTracker
from kasa_sr.reading.browse_buffer import (BUTTON, CHECKBOX, COMBO, EDIT, HEADING, LINK, TEXT, BrowseBuffer,
                                           BrowseItem, hint_for)


def page():
    return BrowseBuffer([
        BrowseItem(HEADING, "Welcome", level=1, key="h1"),
        BrowseItem(TEXT, "Sign in to continue", key="t1"),
        BrowseItem(EDIT, "Email", key="e1", states=["required"]),
        BrowseItem(EDIT, "Password", key="e2", protected=True, value="secret"),
        BrowseItem(COMBO, "Country", value="Ghana", key="c1"),
        BrowseItem(CHECKBOX, "Remember me", key="x1", states=["not checked"]),
        BrowseItem(BUTTON, "Sign in", key="b1"),
        BrowseItem(HEADING, "Help", level=2, key="h2"),
        BrowseItem(LINK, "Forgot password", key="k1"),
    ], title="Login")


class TestBrowseBuffer(unittest.TestCase):
    def test_arrows_move_without_entering_fields(self):
        b = page()
        _, text = b.move(1)
        self.assertEqual(text, "Sign in to continue")
        item, text = b.move(1)
        self.assertEqual(text, "Email edit required")
        self.assertEqual(hint_for(item), "Press Enter to type.")
        _, text = b.move(1)
        self.assertEqual(text, "Protected edit")          # password value never spoken
        item, text = b.move(1)
        self.assertEqual(text, "Country combo box Ghana")
        self.assertEqual(b.activation_kind(), "focus")     # only Enter opens/enters it

    def test_quick_navigation(self):
        b = page()
        self.assertEqual(b.quick_nav("h")[1], "Help heading level 2")
        self.assertEqual(b.quick_nav("h", backwards=True)[1], "Welcome heading level 1")
        self.assertEqual(b.quick_nav("2")[1], "Help heading level 2")
        b.top()
        self.assertEqual(b.quick_nav("e")[1], "Email edit required")
        self.assertEqual(b.quick_nav("f")[1], "Protected edit")
        self.assertEqual(b.quick_nav("b")[1], "Sign in button")
        self.assertEqual(b.quick_nav("x")[1], "No next checkbox.")
        self.assertEqual(b.quick_nav("k")[1], "Forgot password link")
        self.assertEqual(b.activation_kind(), "invoke")

    def test_top_bottom_and_sync(self):
        b = page()
        self.assertEqual(b.bottom()[1], "Forgot password link")
        self.assertEqual(b.move(1)[1], "Bottom.")
        self.assertTrue(b.sync_to_key("c1"))
        self.assertEqual(b.current.name, "Country")
        self.assertFalse(b.sync_to_key("missing"))


class TestBrowseKeys(unittest.TestCase):
    def setUp(self):
        self.mode = "browse"
        self.t = ChordTracker(InputManager().is_bound, mode=lambda: self.mode)

    def test_browse_keys_swallowed_and_tab_passes(self):
        self.assertEqual(self.t.on_key(0x28, True, now=0), (True, "browse:down", None))
        self.assertEqual(self.t.on_key(0x28, False, now=0), (True, None, None))
        self.assertEqual(self.t.on_key(0x45, True, now=0)[1], "browse:e")
        self.assertEqual(self.t.on_key(0x0D, True, now=0)[1], "browse:enter")
        self.assertFalse(self.t.on_key(0x09, True, now=0)[0])  # Tab reaches the page

    def test_focus_mode_passes_keys_and_escape_returns(self):
        self.mode = "focus"
        self.assertEqual(self.t.on_key(0x28, True, now=0), (False, None, "key:40"))
        self.assertEqual(self.t.on_key(0x1B, True, now=0), (True, "browse:escape", None))

    def test_kasa_chords_still_work_in_browse_mode(self):
        self.t.on_key(VK_CAPITAL, True, now=0)
        self.assertEqual(self.t.on_key(0x20, True, now=0)[1], "kasa+space")
        self.t.on_key(0x20, False, now=0)
        self.t.on_key(VK_CAPITAL, False, now=0)

    def test_app_mode_leaves_arrows_alone(self):
        self.mode = "app"
        self.assertFalse(self.t.on_key(0x28, True, now=0)[0])


if __name__ == "__main__":
    unittest.main()
