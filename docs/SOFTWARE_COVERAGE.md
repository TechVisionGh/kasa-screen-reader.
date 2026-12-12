# Kasa Screen Reader — How Windows software is built, and how Kasa reads it

No screen reader supports "every program in the world" one by one. Windows programs expose their contents
through a small number of technologies. Kasa supports each technology, adds app-specific helpers where a
technology falls short, and uses OCR when a program exposes nothing. This table is the map.

Status words: **Built** = code in v0.10.0, unit-tested; **Verified** = confirmed on a real Windows PC;
**Gap** = not covered yet.

## 1. Families of software

| Family | Examples | How it is built | What Kasa uses | Status |
| :--- | :--- | :--- | :--- | :--- |
| Modern Windows apps (UWP / WinUI / XAML) | Settings, Calculator, Store, Mail, Photos | UI Automation natively | UIA focus, values, states, shortcut keys, notifications | Built |
| Classic Win32 dialogs and controls | File Explorer, Notepad, Control Panel, installers, message boxes | MSAA, bridged to UIA by Windows' proxies | UIA (proxied), dialog text read on open, access/shortcut keys | Built |
| WPF | Many line-of-business and banking desktop apps, Visual Studio parts | UIA natively | UIA | Built |
| Windows Forms (.NET) | Older in-house enterprise tools | MSAA + UIA (better from .NET 4.7.1/4.8) | UIA; shortcut keys exposed from .NET 4.7.2 | Built |
| Chromium browsers | Chrome, Edge, Brave, Opera | Native UIA by default from Chrome 138; MSAA/IA2 still supported | UIA browse mode, quick navigation, live regions | Built |
| Firefox | Firefox, Thunderbird | MSAA/IA2 (bridged to UIA) and growing native UIA | UIA browse mode | Built (slower over the bridge) |
| Electron / WebView2 apps | WhatsApp Desktop, Teams, Slack, Discord, Spotify, Outlook (new) | Chromium inside a desktop window | Browse mode like a web page; apps marked role="application" stay in focus mode; per-app memory | Built |
| VS Code, Cursor | Code editors on Electron | role="application", own screen-reader mode | No browse mode (as VS Code recommends); caret reading, typing echo; terminal via live regions | Built |
| Microsoft Office | Word, Excel, PowerPoint, Outlook classic | UIA + Office object model | UIA; Excel: header, value, address, "has formula" via Excel's object model; Kasa+Shift+F formula | Built |
| Microsoft Access | Tables, queries, forms, reports | UIA in datasheets; legacy/custom forms expose little | UIA cells with headers; Access object model gives field name, data source and record N of M for unlabelled controls | Built |
| Java desktop (Swing/AWT) | Oracle Forms clients, Java banking/telecom back-office, SAP GUI for Java, IntelliJ, Android Studio | Java Access Bridge, not UIA | Java Access Bridge client: name, role, states, text value | Built (needs `jabswitch -enable`) |
| Qt applications | VLC, OBS, KeePassXC, many engineering tools | UIA in Qt 6, MSAA in Qt 5 | UIA | Built |
| GTK, Delphi/VCL custom controls | Older engineering and accounting software | Often little or no MSAA | UIA where present; OCR (Kasa+O) otherwise | Partial |
| Flutter desktop | Newer cross-platform apps | Flutter semantics to UIA | UIA | Built |
| Classic console (ConHost) | Command Prompt, PowerShell 5.1 in its own window | UIA text pattern, "text changed" events only | Kasa compares visible text and speaks new lines; review with Kasa+Alt+Up/Down | Built |
| Windows Terminal | PowerShell 7, WSL, cmd tabs | UIA text pattern + UIA notifications for new output | Speaks notifications; review buffer | Built |
| Inaccessible terminals | PuTTY, Git Bash (mintty), MobaXterm, ConEmu | Draw text themselves; no accessible text | OCR review (Kasa+O) and automatic OCR reading of new text (Kasa+Shift+O) | Built |
| Mainframe 3270/5250 emulators | IBM Personal Communications, Rumba, Reflection | Emulator windows; programmable through EHLLAPI | OCR now; EHLLAPI reader planned | Partial / Gap |
| Remote desktop, Citrix, VMware | RDP, Citrix Workspace | Only pictures of the remote screen reach the PC | OCR; best: install Kasa inside the remote session | Partial |
| PDF | Adobe Reader, Edge PDF, Foxit | Tagged PDF through MSAA/UIA; scanned PDFs are images | UIA; scanned pages via OCR | Partial |
| Games and fully custom-drawn apps | Canvas apps, kiosks | Nothing exposed | OCR; AI screen recognition (Kasa+Shift+R) turns the picture into clickable buttons and fields | Partial |
| Any app with unlabelled controls | Employer-built forms, icon-only toolbars | Controls without names | AI or nearby-text label suggestion, approved labels remembered per app | Built |

## 2. What is spoken when you move with the arrow keys and shortcuts

| Control | Spoken (example) |
| :--- | :--- |
| Menu item | "Save menu item Control S" (access key letter and shortcut) |
| Menu bar | "File menu Alt F" |
| Tree item | "Documents tree item collapsed 2 of 5 level 3" |
| List item | "Report.docx list item selected 4 of 12" |
| Checkbox | "Remember me checkbox not checked" / "checked" |
| Combo box (collapsed, arrows change value) | new value is spoken as it changes |
| Slider, spin box, progress | value spoken on change |
| Table / grid / datasheet cell | column header, value, "row 3 column 2" (Excel: header, value, address, has formula) |
| Tab | "Payments tab 2 of 4 selected" |
| Dialog opening | window title, the dialog's message text, then the focused button |
| Unknown custom control | the program's own role word (e.g. "folder", "message") and status ("3 unread") |
| Typing | each character, each word, Backspace says the deleted letter; passwords silent |
| Caret in text | Left/Right character, Ctrl+Left/Right word, Up/Down line |

## 3. Events Kasa listens to

| Event | Used for |
| :--- | :--- |
| Focus changed | instant announcement (plus a 50 ms safety poll) |
| UIA Notification | app announcements: "Saved", calculator results, Windows Terminal output |
| Live region changed | chat messages, form errors and status in web apps |
| Value polling on focused control | combo boxes and sliders that change without moving focus |
| Visible-text comparison | classic console output |
| OCR comparison | output of inaccessible programs (Kasa+Shift+O) |

## 4. Known gaps and planned work
- EHLLAPI reader for 3270/5250 emulators (exact field-by-field mainframe access).
- Word and Outlook object-model helpers (spelling errors, tracked changes, message headers).
- Full table navigation commands (Ctrl+Alt+arrows) in browse mode.
- Braille display drivers and the magnifier (designed, not yet connected).
- Running Kasa with uiAccess (signed build in Program Files) to read admin windows and UAC prompts.

## 5. Sources
- Chromium native UI Automation default from Chrome 138: https://developer.chrome.com/blog/windows-uia-support-update
- Windows Terminal UIA notifications and ConHost text-changed events: https://github.com/microsoft/terminal (spec #13666)
- VS Code recommends focus mode for NVDA: https://code.visualstudio.com/docs/editor/accessibility
- UIA AcceleratorKey and AccessKey (shortcut keys in .NET 4.7.2+): https://learn.microsoft.com/en-us/accessibility-tools-docs/items/winforms/menuitem_acceleratorkey
- UIA notification events (Windows 10 1709+): https://learn.microsoft.com/en-us/windows/win32/api/uiautomationclient/nn-uiautomationclient-iuiautomationnotificationeventhandler
- Java Access Bridge API: https://docs.oracle.com/en/java/javase/24/access/java-access-bridge-api.html
- Access table and form accessibility, and the limits of legacy forms: https://techcommunity.microsoft.com/blog/accessblog/accessibility-updates-in-access/75244 and https://support.microsoft.com/en-au/office/troubleshoot-voice-access-issues-with-microsoft-access-form-fields-9de0b2a4-c500-496a-99c5-7a846c63c317
- Windows OCR from Windows PowerShell 5.1: https://learn.microsoft.com/windows/powertoys/text-extractor
- mintty bypasses the Windows console: https://groups.google.com/g/git-for-windows/c/jgru0i0cDss
- EHLLAPI for 3270 emulators: https://www.ibm.com/support/knowledgecenter/en/SSEQ5Y_6.0.0/com.ibm.pcomm.doc/books/html/emulator_programming07.htm
