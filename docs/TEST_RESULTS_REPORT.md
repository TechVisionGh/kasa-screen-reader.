# Kasa Screen Reader — Test Results (v0.6.0)

Three kinds of evidence are kept separate: automated tests, hands-on Windows checks, and user pilots.

## 1. Automated tests — 87 / 87 pass (v0.10.0)
| Host | Python | Result |
| :--- | :--- | :--- |
| Linux x86_64 (development container) | 3.13 | 36 passed |
| Windows 11 Pro 10.0.26300, x64 (DESKTOP-BFGKSEH), 10 Dec 2026 | 3.14.6 | 36 passed |

Covers: event pipeline (stale focus, coalescing, repeat alerts, provider timeout), place tracking, gesture
canonicalisation and Kasa-key chords (double-tap CapsLock/Insert, Ctrl stops speech, Shift-tap pause,
pass-through), UIA/MSAA role tables (incl. TitleBar ≠ dialog, Tab vs TabItem, password edits), speech priority
(low priority never wipes an urgent alert; review policy), audio backend delivery, **watchdog recovery from a
hung synthesizer**, rate and history review, punctuation levels, lexicon and cedi/phone/date normalisation,
amount verification, barrier log privacy and CSV round-trip, settings migration and atomic save, SQL error
line/column location, terminal carriage-return progress and alternate screen, plus the original 19 model tests.

## 2. Hands-on Windows checks — Windows 11 Pro 26300 x64, 10 Dec 2026
| Check | Result |
| :--- | :--- |
| PyInstaller build (windowed + console exe) | Pass |
| Inno Setup installer compiled (`KasaSetup-0.6.0-x64.exe`, Inno Setup 6.7.3) | Pass (install not yet run) |
| Frozen exe `--diag` | Pass; elevated = false, uiAccess = false (expected for unsigned per-user build) |
| SAPI5 backend start and voice enumeration | Pass: 5 voices incl. OneCore (David, Zira, Mark) |
| Real speech output `--say` | Pass, heard by the user |
| Amount verification in frozen exe | Pass |
| Live reader starts and stays running (windowed and console builds, 11 Dec 2026) | Pass; no crash, no Code Integrity block |
| First live use by the user (v0.6.0) | Ran. Feedback: too slow, no typing echo, voices poor; fixed in v0.6.1 (faster rates, 1-step rate keys, typing echo, caret reading, 10 voice slots, no pitch shift) |
| Installer install / uninstall / Safe Mode shortcut | Not yet tested |
| Bluetooth headset removal during speech | Not yet tested |

## 3. User pilot
None yet. Section 9.1 scorecard template is in `WORKPLACE_PILOT_SCORECARD.md`; barriers logged with
Kasa+F12 export with `--export-scorecard`.

## 4. Known limits
- uiAccess off: admin windows, UAC and the sign-in screen cannot be read until the build is code-signed,
  manifested `uiAccess=true` and installed under Program Files.
- Running alongside NVDA/JAWS causes key conflicts (both use CapsLock/Insert).
- Backspace speaks only characters typed in this session; deleting older text is silent.
