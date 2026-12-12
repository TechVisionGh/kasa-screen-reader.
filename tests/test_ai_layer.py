import json
import unittest

from kasa_sr.ai.providers import (AIRouter, ClaudeProvider, GeminiProvider, OllamaProvider, clean_label,
                                  parse_elements, prompt_recognize)
from kasa_sr.core.models import AccessibleNode, Role


class FakeHttp:
    def __init__(self, replies):
        self.replies, self.calls = replies, []

    def __call__(self, url, body, headers, timeout):
        self.calls.append((url, json.loads(body) if body else None, headers))
        for key, reply in self.replies.items():
            if key in url:
                return reply
        raise OSError("unreachable")


class TestParsing(unittest.TestCase):
    def test_elements_mapped_back_to_screen(self):
        reply = 'Here you go: [{"type":"button","label":"Pay","x":100,"y":50,"w":40,"h":20},' \
                '{"type":"text","label":"","x":0,"y":0,"w":1,"h":1},{"type":"edit","label":"Amount","x":"10","y":5,"w":50,"h":10}]'
        els = parse_elements(reply, scale=0.5, offset_x=1000, offset_y=200)
        self.assertEqual([e.label for e in els], ["Pay", "Amount"])
        self.assertEqual((els[0].x, els[0].y, els[0].w), (1200, 300, 80))
        self.assertEqual(els[0].center, (1240, 320))
        self.assertEqual(parse_elements("no json here"), [])

    def test_label_cleanup_and_prompt(self):
        self.assertEqual(clean_label('"Send message."\nextra'), "Send message")
        self.assertIn("800 by 600", prompt_recognize(800, 600))

    def test_label_key_prefers_automation_id(self):
        a = AccessibleNode("1", "", Role.BUTTON, class_name="Button", automation_id="btnPay")
        self.assertEqual(a.label_key(), "button|Button|btnPay")
        b = AccessibleNode("2", "", Role.BUTTON, window_title="Teller", position_in_set=3, set_size=9)
        self.assertIn("Teller|3/9", b.label_key())


class TestProviders(unittest.TestCase):
    def test_claude_sends_image_first_with_headers(self):
        http = FakeHttp({"anthropic": {"content": [{"type": "text", "text": "A login form."}]}})
        out = ClaudeProvider("sk-test", http=http).ask("Describe", b"PNG")
        self.assertEqual(out, "A login form.")
        url, body, headers = http.calls[0]
        self.assertEqual(body["messages"][0]["content"][0]["type"], "image")
        self.assertEqual(body["messages"][0]["content"][1]["text"], "Describe")
        self.assertEqual(headers["x-api-key"], "sk-test")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")

    def test_gemini_and_ollama(self):
        http = FakeHttp({"generativelanguage": {"candidates": [{"content": {"parts": [{"text": "Ok"}]}}]}})
        self.assertEqual(GeminiProvider("g", http=http).ask("q", b"x"), "Ok")
        http = FakeHttp({"/api/tags": {"models": [{"name": "llama3:8b"}, {"name": "gemma3:4b"}]},
                         "/api/chat": {"message": {"content": "Local answer"}}})
        p = OllamaProvider(http=http)
        self.assertEqual(p.model, "gemma3:4b")
        self.assertEqual(p.ask("q", b"x"), "Local answer")
        self.assertIn("images", http.calls[-1][1]["messages"][0])

    def test_ollama_without_vision_model_fails_clearly(self):
        http = FakeHttp({"/api/tags": {"models": [{"name": "llama3:8b"}]}})
        with self.assertRaises(RuntimeError):
            OllamaProvider(http=http)


class TestRouterPrivacy(unittest.TestCase):
    def router(self, key="k", ollama=True):
        replies = {"/api/tags": {"models": [{"name": "qwen2.5vl:7b"}]}} if ollama else {}
        return AIRouter(cloud_apps=["chrome"], key_loader=lambda p: key, http=FakeHttp(replies))

    def test_cloud_only_for_allowed_apps(self):
        r = self.router()
        self.assertTrue(r.choose("Chrome").is_cloud)
        self.assertFalse(r.choose("CoreBanking").is_cloud)  # not allowed: local model

    def test_protected_and_private_never_go_to_cloud(self):
        r = self.router()
        self.assertFalse(r.choose("chrome", protected=True).is_cloud)
        self.assertFalse(r.choose("chrome", private_mode=True).is_cloud)

    def test_no_key_and_no_local_model(self):
        self.assertIsNone(self.router(key=None, ollama=False).choose("chrome"))
        self.assertEqual(self.router(key=None).choose("chrome").name, "local AI")


if __name__ == "__main__":
    unittest.main()
