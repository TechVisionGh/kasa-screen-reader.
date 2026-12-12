import unittest

from kasa_sr.core.input_manager import InputManager
from kasa_sr.core.models import AccessibleNode, Role, State
from kasa_sr.core.screen_diff import new_lines, split_lines
from kasa_sr.enterprise.office_com import AccessTracker, excel_formula, excel_info
from kasa_sr.platform_win.java_bridge import raw_from_info
from kasa_sr.platform_win.keyboard_hook import ChordTracker
from kasa_sr.platform_win.uia_adapter import WindowsAccessibilityAdapter, _format_shortcut
from kasa_sr.vision_comm.windows_ocr import choose_scale, parse_ocr_lines


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class TestArrowAndShortcutSpeech(unittest.TestCase):
    def test_menu_item_says_shortcut(self):
        self.assertEqual(_format_shortcut("Ctrl+S", "S"), "S Control S")
        self.assertEqual(_format_shortcut(None, "Alt+F"), "Alt F")
        self.assertIsNone(_format_shortcut("", ""))
        node = WindowsAccessibilityAdapter().normalize_from_raw(
            {"control_type_id": 50011, "name": "Save", "accelerator_key": "Ctrl+S"})
        self.assertEqual(node.to_summary(), "Save, menu item, Control S")

    def test_tree_level_position_and_unchecked(self):
        tree = AccessibleNode("t", "Documents", Role.TREE_ITEM, states=State.COLLAPSED, position_in_set=2,
                              set_size=5, tree_level=3)
        self.assertEqual(tree.to_summary(), "Documents, tree item, collapsed, 2 of 5, level 3")
        box = AccessibleNode("c", "Remember me", Role.CHECKBOX)
        self.assertIn("not checked", box.to_summary())

    def test_unknown_role_uses_apps_own_word_and_status(self):
        n = AccessibleNode("x", "Inbox", Role.UNKNOWN, localized_role="folder", item_status="3 unread")
        self.assertEqual(n.to_summary(), "Inbox, folder, 3 unread")

    def test_password_shortcut_hidden(self):
        n = AccessibleNode("p", "PIN", Role.PASSWORD_EDIT, is_protected=True, shortcut="Alt P")
        self.assertNotIn("Alt P", n.to_summary())

    def test_new_keys_have_no_conflicts(self):
        self.assertEqual(InputManager().detect_conflicts(), [])


class TestScreenDiff(unittest.TestCase):
    def test_new_output_after_scroll(self):
        old = ["C:\\> dir", "a.txt", "b.txt", "C:\\> "]
        new = ["b.txt", "C:\\> ping x", "Reply from x", "C:\\> "]
        self.assertEqual(new_lines(old, new, typed_line="C:\\> ping x"), ["Reply from x"])

    def test_flood_is_summarised(self):
        out = new_lines([], [f"line {i}" for i in range(40)], limit=5)
        self.assertEqual(out[0], "40 new lines. Last lines:")
        self.assertEqual(len(out), 6)

    def test_unchanged_screen_is_silent(self):
        self.assertEqual(new_lines(["a", "b"], ["a", "b  "]), [])
        self.assertEqual(split_lines("a\r\nb\rc"), ["a", "b", "c"])


class TestOfficeHelpers(unittest.TestCase):
    def fake_excel(self, formula=True):
        cell = Obj(Address=lambda a, b: "B3", Text="1,250.50", Row=3, Column=2, HasFormula=formula,
                   Formula="=SUM(B1:B2)", Comment=None)
        sheet = Obj(Cells=lambda r, c: Obj(Text="Amount"))
        return Obj(ActiveCell=cell, ActiveSheet=sheet)

    def test_excel_cell_header_address_formula(self):
        info = excel_info(lambda: self.fake_excel())
        self.assertEqual(info.replace_name, "Amount 1,250.50 B3 has formula")
        self.assertEqual(excel_formula(lambda: self.fake_excel()), "B3 formula =SUM(B1:B2)")
        self.assertIsNone(excel_info(lambda: (_ for _ in ()).throw(OSError("no excel"))))

    def test_access_unlabelled_control_and_record_changes(self):
        ctl = Obj(Controls=lambda i: (_ for _ in ()).throw(IndexError()), ControlSource="CustPhone", Name="Text12")
        form = Obj(Name="Customers", CurrentRecord=4, RecordsetClone=Obj(RecordCount=120))
        app = Obj(Screen=Obj(ActiveControl=ctl, ActiveForm=form))
        tracker = AccessTracker(lambda: app)
        info = tracker.info("")
        self.assertEqual(info.replace_name, "CustPhone")
        self.assertEqual(info.suffix, "record 4 of 120")
        self.assertIsNone(tracker.info("Phone"))  # labelled control, same record: nothing to add


class TestJavaAndOcr(unittest.TestCase):
    def test_java_info_normalised(self):
        raw = raw_from_info("Account number", "", "text", "enabled,focusable,editable,focused", 0, 0, 10, 20, 200, 24,
                            value="0012345")
        node = WindowsAccessibilityAdapter().normalize_from_raw(raw)
        self.assertEqual(node.role, Role.EDIT)
        self.assertEqual(node.value, "0012345")
        pw = WindowsAccessibilityAdapter().normalize_from_raw(
            raw_from_info("PIN", "", "password text", "enabled,editable", 0, 0, 0, 0, 1, 1, value="1234"))
        self.assertTrue(pw.is_protected)
        self.assertIsNone(pw.value)

    def test_ocr_parsing_and_scale(self):
        lines = parse_ocr_lines(["L\t10\t20\t100\t12\tlogin as:", "garbage", "L\t10\t40\t80\t12\tPassword:"])
        self.assertEqual([l.text for l in lines], ["login as:", "Password:"])
        self.assertEqual(lines[0].center, (60, 26))
        self.assertEqual(choose_scale(800, 600, 10000), 2.0)
        self.assertLess(choose_scale(4000, 2000, 2600), 1.0)

    def test_ocr_mode_keys(self):
        mode = {"m": "ocr"}
        t = ChordTracker(InputManager().is_bound, mode=lambda: mode["m"])
        self.assertEqual(t.on_key(0x28, True, now=0)[1], "browse:down")
        self.assertEqual(t.on_key(0x1B, True, now=0)[1], "browse:escape")


if __name__ == "__main__":
    unittest.main()
