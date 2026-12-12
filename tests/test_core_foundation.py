import time
import unittest

from kasa_sr.core.event_pipeline import AccessibilityEvent, EventPipeline, EventType
from kasa_sr.core.input_manager import InputManager
from kasa_sr.core.models import AccessibleNode, Bounds, CursorKind, Role, State, TextRange
from kasa_sr.core.place_tracker import PlaceTracker


class TestCoreFoundation(unittest.TestCase):
    def test_event_pipeline_stale_focus_and_coalescing(self) -> None:
        pipe = EventPipeline(max_queue_size=10, coalesce_window_s=0.1, provider_timeout_s=0.05)
        try:
            n1 = AccessibleNode("id-1", "Button A", Role.BUTTON, "BankApp")
            n2 = AccessibleNode("id-2", "Button B", Role.BUTTON, "BankApp")
            # Duplicate n1 within coalesce window
            self.assertTrue(pipe.enqueue(AccessibilityEvent(EventType.FOCUS_CHANGED, n1, timestamp=1.0)))
            self.assertFalse(pipe.enqueue(AccessibilityEvent(EventType.FOCUS_CHANGED, n1, timestamp=1.01)))
            # Newer focus n2 makes n1 stale
            self.assertTrue(pipe.enqueue(AccessibilityEvent(EventType.FOCUS_CHANGED, n2, timestamp=1.02)))

            processed = []
            pipe.drain_ready(processed.append)
            self.assertEqual(len(processed), 1)
            self.assertEqual(processed[0].node.runtime_id, "id-2")
            self.assertEqual(pipe.coalesced_count, 1)
            self.assertEqual(pipe.stale_discarded_count, 1)
        finally:
            pipe.shutdown()

    def test_meaningful_repeated_alerts_and_identical_text_distinct_items(self) -> None:
        pipe = EventPipeline(coalesce_window_s=0.5)
        try:
            a1 = AccessibleNode("alert-1", "Payment failed", Role.ALERT, "BankApp")
            self.assertTrue(pipe.enqueue(AccessibilityEvent(EventType.ALERT, a1, timestamp=1.0, is_meaningful_repeat=True)))
            self.assertTrue(pipe.enqueue(AccessibilityEvent(EventType.ALERT, a1, timestamp=1.01, is_meaningful_repeat=True)))

            # Distinct items with identical text have distinct runtime_ids
            b1 = AccessibleNode("row-1-del", "Delete", Role.BUTTON, "CRM")
            b2 = AccessibleNode("row-2-del", "Delete", Role.BUTTON, "CRM")
            self.assertTrue(pipe.enqueue(AccessibilityEvent(EventType.FOCUS_CHANGED, b1, timestamp=2.0)))
            self.assertTrue(pipe.enqueue(AccessibilityEvent(EventType.FOCUS_CHANGED, b2, timestamp=2.01)))

            items = []
            pipe.drain_ready(items.append)
            # 2 alerts + latest focus b2
            self.assertEqual(len(items), 3)
        finally:
            pipe.shutdown()

    def test_slow_provider_isolation_timeout(self) -> None:
        pipe = EventPipeline(provider_timeout_s=0.03)
        try:
            def hang() -> AccessibleNode:
                time.sleep(0.2)
                return AccessibleNode("x", "Late", Role.TEXT)

            res = pipe.query_provider_isolated(hang)
            self.assertIsNone(res)
            self.assertEqual(pipe.provider_timeouts, 1)
        finally:
            pipe.shutdown()

    def test_distinct_cursors_and_return_to_last_place_fallback(self) -> None:
        pt = PlaceTracker()
        n1 = AccessibleNode("n1", "Account Number", Role.EDIT, "CoreBank", "Teller", text_range=TextRange("1234", line=2, column=5))
        n2 = AccessibleNode("n2", "Confirm Dialog", Role.BUTTON, "CoreBank", "Teller", dialog_title="Verify OTP")
        n_nearby = AccessibleNode("n1-nearby", "Customer Name", Role.EDIT, "CoreBank", "Teller")

        pt.set_cursor(CursorKind.FOCUS, n1)
        pt.set_cursor(CursorKind.OBJECT_NAV, n2, record_history=False)
        # Cursors remain distinct
        self.assertEqual(pt.get_cursor(CursorKind.FOCUS).runtime_id, "n1")
        self.assertEqual(pt.get_cursor(CursorKind.OBJECT_NAV).runtime_id, "n2")

        pt.set_cursor(CursorKind.FOCUS, n2)
        self.assertIn("Account Number", pt.history[-2].node_name)
        where = pt.where_am_i()
        self.assertIn("Verify OTP", where)
        self.assertIn("CoreBank", where)

        # Original control disappeared -> offer verified nearby
        msg = pt.return_to_last_place(verifier=lambda anchor: n_nearby)
        self.assertIn("disappeared", msg)
        self.assertIn("Customer Name", msg)

    def test_input_manager_conflicts_help_passthrough_and_touch_interrupt(self) -> None:
        im = InputManager()
        ok, msg = im.remap_gesture("Kasa+W", "Kasa+Tab", force=False)
        self.assertFalse(ok)
        self.assertIn("Conflict", msg)

        self.assertEqual(im.process_gesture("Kasa+1"), "Keyboard help on.")
        self.assertIn("where_am_i", im.process_gesture("Kasa+Tab"))
        self.assertEqual(im.process_gesture("Kasa+1"), "Keyboard help off.")

        self.assertEqual(im.process_gesture("Kasa+F2"), "Pass-through armed for next keystroke.")
        self.assertEqual(im.process_gesture("Ctrl+C"), "PASS_THROUGH:Ctrl+C")

        interrupted = []
        spoken = []
        im.handle_touch_or_mouse_explore(
            10, 20,
            hit_test=lambda x, y: "Save Button",
            interrupt_speech=lambda: interrupted.append(True),
            speak=spoken.append,
        )
        self.assertTrue(interrupted)
        self.assertEqual(spoken, ["Save Button"])


if __name__ == "__main__":
    unittest.main()
