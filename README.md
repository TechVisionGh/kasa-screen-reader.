# Kasa Screen Reader

A free, open-source screen reader for Windows 10 and 11, made in Ghana by **Tech Vision GH** for blind and
low-vision people at home and at work. *Kasa* means "speak" in Twi.

## Download
**[Download the latest Kasa installer (Windows 64-bit)](https://github.com/TechVisionGh/kasa-screen-reader/raw/main/releases/KasaSetup-latest.exe)**

Run it, then press **Ctrl+Alt+K** to start Kasa. Windows may say "Windows protected your PC" because the
installer is not signed yet: choose **More info**, then **Run anyway**.

Kasa updates itself: when a new version is published it tells you, and **Kasa+U** installs it over the old one
(your settings are kept). The Kasa key is **CapsLock** or **Insert**.

## What works today (beta)
- Speech with Windows voices (SAPI5 / OneCore) and Eloquence (your own licensed IBMTTS copy), with
  Ghanaian names and places in the pronunciation dictionary, and the AltIBMTTSDictionaries word fixes by
  Mohamed00 built in
- Focus reading in Windows, File Explorer, Office, Chrome, Edge and apps built on web views
- Browse mode for web pages with quick navigation (H, K, B, E, F and more); fields only take keys when you
  press Enter, like NVDA
- WhatsApp Desktop: new messages, messages you send, "typing" and "recording", voice notes, media,
  chat inbox (built on the Chat Media Access NVDA add-on by Tech Vision GH)
- PowerShell, Command Prompt and Windows Terminal output
- Typing echo, speech history, amount verification for money fields, web alerts and live regions
- OCR (Kasa+O) and optional AI descriptions of images and screens, local (Ollama) or cloud with your own key

Full key list: [docs/USER_GUIDE_AND_KEYMAP.md](docs/USER_GUIDE_AND_KEYMAP.md).
Not yet available: braille, magnifier, screen curtain, camera document reading.

## Privacy
Nothing you type or read is sent anywhere unless you turn on cloud AI for a specific app. Password fields are
never read, sent or logged. The diagnostic log records control types and timings, never names or text.

## Building from source
Python 3.11+ on Windows: `scripts\build_windows.ps1` builds the program and, with Inno Setup 6 installed,
the installer. Tests run anywhere: `python -m pytest tests`.

## Licence
MIT. Eloquence is not included; Kasa uses your own installed copy.
