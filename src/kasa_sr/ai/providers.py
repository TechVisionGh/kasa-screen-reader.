"""Kasa AI: understand screens that programs do not describe.

Three kinds of provider, tried in this order for each request:
  1. Cloud (Claude or Gemini) - only for apps the user has allowed (Kasa+Shift+C), with a key stored in
     Windows Credential Manager (never in settings files). Password fields and private mode never go out.
  2. Local vision model through Ollama (http://localhost:11434) - private and offline, if installed.
  3. Built-in, no model: Windows OCR text and screen layout - always available.

Everything here except the HTTP calls is pure logic and unit-tested.
"""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

MAX_IMAGE_EDGE = 1568  # works on every Claude model; larger images are shrunk before upload

PROMPT_DESCRIBE = ("You are the eyes of a blind computer user. Describe this screen or image in 2 to 5 short "
                   "sentences: what it is, the important text read exactly, and what can be done here. For icons "
                   "without text, say what they most likely mean. No preamble.")
PROMPT_LABEL = ("This image shows one control from an application, in the centre. Reply with a label of 1 to 4 "
                "words saying what the control does, for a screen reader. Reply with the label only.")
PROMPT_ASK = ("You are the eyes of a blind computer user looking at their screen. Answer their question briefly "
              "and exactly; read numbers and names exactly as shown; say where things are (top, left, etc.). "
              "Question: ")


def prompt_recognize(width: int, height: int) -> str:
    return ("You are making this screen usable for a blind person. List every interactive control and every "
            "important piece of text, in reading order (top to bottom, left to right). Reply with JSON only: an "
            'array of objects {"type": "button|link|edit|checkbox|radio|combo|tab|menu|heading|text|image", '
            '"label": "short text", "x": int, "y": int, "w": int, "h": int} using pixel coordinates of this '
            f"image, which is {width} by {height} pixels. Give unlabelled icons a likely label.")


@dataclass
class ScreenElement:
    kind: str
    label: str
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


def parse_elements(reply: str, scale: float = 1.0, offset_x: int = 0, offset_y: int = 0) -> List[ScreenElement]:
    """Pull the JSON array out of a model reply and map image pixels back to screen pixels."""
    match = re.search(r"\[.*\]", reply or "", re.S)
    if not match:
        return []
    try:
        data = json.loads(match.group(0))
    except ValueError:
        return []
    out: List[ScreenElement] = []
    for d in data if isinstance(data, list) else []:
        if not isinstance(d, dict):
            continue
        try:
            label = str(d.get("label", "")).strip()
            kind = str(d.get("type", "text")).strip().lower()
            x, y, w, h = (int(float(d.get(k, 0))) for k in ("x", "y", "w", "h"))
        except (TypeError, ValueError):
            continue
        if not label and kind == "text":
            continue
        s = scale if scale > 0 else 1.0
        out.append(ScreenElement(kind, label, offset_x + int(x / s), offset_y + int(y / s), max(1, int(w / s)),
                                 max(1, int(h / s))))
    return out


def clean_label(reply: str) -> str:
    """First line of a model reply, without quotes or a closing full stop."""
    if not reply or not reply.strip():
        return ""
    text = reply.strip().splitlines()[0].strip()
    text = re.sub(r"[.\s]+$", "", text.strip("\"'")).strip("\"'")
    return text[:60]


# ----------------------------------------------------------------- providers
Http = Callable[[str, bytes, Dict[str, str], float], Dict[str, Any]]


def http_json(url: str, body: bytes, headers: Dict[str, str], timeout: float) -> Dict[str, Any]:  # pragma: no cover
    req = urllib.request.Request(url, data=body if body else None, headers=headers, method="POST" if body else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class Provider:
    name = "none"
    is_cloud = False

    def ask(self, prompt: str, png: Optional[bytes]) -> str:
        raise NotImplementedError


class ClaudeProvider(Provider):
    name, is_cloud = "Claude", True

    def __init__(self, api_key: str, model: str = "claude-haiku-5-5", http: Http = http_json) -> None:
        self.api_key, self.model, self.http = api_key, model, http

    def ask(self, prompt: str, png: Optional[bytes]) -> str:
        content: List[Dict[str, Any]] = []
        if png:
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                        "data": base64.b64encode(png).decode("ascii")}})
        content.append({"type": "text", "text": prompt})  # image first, then the question
        body = json.dumps({"model": self.model, "max_tokens": 1500,
                           "messages": [{"role": "user", "content": content}]}).encode("utf-8")
        data = self.http("https://api.anthropic.com/v1/messages", body,
                         {"x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                          "content-type": "application/json"}, 45.0)
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()


class GeminiProvider(Provider):
    name, is_cloud = "Gemini", True

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash", http: Http = http_json) -> None:
        self.api_key, self.model, self.http = api_key, model, http

    def ask(self, prompt: str, png: Optional[bytes]) -> str:
        parts: List[Dict[str, Any]] = []
        if png:
            parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png).decode("ascii")}})
        parts.append({"text": prompt})
        body = json.dumps({"contents": [{"parts": parts}]}).encode("utf-8")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        data = self.http(url, body, {"content-type": "application/json", "x-goog-api-key": self.api_key}, 45.0)
        cands = data.get("candidates") or [{}]
        return "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", [])).strip()


class OllamaProvider(Provider):
    name, is_cloud = "local AI", False

    def __init__(self, model: str = "", base: str = "http://localhost:11434", http: Http = http_json) -> None:
        self.base, self.http = base.rstrip("/"), http
        self.model = model or self._pick_vision_model()

    def _pick_vision_model(self) -> str:
        data = self.http(f"{self.base}/api/tags", b"", {}, 2.0)
        names = [m.get("name", "") for m in data.get("models", [])]
        for hint in ("qwen2.5vl", "qwen3-vl", "gemma3", "llava", "llama3.2-vision", "minicpm-v", "moondream"):
            for n in names:
                if hint in n.lower():
                    return n
        raise RuntimeError("No vision model in Ollama. Install one, e.g.: ollama pull gemma3")

    def ask(self, prompt: str, png: Optional[bytes]) -> str:
        msg: Dict[str, Any] = {"role": "user", "content": prompt}
        if png:
            msg["images"] = [base64.b64encode(png).decode("ascii")]
        body = json.dumps({"model": self.model, "messages": [msg], "stream": False}).encode("utf-8")
        data = self.http(f"{self.base}/api/chat", body, {"content-type": "application/json"}, 120.0)
        return str(data.get("message", {}).get("content", "")).strip()


# ------------------------------------------------------------ key storage
CRED_PREFIX = "KasaScreenReader/"


def save_key(provider: str, key: str) -> None:  # pragma: no cover - Windows only
    import win32cred  # type: ignore
    win32cred.CredWrite({"Type": win32cred.CRED_TYPE_GENERIC, "TargetName": CRED_PREFIX + provider.lower(),
                         "UserName": "kasa", "CredentialBlob": key,
                         "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)


def load_key(provider: str) -> Optional[str]:  # pragma: no cover - Windows only
    try:
        import win32cred  # type: ignore
        cred = win32cred.CredRead(CRED_PREFIX + provider.lower(), win32cred.CRED_TYPE_GENERIC)
        blob = cred["CredentialBlob"]
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)
    except Exception:
        return None


# ----------------------------------------------------------------- router
@dataclass
class AIRouter:
    """Chooses where a request may go. Cloud only for allowed apps and never for protected content."""
    cloud_apps: List[str] = field(default_factory=list)
    cloud_provider: str = "claude"           # "claude" | "gemini"
    claude_model: str = "claude-haiku-5-5"
    gemini_model: str = "gemini-2.5-flash"
    ollama_model: str = ""
    key_loader: Callable[[str], Optional[str]] = load_key
    http: Http = http_json
    _ollama: Optional[Provider] = None
    _ollama_checked: bool = False

    def cloud_allowed(self, app: str) -> bool:
        return app.lower() in {a.lower() for a in self.cloud_apps}

    def local(self) -> Optional[Provider]:
        if not self._ollama_checked:
            self._ollama_checked = True
            try:
                self._ollama = OllamaProvider(self.ollama_model, http=self.http)
            except Exception:
                self._ollama = None
        return self._ollama

    def cloud(self) -> Optional[Provider]:
        key = self.key_loader(self.cloud_provider)
        if not key:
            return None
        if self.cloud_provider == "gemini":
            return GeminiProvider(key, self.gemini_model, http=self.http)
        return ClaudeProvider(key, self.claude_model, http=self.http)

    def choose(self, app: str, protected: bool = False, private_mode: bool = False) -> Optional[Provider]:
        if self.cloud_allowed(app) and not protected and not private_mode:
            c = self.cloud()
            if c is not None:
                return c
        return self.local()
