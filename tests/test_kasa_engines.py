import os
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from kasa_sr.core.settings import UserSettings, load_settings
from kasa_sr.core.settings_ring import SettingsRing
from kasa_sr.speech import drivers
from kasa_sr.speech.backends import ConsoleBackend
from kasa_sr.speech.eloquence import (find_eci_dll, pe_machine, pitch_to_eci_baseline, rate_to_eci_speed,
                                      sanitize_for_eci)
from kasa_sr.speech.speech_engine import SpeechEngine

PLUGIN = '''
from kasa_sr.speech.backends import SpeechBackend
DRIVER_NAME = "demo"
class Driver(SpeechBackend):
    name = "demo"
    def __init__(self):
        self.spoken = []
    def speak(self, text, rate, pitch):
        self.spoken.append(text)
    def cancel(self):
        pass
    def list_voices(self):
        return ["Demo One", "Demo Two"]
'''


def fake_pe(path: Path, machine: int) -> None:
    data = bytearray(512)
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x84, machine)
    path.write_bytes(bytes(data))


class TestEloquenceHelpers(unittest.TestCase):
    def test_parameter_mapping(self):
        self.assertEqual(rate_to_eci_speed(0), 50)
        self.assertEqual(rate_to_eci_speed(10), 250)
        self.assertLess(rate_to_eci_speed(-10), 15)
        self.assertEqual(pitch_to_eci_baseline(0, 65), 65)
        self.assertEqual(pitch_to_eci_baseline(10, 90), 100)

    def test_sanitize_removes_annotation_and_newlines(self):
        self.assertEqual(sanitize_for_eci("a`1 b\nc"), "a'1 b c")

    def test_finds_dll_in_nvda_addon_and_reads_bitness(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "nvda" / "addons" / "IBMTTS" / "synthDrivers" / "ibmtts"
            d.mkdir(parents=True)
            dll = d / "ECI.DLL"
            fake_pe(dll, 0x14C)
            with mock.patch.dict(os.environ, {"APPDATA": tmp}):
                self.assertEqual(Path(find_eci_dll()), dll)
            self.assertEqual(pe_machine(str(dll)), "x86")
            self.assertEqual(find_eci_dll(str(dll)), str(dll))


class TestDriversAndPlugins(unittest.TestCase):
    def test_plugin_is_loaded_and_offered(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "demo.py").write_text(PLUGIN)
            (Path(tmp) / "broken.py").write_text("raise RuntimeError('bad plug-in')")
            plugins = drivers.load_plugins(Path(tmp))
            self.assertIn("demo", plugins)
            names = drivers.available_driver_names(UserSettings(), plugins)
            self.assertIn("demo", names)
            self.assertEqual(names[-1], "console")
            factories = drivers.factories_for(UserSettings(speech_driver="demo"), plugins=plugins)
            self.assertIs(factories[0], plugins["demo"])

    def test_unknown_driver_falls_back(self):
        factories = drivers.factories_for(UserSettings(speech_driver="nope"), plugins={})
        self.assertTrue(factories)
        self.assertIs(factories[-1], ConsoleBackend)


class TestSettingsRing(unittest.TestCase):
    def setUp(self):
        self.e = SpeechEngine()
        console = ConsoleBackend(stream=None)
        console.list_voices = lambda: ["Voice A", "Voice B"]
        self.e.attach_backends([lambda: console])
        self.switched = []
        self.ring = SettingsRing(self.e, lambda: ["sapi5", "eloquence", "console"], self._switch)

    def tearDown(self):
        if self.e.worker:
            self.e.worker.close()

    def _switch(self, name):
        self.switched.append(name)
        return name

    def test_move_and_change_values(self):
        self.assertTrue(self.ring.move(+1).startswith("Pitch"))
        self.assertIn("55 percent", self.ring.change(+1))
        self.assertTrue(self.ring.move(+1).startswith("Volume"))
        self.assertEqual(self.ring.change(-1), "Volume 95 percent.")
        self.ring.move(+1)
        self.assertIn("Punctuation", self.ring.change(+1))

    def test_voice_and_synthesizer(self):
        while self.ring.item != "voice":
            self.ring.move(-1)
        self.assertEqual(self.ring.change(+1), "Voice A")
        self.assertEqual(self.ring.change(+1), "Voice B")
        self.ring.move(-1)
        self.assertEqual(self.ring.item, "synthesizer")
        self.assertEqual(self.ring.change(+1), "Windows voices")
        self.assertEqual(self.switched, ["sapi5"])


class TestChatAppsStartInFocusMode(unittest.TestCase):
    def test_whatsapp_and_chat_apps_listed_and_migrated(self):
        defaults = UserSettings().browse_mode_off_apps
        for app in ("WhatsApp", "Teams", "Slack", "Code"):
            self.assertIn(app, defaults)
        self.assertTrue(any(a.lower() in "whatsapp.root" for a in defaults))
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "settings.json"
            p.write_text('{"version": 4, "browse_mode_off_apps": ["MyBankApp"]}')
            s = load_settings(p)
            self.assertIn("MyBankApp", s.browse_mode_off_apps)
            self.assertIn("WhatsApp", s.browse_mode_off_apps)


class TestSettingsMigrationToKasa(unittest.TestCase):
    def test_v2_settings_migrate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "settings.json"
            p.write_text('{"version": 2, "filipika_keys": "insert", "pitch": 3}')
            s = load_settings(p)
            self.assertEqual(s.kasa_keys, "insert")
            self.assertEqual(s.pitch, 3)
            self.assertEqual(s.speech_driver, "sapi5")


if __name__ == "__main__":
    unittest.main()
