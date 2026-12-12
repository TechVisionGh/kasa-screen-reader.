import tempfile
import unittest
from pathlib import Path

from kasa_sr.speech.ghana_lexicon import GhanaSpeechLexicon, SUPPORTED_DOCUMENTED_LOCALES
from kasa_sr.speech.speech_engine import SpeechEngine, SpeechPriority, UtteranceStatus
from kasa_sr.speech.voice_control import VoiceControlManager
from kasa_sr.speech.voice_studio import SpeechProfileKind, VoiceStudioManager
from kasa_sr.core.security import EnterprisePolicy, SecurityManager
from kasa_sr.core.models import AccessibleNode, Role


class TestSpeechStudio(unittest.TestCase):
    def test_five_non_ai_studio_voices_and_wav_render(self) -> None:
        studio = VoiceStudioManager()
        voices = studio.list_voices()
        self.assertEqual(len(voices), 11)  # 5 male + 5 female slots + Windows default
        self.assertEqual(sum(v.timbre == "Male" for v in voices), 5)
        self.assertEqual(sum(v.timbre == "Female" for v in voices), 5)
        for v in voices:
            self.assertFalse(v.is_ai_generated)
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = studio.render_studio_preview_wav(voices[0].voice_id, Path(tmp) / "kwame.wav")
            self.assertTrue(wav_path.exists())
            self.assertGreater(wav_path.stat().st_size, 1000)

        profile_cfg = studio.apply_profile(SpeechProfileKind.FAST_NAVIGATION)
        self.assertEqual(profile_cfg["voice_id"], "studio_abena_gh_en")

    def test_english_ghana_lexicon_and_documented_locales(self) -> None:
        lex = GhanaSpeechLexicon()
        lex.add_app_dictionary_entry("CoreBank", "TXN", "transaction")
        raw = "Kwabenya branch TXN GH₵ 1,250.50 on 10/12/2026 call +233 24 123 4567"
        norm = lex.normalize(raw, app_name="CoreBank")
        self.assertEqual(norm.original_text, raw)
        self.assertIn("1250 Ghana cedis and 50 pesewas", norm.spoken_text)
        self.assertIn("10 December 2026", norm.spoken_text)
        self.assertIn("Kwahbenyah", norm.spoken_text)
        self.assertIn("transaction", norm.spoken_text)

        self.assertIn("fr-FR", SUPPORTED_DOCUMENTED_LOCALES)
        self.assertEqual(lex.set_locale("en-GB"), "en-GB")
        with self.assertRaises(ValueError):
            lex.set_locale("tw-GH")

    def test_speech_interruption_recovery_and_headset_drop(self) -> None:
        engine = SpeechEngine()
        u1 = engine.speak("Reading long paragraph from banking report.", priority=SpeechPriority.CONTINUOUS_READING)
        u2 = engine.speak("Urgent: Session timeout in 30 seconds.", priority=SpeechPriority.URGENT_ALERT)
        self.assertEqual(u1.status, UtteranceStatus.INTERRUPTED)
        self.assertEqual(u2.status, UtteranceStatus.SPOKEN)

        rep = engine.repeat_interrupted()
        self.assertIsNotNone(rep)
        self.assertIn("long paragraph", rep.original_text)

        drop_msg = engine.handle_audio_device_drop("Jabra Bluetooth Headset")
        self.assertIn("Internal Speakers", drop_msg)
        self.assertEqual(engine.studio.active_voice_id, "win_native_studio")

        state = engine.reset_speech(preserve_state_cb=lambda: {"caret": 42, "draft": "Dear HR,"})
        self.assertEqual(state["preserved_state"]["caret"], 42)
        self.assertEqual(state["preserved_state"]["draft"], "Dear HR,")

    def test_voice_control_policy_and_numbered_controls(self) -> None:
        sec = SecurityManager(EnterprisePolicy(allow_microphone_voice_control=False))
        vc = VoiceControlManager(sec)
        ok, msg = vc.request_mic_activation(deliberate_ptt=True)
        self.assertFalse(ok)
        self.assertIn("Keyboard equivalents", msg)

        controls = vc.build_numbered_controls([
            AccessibleNode("b1", "Approve", Role.BUTTON),
            AccessibleNode("b2", "Reject", Role.BUTTON),
        ])
        self.assertEqual(len(controls), 2)
        self.assertIn("Approve", vc.execute_numbered_control(1))


if __name__ == "__main__":
    unittest.main()
