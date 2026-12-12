import unittest

from kasa_sr.braille_mag.braille import BrailleManager
from kasa_sr.braille_mag.magnifier import MagnifierManager
from kasa_sr.core.models import AccessibleNode, Bounds, CursorKind, Role, State, TableCellInfo, TextRange
from kasa_sr.core.place_tracker import PlaceTracker
from kasa_sr.reading.navigator import DocumentNavigator, NavigationMode


class TestReadingBrailleMag(unittest.TestCase):
    def test_browse_focus_table_headers_and_deduplication(self) -> None:
        pt = PlaceTracker()
        nav = DocumentNavigator(pt)
        nodes = [
            AccessibleNode("h1", "Account Summary", Role.HEADING, heading_level=1),
            AccessibleNode(
                "c1", "GH₵ 500.00", Role.CELL, value="GH₵ 500.00",
                table_cell=TableCellInfo(row=2, column=3, column_header="Balance"),
            ),
            AccessibleNode("e1", "Memo", Role.EDIT, states=State.REQUIRED | State.INVALID, validation_message="Required"),
        ]
        nav.load_tree(nodes)
        self.assertEqual(nav.quick_nav(Role.EDIT).runtime_id, "e1")
        self.assertEqual(nav.auto_switch_for_node(nodes[2]), NavigationMode.FOCUS)

        cell_text = nav.navigate_table_cell(2, 3)
        self.assertIn("Balance", cell_text)
        self.assertIn("GH₵ 500.00", cell_text)
        # Value identical to name should not be spoken twice
        self.assertEqual(cell_text.count("GH₵ 500.00"), 1)

    def test_braille_independent_of_speech_and_cursor_routing(self) -> None:
        bm = BrailleManager(cell_width=40)
        spec = bm.discover_and_connect("Brailliant")
        self.assertIn("Brailliant", spec.model)
        node = AccessibleNode(
            "sql-1", "SQL", Role.EDIT,
            text_range=TextRange(text="SELECT * FROM users;", indent_spaces=4),
        )
        line = bm.render_node(node, caret_pos=6)
        self.assertTrue(line.startswith("    SELECT"))
        self.assertEqual(bm.route_cursor(11), 11)

    def test_magnifier_pin_sync_and_screen_curtain_restore(self) -> None:
        pt = PlaceTracker()
        mag = MagnifierManager(pt)
        n = AccessibleNode("cell-b4", "B4", Role.CELL, bounds=Bounds(100, 200, 80, 24))
        pt.set_cursor(CursorKind.FOCUS, n)

        pin_msg = mag.pin_region("Excel Formula Bar", Bounds(0, 80, 1200, 30))
        self.assertIn("Excel Formula Bar", pin_msg)

        sync_msg = mag.sync_view_braille_speech()
        self.assertIn("(140, 212)", sync_msg)
        self.assertEqual(pt.get_cursor(CursorKind.BRAILLE_REVIEW).runtime_id, "cell-b4")

        curtain_on = mag.toggle_screen_curtain()
        self.assertIn("Kasa+Alt+C", curtain_on)
        self.assertTrue(mag.screen_curtain_active)
        mag.restore_display()
        self.assertFalse(mag.screen_curtain_active)


if __name__ == "__main__":
    unittest.main()
