# Kasa Screen Reader — Windows Screen Reader & Workplace Accessibility Suite

**Kasa Screen Reader** (`kasa_sr`) is an original, production-oriented Windows screen reader for blind, deafblind, and low-vision users, engineered around independent end-to-end workplace task completion. It translates findings from the Filipika Workplace Software Accessibility Research Report (*Accessibility of Workplace Software for Employees with Visual Impairment: A Study of Banks and Telecommunications Companies*, Benjamin Ofori Ofankor, 2026) into concrete accessibility architecture, enterprise workflows, and automated verification.

## Supported Platforms & Architecture
- **Operating Systems**: Windows 10 (21H2 / 22H2, 64-bit) and Windows 11 (22H2 / 23H2 / 24H2)
- **CPU Architectures**: `x86_64` (AMD64) and `ARM64` (Windows on ARM)
- **Headless / CI Verification**: Runs cross-platform in simulation/test mode on Linux & macOS for automated regression testing of event ordering, speech priority/recovery, terminal review buffers, database semantics, and workflow state machines.
- **Accessibility APIs**: Windows UI Automation (`UIAutomationCore.dll`), MSAA (`oleacc.dll` / `IAccessible`), `IAccessible2`, Windows ConPTY (`CreatePseudoConsole`), Windows Magnification API (`Magnification.dll`), SAPI5 / Windows OneCore (`Windows.Media.SpeechSynthesis`), BrlAPI / USB-HID Braille.

## Core Capabilities
1. **Windows Accessibility Foundation**: Isolated provider pipeline with bounded queues, duplicate coalescing, meaningful repeat retention, distinct cursor tracking (Focus, Caret, Browse, ObjectNav, Mouse, BrailleReview), `WhereAmI`, `WhatChanged`, and `ReturnToLastPlace`.
2. **Five voice presets** (**Kwame**, **Abena**, **Kofi**, **Ama**, **Windows default**) applied to the Windows voices already installed; no voice data is bundled. Ghanaian English lexicon with English (Ghanaian, US, UK) and documented languages lexicon, cedi (`GH₵`) and `+233` phone normalization, and instant Bluetooth/headset drop recovery.
3. **Complete Desktop & Web Reading**: Browse/Focus modes, quick navigation, element lists, virtualized/SPA table navigation with headers, and state reporting across Chrome, Edge, Firefox, File Explorer, Settings, and Office.
4. **Refreshable Braille & Low-Vision Magnification**: Cursor routing, Grade 1/2, silent punctuation/table preservation, full-screen/lens/docked magnification, pinned regions (e.g. Excel formula bar), single-command View+Braille+Speech sync, and Screen Curtain.
5. **Enterprise & Database Access**: 3-tier access model (App Semantics -> Vendor Integration -> Visual Interpretation) with source disclosure and consequential-action readback for Banking, Telecom, Cybersecurity Ops, Engineering, HR/Collaboration, **Microsoft Access**, SSMS/DBeaver, and `sqlite3`/`psql`.
6. **In-Place Terminal & IDE Access**: Bounded searchable review buffer for CMD, PowerShell, PowerShell 7, Windows Terminal, WSL, and VS Code integrated terminal, plus diagnostics/diff/Problems/test/debugger navigation and Private Mode password redaction.
7. **One-Command Read Paper & Chat Media Access**: Guided overhead camera capture (print + pen handwriting), field-level uncertainty & regional rescan, and WhatsApp Desktop/Web message & media access preserving caret and drafts.

## Open source
Kasa is released under the MIT licence. Speech engines can be added as plug-ins without rebuilding
(see `docs/WRITING_SPEECH_DRIVERS.md`); Eloquence/IBMTTS is supported through a 32-bit helper using the
user's own licensed copy.

## Status (v0.7.0)
Live on Windows today: SAPI5 speech with hang watchdog, Kasa key (CapsLock/Insert) keyboard hook, UI Automation
focus announcements, Where am I, speech history, amount verification, barrier logging. Built and verified on
Windows 11 Pro (36/36 tests, real speech). Live reading has not yet been tested by a user. Browse mode, braille,
magnifier, Read Paper, OCR, chat and terminal review are unit-tested models not yet connected to Windows.
See `docs/TEST_RESULTS_REPORT.md`.

## Running & Testing
```bash
cd kasa_screen_reader
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m kasa_sr --cli-demo
PYTHONPATH=src python3 -m kasa_sr --safe-mode --diag
```

## Building on Windows
```powershell
powershell -ExecutionPolicy Bypass -File scripts/build_windows.ps1 -Arch x64   # tests, exe, smoke test, installer
```
See `installer/kasa_sr.iss` for the accessible Inno Setup installer configuration.
