"""Stability: speech never stays silent after a hang, Ctrl always stops speech at once, keys never clash,
the log never blocks, and Kasa notices an unexpected stop."""
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

from kasa_sr.core import run_marker, status
from kasa_sr.core.input_manager import InputManager
from kasa_sr.core.logwriter import LogWriter
from kasa_sr.platform_win.keyboard_hook import hook_seems_lost
from kasa_sr.speech.backends import ConsoleBackend, SpeechBackend
from kasa_sr.speech.speech_engine import SpeechEngine, SpeechPriority


def wait_for(cond, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not cond() and time.monotonic() < deadline:
        time.sleep(0.01)
    return cond()


class FlakyVoice(SpeechBackend):
    """Like a Windows voice after a headset drop: the first copy hangs, a fresh copy works."""
    name = "flaky"
    made = 0

    def __init__(self):
        FlakyVoice.made += 1
        self.copy = FlakyVoice.made
        self.spoken = []

    def speak(self, text, rate, pitch):
        if self.copy == 1:
            time.sleep(3)
        self.spoken.append(text)

    def cancel(self):
        pass


class SwitchableVoice(SpeechBackend):
    """A preferred voice that hangs while ``broken`` is True and works again once it is False."""
    name = "chosen"
    broken = True

    def speak(self, text, rate, pitch):
        if SwitchableVoice.broken:
            time.sleep(3)

    def cancel(self):
        pass


class TestSpeechRecovery(unittest.TestCase):
    def test_hung_voice_is_restarted_not_replaced_by_silence(self):
        FlakyVoice.made = 0
        console = ConsoleBackend(stream=None)
        e = SpeechEngine()
        e.attach_backends([FlakyVoice, lambda: console])
        e.worker.hang_timeout_s = 0.2
        e.speak("First", priority=SpeechPriority.DIRECT_REQUEST)
        time.sleep(0.35)
        self.assertIsNotNone(e.check_health())
        self.assertEqual(e.worker.backend_name, "flaky")  # restarted, not the silent console voice
        e.finish_current()
        e.speak("Second", priority=SpeechPriority.DIRECT_REQUEST)
        self.assertTrue(wait_for(lambda: "Second" in e.worker.backend.spoken))
        self.assertNotIn("Second", console.spoken)
        e.worker.close()

    def test_returns_to_chosen_voice_once_it_works_again(self):
        SwitchableVoice.broken = True
        console = ConsoleBackend(stream=None)
        e = SpeechEngine()
        e.attach_backends([SwitchableVoice, lambda: console])
        e.retry_preferred_after_s = 0.1
        for _ in range(2):  # hangs twice: Kasa moves to the fallback
            e.worker.hang_timeout_s = 0.2
            e.speak("Hello", priority=SpeechPriority.DIRECT_REQUEST)
            time.sleep(0.35)
            self.assertIsNotNone(e.check_health())
            e.finish_current()
        self.assertEqual(e.worker.backend_name, "console")
        SwitchableVoice.broken = False
        time.sleep(0.15)
        msg = e.check_health()
        self.assertIn("chosen voice", msg or "")
        self.assertEqual(e.worker.backend_name, "chosen")
        self.assertIsNone(e.check_health())  # back home: no more retries
        e.worker.close()

    def test_no_retry_when_chosen_voice_never_started(self):
        def broken():
            raise RuntimeError("Eloquence not installed")
        console = ConsoleBackend(stream=None)
        e = SpeechEngine()
        e.attach_backends([broken, lambda: console])
        e.retry_preferred_after_s = 0.0
        self.assertEqual(e.worker.backend_name, "console")
        self.assertIsNone(e.check_health())
        e.worker.close()

    def test_stop_does_not_wait_for_a_busy_speech_lock(self):
        console = ConsoleBackend(stream=None)
        e = SpeechEngine()
        e.attach_backends([lambda: console])
        cancelled = threading.Event()
        real_cancel = e.worker.cancel
        e.worker.cancel = lambda: (cancelled.set(), real_cancel())
        holder_ready, release = threading.Event(), threading.Event()

        def hold_lock():
            with e._lock:  # another thread in the middle of a slow speech call
                holder_ready.set()
                release.wait(2)

        t = threading.Thread(target=hold_lock)
        t.start()
        holder_ready.wait(1)
        stopper = threading.Thread(target=e.stop)
        stopper.start()
        self.assertTrue(cancelled.wait(0.5), "Ctrl must cut the voice off before the lock is free")
        release.set()
        t.join(2)
        stopper.join(2)
        e.worker.close()


class TestKeys(unittest.TestCase):
    def test_every_default_key_does_one_thing(self):
        import inspect
        import re
        from kasa_sr.core import input_manager
        from kasa_sr.core.input_manager import canonical_gesture
        keys = re.findall(r'GestureBinding\("([^"]+)"', inspect.getsource(input_manager))
        canon = [canonical_gesture(k) for k in keys]
        dupes = sorted({k for k in canon if canon.count(k) > 1})
        self.assertEqual(dupes, [], f"keys bound twice: {dupes}")

    def test_repeat_interrupted_and_time_keys_are_reachable(self):
        im = InputManager()
        commands = {b.command for b in im.bindings.values()}
        self.assertIn("repeat_interrupted", commands)
        self.assertIn("ai_recognize", commands)
        self.assertTrue(im.is_bound("Kasa+Ctrl+R"))
        self.assertTrue(im.is_bound("Kasa+Shift+T"))


class TestTimeAndBattery(unittest.TestCase):
    def test_sentences(self):
        now = datetime(2026, 12, 12, 14, 5)
        self.assertEqual(status.describe_time(now), "2:05 in the afternoon, Saturday 12 December")
        self.assertEqual(status.describe_battery(status.Battery(80, False)), "Battery 80 percent, on battery.")
        self.assertEqual(status.describe_battery(status.Battery(55, True, charging=True)),
                         "Battery 55 percent, charging.")
        self.assertEqual(status.describe_battery(status.Battery(None, True, has_battery=False)),
                         "No battery: running on mains power.")
        self.assertEqual(status.describe_battery(None), "Battery level not known.")
        self.assertEqual(status.time_and_battery(now, read=lambda: None),
                         "2:05 in the afternoon, Saturday 12 December. Battery level not known.")


class TestRunMarker(unittest.TestCase):
    def test_unexpected_stop_is_noticed_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertIsNone(run_marker.begin(folder, "0.15.2"))
            run_marker.end(folder)
            self.assertIsNone(run_marker.begin(folder, "0.15.2"))  # closed normally last time
            previous = run_marker.begin(folder, "0.15.2")  # never ended: crash or power cut
            self.assertIn("0.15.2 started", previous)
            self.assertIn("did not close properly", run_marker.notice(previous))
            self.assertEqual(run_marker.notice(None), "")


class TestLogWriter(unittest.TestCase):
    def test_writes_on_its_own_thread_and_stays_small(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "kasa.log"
            log = LogWriter(path, max_bytes=2000)
            t0 = time.monotonic()
            for i in range(400):
                log.write(f"line {i} " + "x" * 40)
            self.assertLess(time.monotonic() - t0, 0.5)  # the caller never waits for the disk
            log.close()
            self.assertLessEqual(path.stat().st_size, 2000)  # even a burst never grows the log past its cap
            self.assertIn("line 399", path.read_text(encoding="utf-8"))  # the newest lines are kept
            log.write("after the burst " + "y" * 100)  # a full log moves to kasa.old.log and a new one starts
            log.close()
            self.assertTrue((Path(tmp) / "kasa.old.log").is_file())
            self.assertIn("after the burst", path.read_text(encoding="utf-8"))
            self.assertLessEqual(path.stat().st_size, 2000)

    def test_full_queue_drops_instead_of_blocking(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = LogWriter(Path(tmp) / "kasa.log", max_queue=1)
            log._ensure_thread = lambda: None  # no writer: the queue fills up
            log.write("a")
            log.write("b")
            self.assertEqual(log.dropped, 1)


class TestKeyboardHookRepair(unittest.TestCase):
    def test_alive_hook_is_left_alone(self):
        self.assertFalse(hook_seems_lost(10_000, 9_900, 10_500, 0, False))

    def test_keys_pressed_but_hook_deaf_triggers_repair(self):
        self.assertTrue(hook_seems_lost(20_000, 10_000, 21_000, 0, False))

    def test_moving_mouse_or_recent_repair_or_old_input_does_not(self):
        self.assertFalse(hook_seems_lost(20_000, 10_000, 21_000, 0, True))
        self.assertFalse(hook_seems_lost(20_000, 10_000, 21_000, 15_000, False))
        self.assertFalse(hook_seems_lost(20_000, 10_000, 30_000, 0, False))

    def test_tick_wraparound(self):
        wrap = 2 ** 32
        self.assertFalse(hook_seems_lost(5, wrap - 100, 50, 0, False))  # hook heard keys just before the wrap
        self.assertTrue(hook_seems_lost(9_000, wrap - 100, 9_500, wrap - 20_000, False))


if __name__ == "__main__":
    unittest.main()
