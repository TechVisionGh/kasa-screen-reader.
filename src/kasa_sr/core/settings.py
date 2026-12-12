"""Persistent user settings with versioned migration (stored as JSON in the user's profile)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict, Optional

SETTINGS_VERSION = 5


def default_config_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        new, old = Path(base) / "KasaScreenReader", Path(base) / "FilipikaAccess"
        if not new.exists() and old.exists():  # carry settings and barrier log over from the old name
            try:
                import shutil
                shutil.copytree(old, new)
            except OSError:
                pass
        return new
    return Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "kasa-screen-reader"


@dataclass
class UserSettings:
    version: int = SETTINGS_VERSION
    voice_preset: str = "studio_kwame_gh_en"
    rate_multiplier: Optional[float] = None
    punctuation: str = "some"
    kasa_keys: str = "capslock,insert"  # which keys act as the Kasa modifier
    announce_window_changes: bool = True
    lower_priority_policy: str = "wait"
    record_control_names_in_barrier_log: bool = True
    echo_characters: bool = True
    echo_words: bool = True
    system_voice: Optional[str] = None  # exact installed voice picked with Kasa+Shift+V
    pitch: int = 0          # -10..10, added to the voice's natural pitch
    volume: int = 100       # 0..100
    speech_driver: str = "sapi5"  # "sapi5", "eloquence", or a plug-in driver name
    eloquence_dll: Optional[str] = None  # path to ECI.DLL; found automatically when empty
    auto_focus_mode: bool = False       # False: fields never take the keys until you press Enter
    auto_browse_when_leaving_field: bool = True  # back to browse mode when focus leaves a field
    # Apps that start without browse mode (their own arrow keys work). Matched as part of the app name.
    # Kasa+Space still switches browse mode on when you want to read like a web page.
    browse_mode_off_apps: list = field(default_factory=lambda: [
        "Code", "Cursor", "devenv", "WindowsTerminal", "WhatsApp", "Teams", "Slack", "Discord", "Telegram",
        "Signal", "Spotify"])
    per_app_mode: dict = field(default_factory=dict)  # app -> "browse" | "focus" | "app" (Kasa+Shift+Space)
    excel_column_headers: bool = True   # say the row-1 header before each Excel cell
    # AI. Local first; cloud only for apps listed here (Kasa+Shift+C). Keys live in Windows Credential Manager.
    ai_cloud_apps: list = field(default_factory=list)
    ai_cloud_provider: str = "claude"   # "claude" | "gemini"
    ai_claude_model: str = "claude-haiku-5-5"
    ai_gemini_model: str = "gemini-2.5-flash"
    ai_ollama_model: str = ""           # empty = first vision model found in Ollama
    ai_auto_labels: bool = True         # suggest a label when focus lands on an unlabelled control
    auto_describe_images: bool = True   # describe pictures as you reach them ("Image may contain ...")
    startup_sound: bool = True          # chime when Kasa starts and stops
    # WhatsApp (from the Chat Media Access add-on): read the open chat as it changes.
    check_updates: bool = True          # look for a newer Kasa on start (Kasa+U installs it)
    speech_gaps: bool = True            # pause between name, role and state, like NVDA
    interrupt_on_typing: bool = True    # typing a character stops whatever Kasa is saying (like NVDA)
    chat_announcements: bool = True
    chat_announce_outgoing: bool = True
    chat_announce_typing: bool = True
    chat_announce_recording: bool = True
    chat_background: bool = False       # also read the open chat while another app is in front
    custom_labels: dict = field(default_factory=dict)  # app -> {label_key: label} you approved
    # Diagnostics: log each focus change (app, role, control class, timing; never names or typed text).
    debug_log: bool = True
    eloquence_language: int = 65536     # ECI dialect: 65536 US English (community dictionaries), 65537 British


def migrate(data: Dict[str, Any]) -> Dict[str, Any]:
    v = int(data.get("version", 1))
    if v < 2:
        # v1 used "nvda_key"; v2 renames it to the product's own Kasa key.
        if "nvda_key" in data:
            data["kasa_keys"] = data.pop("nvda_key")
        data["version"] = 2
    if int(data.get("version", 2)) < 3:
        # v3: product renamed to Kasa; the modifier key setting is now "kasa_keys".
        if "filipika_keys" in data:
            data["kasa_keys"] = data.pop("filipika_keys")
        data["version"] = 3
    if int(data.get("version", 3)) < 4:
        # v4: Eloquence defaults to US English, the language the community dictionaries are written for.
        if data.get("eloquence_language") == 65537:
            data["eloquence_language"] = 65536
        data["version"] = 4
    if int(data.get("version", 4)) < 5:
        # v5: chat apps start in focus mode; refresh the default list (keeps any apps the user added).
        defaults = UserSettings().browse_mode_off_apps
        data["browse_mode_off_apps"] = sorted(set(data.get("browse_mode_off_apps", [])) | set(defaults))
        data["version"] = 5
    return data


def load_settings(path: Optional[Path] = None) -> UserSettings:
    path = path or default_config_dir() / "settings.json"
    try:
        data = migrate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return UserSettings()
    known = {f.name for f in fields(UserSettings)}
    return UserSettings(**{k: v for k, v in data.items() if k in known})


def save_settings(settings: UserSettings, path: Optional[Path] = None) -> Path:
    path = path or default_config_dir() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
    os.replace(tmp, path)  # atomic: a crash never leaves half-written settings
    return path
