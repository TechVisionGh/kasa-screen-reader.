"""Automatic updates from Kasa's public GitHub repository.

Kasa reads a small file, version.json, published next to each new installer:
    {"version": "0.15.0", "url": "https://.../KasaSetup-latest.exe", "sha256": "...", "notes": "..."}
If it names a newer version, Kasa says so; Kasa+U downloads the installer, checks its SHA-256 fingerprint
(a damaged or altered download is never run), installs it over the old version and starts Kasa again.
Settings are kept. Nothing is sent: it is one plain download of a public file.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import urllib.request
from dataclasses import dataclass
from typing import Optional, Tuple

REPO = "TechVisionGh/kasa-screen-reader"
VERSION_URL = f"https://raw.githubusercontent.com/{REPO}/main/version.json"


@dataclass
class UpdateInfo:
    version: str
    url: str
    sha256: str
    notes: str = ""


def parse_version(text: str) -> Tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", text or "")[:4]) or (0,)


def is_newer(candidate: str, current: str) -> bool:
    return parse_version(candidate) > parse_version(current)


def parse_info(data: dict) -> Optional[UpdateInfo]:
    try:
        version, url, sha = str(data["version"]), str(data["url"]), str(data["sha256"]).lower()
    except (KeyError, TypeError):
        return None
    if not url.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", sha):
        return None
    return UpdateInfo(version, url, sha, str(data.get("notes", "")))


def check(current: str, timeout: float = 6.0) -> Optional[UpdateInfo]:
    """The newer version, or None if Kasa is up to date (or the check could not be made)."""
    req = urllib.request.Request(VERSION_URL, headers={"User-Agent": f"KasaScreenReader/{current}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URL
        info = parse_info(json.loads(resp.read(65536).decode("utf-8")))
    return info if info and is_newer(info.version, current) else None


def download(info: UpdateInfo, timeout: float = 60.0) -> str:
    """Download the installer to a temporary file and verify it. Returns its path; raises on any mismatch."""
    req = urllib.request.Request(info.url, headers={"User-Agent": "KasaScreenReader-updater"})
    digest = hashlib.sha256()
    fd, path = tempfile.mkstemp(prefix="KasaSetup-", suffix=".exe")
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != info.sha256:
            raise ValueError("The downloaded update does not match its fingerprint. It was not installed.")
        return path
    except Exception:
        try:
            os.remove(path)
        except OSError:
            pass
        raise


def install(path: str) -> None:  # pragma: no cover - Windows only
    """Run the installer silently over the old version; it closes Kasa and starts the new one."""
    import subprocess
    subprocess.Popen([path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", '/TASKS=desktopicon', "/LAUNCH"],
                     close_fds=True, creationflags=0x00000008)  # DETACHED_PROCESS
