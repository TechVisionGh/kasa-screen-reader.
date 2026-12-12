# Kasa Screen Reader — Compatibility Matrix

## 1. Operating Systems & CPU Architectures
| Platform | Architecture | Build Target | Verification Status | Notes |
| :--- | :--- | :--- | :--- | :--- |
| Windows 10 (21H2 / 22H2) | x86_64 (AMD64) | PyInstaller + Inno Setup 6 | Not yet tested | Native UIA, MSAA, SAPI5, ConPTY, Magnification API |
| Windows 11 Pro 10.0.26300 | x86_64 | PyInstaller 6 + Inno Setup 6.7.3, Python 3.14.6 | **Build, 36 tests, SAPI5 speech verified (10 Dec 2026)**; live reading not yet tested | SAPI5 + OneCore voices found: David, Zira, Mark |
| Windows 11 | ARM64 | Build script supports `-Arch ARM64` | Not yet tested | |
| Linux / CI Test Host | x86_64 | Python 3.11 `unittest` | **36/36 pass** | Headless simulation of event pipeline, speech, terminal, SQLite, workflows |

## 2. Application & Terminal Compatibility
| Application / Target | Version | Access Mechanism | Tested Workflows | Known Limitations / Workarounds |
| :--- | :--- | :--- | :--- | :--- |
| Microsoft Access | 2019 / 365 (x64) | UIA + MSAA + COM Field Metadata | Datasheets (`NULL`/`""`/`0`), SQL View, Custom Form Audit | Unlabeled custom VBA controls without COM metadata require database owner to add Accessible Name. |
| SQLite / psql CLI | 3.x / 16.x | ConPTY + `TerminalReviewBuffer` | Query execution, exact error line reporting | Verified in-memory via `sqlite3` in automated suite. |
| DBeaver / SSMS | 24.x / 20.x | UIA DataGrid + TextPattern | Structured grid navigation, SQL reading | Pending live Windows GUI verification. |
| PowerShell 7 / Windows Terminal / WSL | 7.4+ / 1.20+ | UIA TextPattern + OSC 133 + ConPTY | 1,200-line flood, error jump, unfinished command preservation | History beyond host scrollback reports exact start line. |
| VS Code Integrated Terminal & Editor | 1.90+ | Shell Integration + UIA | Diagnostic-to-source jump & return | Pending live Windows extension hook verification. |
| Chrome / Edge / Firefox | Current Stable | UIA / IA2 + `DocumentNavigator` | Browse/Focus modes, quick nav, virtualized tables | Pending live browser DOM stress test on Windows. |
| WhatsApp Desktop / Web | Current | UIA + Toast / App Integration | Active-chat reading while typing, missed review, coverage disclosure | If minimized with notifications off, discloses gap accurately. |
| Microsoft Excel (High Mag + Speech) | 365 | UIA + `MagnifierManager` | Pinned formula bar, View+Braille+Speech sync | Pending live Windows Magnification API DPI scaling test. |

## 3. Refreshable Braille Displays
| Model | Cells | Interface | Status |
| :--- | :--- | :--- | :--- |
| Freedom Scientific Focus 40 / 80 Blue | 40 / 80 | USB-HID / Bluetooth / BrlAPI | Protocol & cursor routing mapped; hardware test pending |
| HumanWare Brailliant BI 20X / 40X | 20 / 40 | USB-HID / Bluetooth / BrlAPI | Protocol & cursor routing mapped; hardware test pending |
| APH Mantis Q40 | 40 | USB-HID / BrlAPI | Protocol & cursor routing mapped; hardware test pending |
| Orbit Reader 20 / 40 | 20 / 40 | USB-HID / Serial | Protocol & cursor routing mapped; hardware test pending |
| HIMS BrailleSense 6 | 32 | USB-HID / Bluetooth | Protocol & cursor routing mapped; hardware test pending |
