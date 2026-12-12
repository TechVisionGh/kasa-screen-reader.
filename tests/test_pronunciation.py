import tempfile
import unittest
from pathlib import Path

from kasa_sr.core.models import AccessibleNode, Role, State
from kasa_sr.speech.backends import ConsoleBackend, SpeechBackend
from kasa_sr.speech.eloquence_dict import KASA_MAIN, build_dictionaries, parse_dic
from kasa_sr.speech.ghana_lexicon import GhanaSpeechLexicon
from kasa_sr.speech.speech_engine import SpeechEngine, SpeechPriority
from kasa_sr.speech.text_cleanup import clean_for_speech


class Recorder(SpeechBackend):
    name = "eloquence"

    def __init__(self):
        self.calls = []

    def speak(self, text, rate, pitch):
        self.calls.append((text, pitch))

    def cancel(self):
        pass


class TestTextCleanup(unittest.TestCase):
    def test_typography_and_invisible_characters(self):
        self.assertEqual(clean_for_speech("It’s ready​…"), "It's ready...")

    def test_emoji_named_and_repeats_reduced(self):
        out = clean_for_speech("Done \U0001f44d\U0001f3fd ======")
        self.assertIn("thumbs up", out)
        self.assertNotIn("==", out)

    def test_long_numbers_read_in_digit_groups(self):
        self.assertEqual(clean_for_speech("Acct 1234567890"), "Acct 1 2 3, 4 5 6, 7 8 9, 0")
        self.assertEqual(clean_for_speech("GH 1,250.50 in 2026"), "GH 1,250.50 in 2026")
        self.assertEqual(clean_for_speech("1234567890", long_numbers_as_digits=False), "1234567890")


class TestLexiconForEngines(unittest.TestCase):
    def test_acronyms_need_exact_capitals(self):
        lex = GhanaSpeechLexicon()
        self.assertIn("Bank of Ghana", lex.normalize("Call BOG today").spoken_text)
        self.assertIn("bog", lex.normalize("a muddy bog").spoken_text)

    def test_eloquence_skips_generic_respellings(self):
        lex = GhanaSpeechLexicon()
        self.assertIn("Kwahbenyah", lex.normalize("Kwabenya branch").spoken_text)
        self.assertIn("Kwabenya", lex.normalize("Kwabenya branch", engine="eloquence").spoken_text)
        self.assertIn("SSNIT", lex.normalize("SSNIT number", engine="eloquence").spoken_text)
        lex.add_user_entry("Kwabenya", "my own")
        self.assertIn("my own", lex.normalize("Kwabenya", engine="eloquence").spoken_text)


class TestEloquenceDictionaries(unittest.TestCase):
    def test_merge_order_user_wins_and_files_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "community").mkdir()
            (folder / "community" / "enumain.dic").write_bytes(b"FAQ\teff ay kew\r\nKofi\tcommunity\r\n")
            (folder / "community" / "enuroot.dic").write_bytes(b"kwame\t`[kw1ami]\r\n")
            paths = build_dictionaries(folder, 65536)
            main = dict(parse_dic(paths["main"].read_text(encoding="cp1252")))
            self.assertEqual(main["FAQ"], "eff ay kew")
            self.assertEqual(main["Kofi"], KASA_MAIN["Kofi"])  # Kasa beats community
            (folder / "kasa-main.dic").write_text("; comment\nKofi\tKohfee\n", encoding="cp1252")
            main = dict(parse_dic(build_dictionaries(folder, 65536)["main"].read_text(encoding="cp1252")))
            self.assertEqual(main["Kofi"], "Kohfee")  # user beats Kasa
            self.assertIn("kwame", dict(parse_dic(paths["root"].read_text(encoding="cp1252"))))

    def test_bundled_dictionaries_used_when_none_installed(self):
        from kasa_sr.speech.eloquence_dict import BUNDLED_DIR
        self.assertTrue((BUNDLED_DIR / "enumain.dic").is_file())
        self.assertTrue((BUNDLED_DIR / "enuroot.dic").is_file())
        bundled_root = dict(parse_dic((BUNDLED_DIR / "enuroot.dic").read_text(encoding="cp1252")))
        self.assertGreater(len(bundled_root), 100)
        word = next(iter(bundled_root))
        with tempfile.TemporaryDirectory() as tmp:
            paths = build_dictionaries(Path(tmp), 65536)
            root = dict(parse_dic(paths["root"].read_text(encoding="cp1252")))
            self.assertEqual(root[word], bundled_root[word])
            main = dict(parse_dic(paths["main"].read_text(encoding="cp1252")))
            self.assertEqual(main["Kofi"], KASA_MAIN["Kofi"])  # Kasa's Ghanaian entries still win

    def test_installed_community_copy_beats_bundled(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "community").mkdir()
            (folder / "community" / "enuroot.dic").write_bytes(b"onlyhere\t`[.1on.0li]\r\n")
            root = dict(parse_dic(build_dictionaries(folder, 65536)["root"].read_text(encoding="cp1252")))
            self.assertEqual(root, {"onlyhere": "`[.1on.0li]"})

    def test_non_english_dialect_gets_no_english_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = build_dictionaries(Path(tmp), 131072)
            self.assertIsNone(paths["main"])


class TestSmoothSpeech(unittest.TestCase):
    def test_summary_gaps_follow_setting(self):
        from kasa_sr.core import models
        node = AccessibleNode("1", "Submit", Role.BUTTON, "App", states=State.DISABLED)
        self.assertEqual(node.to_summary(), "Submit, button, disabled")
        models.SUMMARY_SEPARATOR = " "
        try:
            self.assertNotIn(",", node.to_summary())
        finally:
            models.SUMMARY_SEPARATOR = ", "

    def test_capital_letter_pitch_and_cleanup_reach_engine(self):
        rec = Recorder()
        e = SpeechEngine()
        e.attach_backends([lambda: rec])
        e.speak("A", priority=SpeechPriority.KEYBOARD_NAV, pitch_delta=e.capital_pitch)
        import time
        deadline = time.monotonic() + 2
        while not rec.calls and time.monotonic() < deadline:
            time.sleep(0.01)
        e.finish_current()
        e.speak("ok — done", priority=SpeechPriority.KEYBOARD_NAV)
        import time
        deadline = time.monotonic() + 2
        while len(rec.calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(rec.calls[0], ("A", 4))
        self.assertEqual(rec.calls[1][0], "ok, done")
        e.worker.close()


if __name__ == "__main__":
    unittest.main()
