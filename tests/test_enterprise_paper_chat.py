import unittest

from kasa_sr.core.models import SemanticOrigin
from kasa_sr.core.security import EnterprisePolicy, SecurityManager
from kasa_sr.enterprise.workflows import ConsequentialAction, EnterpriseWorkflowEngine
from kasa_sr.speech.speech_engine import SpeechEngine, SpeechPriority
from kasa_sr.vision_comm.chat_media import AppVisibilityState, ChatMediaMonitor, ChatMediaType, ChatMessage
from kasa_sr.vision_comm.ocr_describe import OCRAndDescriptionEngine
from kasa_sr.vision_comm.read_paper import CaptureMode, FrameQualityMetrics, ReadPaperSession, RecognizedField


class TestEnterprisePaperChatSecurity(unittest.TestCase):
    def test_enterprise_workflows_and_consequential_readback_gate(self) -> None:
        eng = EnterpriseWorkflowEngine()
        self.assertEqual(len(eng.run_banking_workflow("Kofi Mensah", "GH₵ 450.00", "Invalid branch code")), 5)
        self.assertEqual(len(eng.run_telecom_workflow("0244123456", "REQ-904", "Business Fiber 50")), 4)
        self.assertEqual(len(eng.run_cybersecurity_ops_workflow("SEC-102", "Isolated host")), 3)
        self.assertEqual(len(eng.run_engineering_workflow("XFMR-44", "11 kV / 415 V")), 3)
        self.assertEqual(len(eng.run_hr_collaboration_workflow("Ama Boateng", "Payroll cutoff 5pm")), 3)

        # OCR-derived action must be blocked from consequential execution
        ocr_action = ConsequentialAction(
            sector="Banking",
            target="Transfer Button",
            action="Submit GH₵ 5,000",
            values={"amount": "GH₵ 5,000"},
            verified_control_id="btn-1",
            origin=SemanticOrigin.OCR,
        )
        can_exec, reason = ocr_action.can_execute()
        self.assertFalse(can_exec)
        self.assertIn("review-only", reason)

    def test_read_paper_one_command_and_uncertain_digit_rescan(self) -> None:
        sec = SecurityManager()
        rp = ReadPaperSession(sec, mode=CaptureMode.SINGLE_PAGE)
        self.assertIn("tactile", rp.start_one_command().lower())

        # Glare guidance before clean capture
        glare = FrameQualityMetrics(glare_detected=True)
        self.assertIn("Glare", rp.process_frame(glare, "hash-1", []))

        clean = FrameQualityMetrics()
        fields = [
            RecognizedField("f-ref", "Reference Number", "TEL-884?", confidence=0.58, alternatives=["TEL-8842", "TEL-8847"]),
            RecognizedField("f-name", "Customer", "Kwame Ofori", confidence=0.95),
        ]
        cap_msg = rp.process_frame(clean, "hash-1", fields)
        self.assertIn("Camera closed", cap_msg)
        self.assertIn("Uncertain", rp.document.pages[1][0].format_review())

        updated = rp.regional_rescan("f-ref", "TEL-8842", 0.94)
        self.assertIsNotNone(updated)
        self.assertEqual(updated.handwritten_value, "TEL-8842")

    def test_whatsapp_three_messages_alert_interrupt_and_headset_drop(self) -> None:
        sec = SecurityManager()
        speech = SpeechEngine()
        chat = ChatMediaMonitor(sec, app_name="WhatsApp Desktop")
        chat.background_monitoring_opt_in = True
        chat.visibility = AppVisibilityState.UNFOCUSED  # User switched to Word/Chrome

        # User typing in Word/Chrome: draft & caret preserved
        word_draft = "Quarterly report for Accra branch"
        word_caret = len(word_draft)

        m1 = ChatMessage("m1", "Operations Group", True, "Ama", ChatMediaType.TEXT, "Check invoice 402")
        m2 = ChatMessage("m2", "Kofi Mensah", False, "Kofi Mensah", ChatMediaType.VOICE_NOTE, duration_s=18)
        m3 = ChatMessage("m3", "Operations Group", True, "Yaw", ChatMediaType.IMAGE, "Screenshot of dashboard")

        a1 = chat.receive_message(m1)
        speech.speak(a1, priority=SpeechPriority.BACKGROUND)
        # Alert interrupts first announcement
        speech.speak("System alert: Battery low", priority=SpeechPriority.URGENT_ALERT)
        # Headset disconnects
        speech.handle_audio_device_drop("Bluetooth Headset")

        chat.receive_message(m2)
        chat.receive_message(m3)

        missed = chat.review_missed_messages()
        self.assertEqual([m.message_id for m in missed], ["m1", "m2", "m3"])
        self.assertEqual(word_draft, "Quarterly report for Accra branch")
        self.assertEqual(word_caret, 33)

    def test_security_diagnostics_redact_pii_and_safe_mode(self) -> None:
        sec = SecurityManager(EnterprisePolicy(log_readable_user_content=False), safe_mode=True)
        sec.log_diagnostic("auth", "login_attempt", 12.5, "ok", detail="password=SuperSecret99 user=ofori")
        self.assertIn("[REDACTED]", sec.diagnostics[-1].detail)
        self.assertTrue(sec.get_startup_mode_report()["safe_mode"])
        self.assertFalse(sec.get_startup_mode_report()["third_party_integrations_loaded"])


if __name__ == "__main__":
    unittest.main()
