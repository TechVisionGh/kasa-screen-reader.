# Kasa Screen Reader — Keyboard Reference & User Guide (v0.6.0)

## 1. Starting and stopping
- **Start: Ctrl+Alt+K** from anywhere (desktop and Start menu shortcut). You hear "Kasa running".
- **Stop speech: Control.** Pause/resume: tap Shift.
- **Exit Kasa: Kasa+Q.**

- Or run **KasaScreenReader.exe** (Start menu after installing, or `Documents\KasaScreenReader\dist\KasaScreenReader\`).
  You will hear "Kasa Screen Reader running".
- Exit: **Kasa+Q**.
- If it ever stops talking: press **Kasa+Alt+R** (reset speech). If that fails, start **Kasa Screen Reader (Safe Mode)**.
- Only one copy runs at a time.

**Using it on a PC that also has NVDA or JAWS:** both use CapsLock/Insert. Quit the other screen reader first
(NVDA: NVDA+Q), run Kasa, exit with Kasa+Q, then restart NVDA with **Ctrl+Alt+N**.

## 2. The Kasa key
**CapsLock** or **Insert** (either one). Hold it and press another key.
- Press CapsLock twice quickly to turn real Caps Lock on or off. Press Insert twice quickly to send a real Insert.
- Change the key in `%APPDATA%\KasaScreenReader\settings.json` (`"kasa_keys": "insert"` or `"capslock"`).

## 3. Voices, speed, pitch and volume
**Voice settings ring** (like NVDA's synth settings ring):
- **Kasa+Ctrl+Right / Left**: choose a setting: Synthesizer, Voice, Rate, Pitch, Volume, Punctuation.
- **Kasa+Ctrl+Up / Down**: change it.
- Quick keys: **Kasa+PageUp/PageDown** speed, **Kasa+P** punctuation.
Your choices are saved when Kasa exits.

**Synthesizers:**
- **Windows voices** (SAPI5 and OneCore): David, Zira, Mark, plus any you add in Settings > Time & language >
  Speech > Add voices, and any SAPI5 engine you install (RHVoice, eSpeak NG, Eloquence for SAPI,
  natural voices via NaturalVoiceSAPIAdapter).
- **Eloquence**: uses the ECI.DLL from your IBMTTS / Eloquence add-on for NVDA. Kasa finds it
  automatically in `%APPDATA%\nvda\addons`. Voices: Reed, Shelley, Bobby, Rocko, Glen, Sandy, Grandma,
  Grandpa. Language: US English (`"eloquence_language": 65537` in settings for British English).
  Kasa does not include Eloquence; you need your own licensed copy.
- **Plug-ins**: see WRITING_SPEECH_DRIVERS.md.

**Pronunciation:**
- **Kasa+Shift+D** opens your pronunciation dictionary in Notepad. Save it and Kasa reloads it within a
  few seconds ("Dictionary reloaded").
  - With Eloquence it opens `kasa-main.dic`: one entry per line, `word<TAB>how to say it`. The replacement
    can be a respelling (`Kwame<TAB>Kwahmee`) or IBM phonetic code (``Kofi<TAB>`[.1ko.0fi]``).
  - With Windows voices it opens `speech-dictionary.txt`: `word = how to say it`.
- Eloquence loads, in order (later wins): community dictionaries in
  `%APPDATA%\KasaScreenReader\eloquence\community` (AltIBMTTSDictionaries `enumain.dic`, `enuroot.dic`),
  Kasa's built-in Ghanaian names, places, Twi words and Ghana acronyms, then your `kasa-main.dic`.
  Kasa's Ghanaian entries are first drafts: correct any that sound wrong in your own file.
- Announcements are joined with spaces instead of commas, so voices do not pause between name, role and state.
- Emoji and symbols are spoken by name; rows of dashes or equals signs are skipped; long numbers such as
  account numbers are read in groups of digits.
- Single capital letters are spoken at a higher pitch.
- If Eloquence crashes on a word, Kasa restarts it straight away and carries on.

**Named slots (Windows voices):** **Kasa+V** cycles ten named slots, five male and five female; slots
whose Windows voice is not installed are skipped. Kwame (David), Kofi (George, UK), Kojo (Sean, Ireland),
Yaw (Ravi, India), Mensah (Mark), Abena (Zira), Ama (Hazel, UK), Akua (Susan, UK), Efua (Catherine,
Australia), Adwoa (Heera, India).

Recorded audio clips cannot be used as screen reader voices: a screen reader must say new text every
moment, which needs a speech engine.

## 3a. Browse mode (web pages, Facebook, WhatsApp Desktop, X, LinkedIn, Gmail...)
In Chrome, Edge, Firefox and apps built on web technology, Kasa starts in **browse mode**: the arrow
keys and letters move Kasa's reading cursor and **never reach the page**, so edit boxes don't take your
typing and drop-downs don't open while you read.

| Keys (browse mode) | What it does |
| :--- | :--- |
| Down / Up | Next / previous line or item |
| Left / Right | Previous / next character of the current item |
| Page Down / Page Up | 10 items forward / back |
| Ctrl+Home / Ctrl+End | Top / bottom of the page |
| H, 1 to 6 | Next heading, heading of that level |
| K / B / E / F | Next link / button / edit field / any form field |
| C / X / R | Next combo box / checkbox / radio button |
| L / I / G / T / D | Next list / list item / graphic / table / landmark |
| Shift + any of these letters | Previous one |
| Enter or Space | Links and buttons: press. Checkboxes: tick. **Edit boxes and combo boxes: start focus mode** |
| Kasa+Space | Switch between browse mode and focus mode yourself |
| Escape (in focus mode) | Back to browse mode |
| Tab / Shift+Tab | Move between links and fields as usual |

**Focus mode** sends keys to the page so you can type or choose. Kasa only enters it when **you** press
Enter (or Kasa+Space) on a field: landing on a field with the arrows or Tab just says "Press Enter to type".
When focus leaves the field, Kasa returns to browse mode by itself.
Prefer NVDA's behaviour (fields enter focus mode automatically)? Set `"auto_focus_mode": true` in
settings.json.

As you read down, Kasa scrolls the page with you, so social media feeds load more posts; Kasa adds them
and says "N more items".

Desktop programs (File Explorer, Word, Settings) don't use browse mode: there the arrow keys work as
Windows normally does.

## 3b. AI: using screens that programs don't describe
When a program doesn't label its buttons, draws text as pictures, or is a remote desktop, Kasa can look
at the screen the way a sighted colleague would.

| Keys | What it does |
| :--- | :--- |
| Kasa+Shift+R | **Screen recognition**: finds every button, field and piece of text in the window and gives you a list to arrow through; letters jump (B buttons, E fields); Enter clicks; Escape finishes. Positions are estimated. |
| Kasa+Shift+I | Describe the focused item, image or chart (or the window) |
| Kasa+Shift+A | Ask a question about the screen ("Where is Submit?", "What does this error mean?") |
| Kasa+Shift+L | Keep the label Kasa suggested for an unlabelled control (remembered for that app) |
| Kasa+Shift+C | Allow or stop **cloud** AI for the current app |
| Kasa+Shift+K | Enter a Claude or Gemini API key (stored in Windows Credential Manager) |

When focus lands on a button or field with no name, Kasa suggests one ("Possibly Send"); press
Kasa+Shift+L to keep it.

**Where the AI runs (privacy):**
1. **Cloud** (Claude or Gemini) only for apps you allow with Kasa+Shift+C. Password fields and private mode
   are never sent. At work, only allow cloud AI where your employer permits it: screenshots can contain
   customer data.
2. **On this PC** with a local vision model through Ollama: install Ollama from ollama.com, then run
   `ollama pull gemma3` (smaller PCs) or `ollama pull qwen2.5vl` (8 GB+ of RAM). Nothing leaves the PC.
3. **With no model**, Kasa uses Windows OCR text: descriptions become "text on screen", recognition becomes
   OCR review, label suggestions use the nearest text.

Screenshots are never saved; they exist only for the moment of the request.

## 4. Commands that work in the live reader (verified building on Windows 11)
| Keys | What it does |
| :--- | :--- |
| Control | Stop speech |
| Shift (tap alone) | Pause / resume speech |
| Kasa+Tab | Where am I: app, window, dialog, control, position |
| Kasa+Up | Read the focused control again |
| Kasa+T | Read the window title |
| Kasa+Shift+T | Time, date and battery level |
| Kasa+W | What changed (window and dialog changes) |
| Kasa+Backspace | Last place you were |
| Kasa+R | Repeat last spoken |
| Kasa+Ctrl+R | Repeat what was interrupted |
| Kasa+Shift+Up / Down | Step back / forward through speech history |
| Kasa+PageUp / PageDown | Faster / slower, one step per press (0 to 100 percent) |
| Kasa+P | Punctuation level: none, some, most, all |
| Kasa+V | Next voice slot (only installed voices) |
| Kasa+Shift+V | Next voice of the current synthesizer |
| Kasa+Ctrl+Right / Left | Voice settings ring: choose setting |
| Kasa+Ctrl+Up / Down | Voice settings ring: change setting |
| Kasa+2 | Typing echo: characters on/off |
| Kasa+3 | Typing echo: words on/off |
| Kasa+Alt+R | Reset speech (restarts audio, keeps your place) |
| Kasa+4 | **Verify amount** in the focused field: in words, then character by character, with warnings for odd commas, two decimal points or leading zeros |
| Kasa+F12 | **Log a barrier** here (app, control, Windows version; no typed content) |
| Kasa+Shift+F12 | Log a barrier where you needed sighted help |
| Kasa+Shift+M | Private mode (no echo of protected input) |
| Kasa+1 | Keyboard help on/off: press any key to hear what it does |
| Kasa+F2 | Pass the next key straight to the application |
| Kasa+F1 | How to find commands |
| Kasa+O | OCR: read the whole window (arrows to read, Enter to click the text, Escape to finish) |
| Kasa+Shift+O | Keep reading new text in this window by OCR (PuTTY, Git Bash, mainframe, remote desktop) |
| Kasa+Shift+Space | Always start this app in the current mode (browse, focus, or no browse mode) |
| Kasa+Shift+F | Excel: read the current cell's formula |
| Kasa+Alt+Up / Down / End | Terminal: review previous / next / last output line |
| Kasa+Q | Exit |

**Typing:** each character is spoken as you type, and each word when you press Space or punctuation.
Backspace speaks the character you removed. In edit fields, Left/Right read the character at the cursor,
Ctrl+Left/Right the word, Up/Down the line. Nothing is spoken for password fields.

Focus changes are announced automatically from Windows UI Automation (name, role, value, checked/expanded/
required/disabled states, position in list, table row/column, headings, dialogs). Password fields are announced
as "Protected" and their contents are never spoken or logged.

## 5. Not available in the live reader yet
These are designed and unit-tested as models but not yet connected to Windows. The keys say
"not available in this build yet" rather than pretending: Read Paper camera
(Kasa+Shift+P), braille displays, magnifier and screen curtain (Kasa+M, Kasa+Alt+C),
WhatsApp review (Kasa+Shift+W/D), typed-character echo, terminal review, Microsoft Access integration.

## 6. Barrier log and the Section 9.1 scorecard
Every Kasa+F12 press is saved to `%APPDATA%\KasaScreenReader\barriers.csv`. To print the scorecard:
`KasaConsole.exe --export-scorecard`

## 7. Useful console commands
`KasaConsole.exe --diag` · `--list-voices` · `--say "text"` · `--verify-amount "GH₵ 1,250.50"` · `--safe-mode`

## 8. Files
Settings `%APPDATA%\KasaScreenReader\settings.json` · Error log (no screen content) `%APPDATA%\KasaScreenReader\kasa.log`

## 9. What works in which programs
See SOFTWARE_COVERAGE.md for every family of Windows software, how it is built, what Kasa uses for it
(UI Automation, Java Access Bridge, Excel/Access object models, OCR) and the known gaps.
Java programs: switch the Java Access Bridge on once with `jabswitch -enable` (in the Java bin folder).

## Starting Kasa (0.12)
Press Ctrl+Alt+K once. You hear a short rising chime at once, then "Loading Kasa Screen Reader, please wait",
then "Kasa ready" and where you are, for example "Desktop. Recycle Bin, list item". If starting left focus on
the taskbar, Kasa gives it back to your last window (or the desktop). Exiting plays a falling chime.
Turn the chime off with `"startup_sound": false` in settings.json.

## Automatic image descriptions (0.12)
When focus or the browse cursor reaches a picture with no useful label, Kasa adds one sentence such as
"Image may contain two people smiling at a table". No key is needed. Sources, in order: the page's own alt text
(Facebook's "May be an image of..." is kept), a local AI model (Ollama, nothing leaves the PC), cloud AI only in
apps you allowed with Kasa+Shift+C, and otherwise Windows OCR ("Image contains text: ..."). Passwords and
private mode are never sent. Turn it off with `"auto_describe_images": false`.

## WhatsApp (0.13, from the Chat Media Access add-on by Tech Vision GH)
Kasa reads the open WhatsApp chat by itself, with no key to press:
new messages ("Kofi: see you at 5"), messages you send ("You sent: on my way"), "Ama is typing",
"Kofi is recording audio", voice notes with sender and length, and stickers, photos, videos and GIFs by type.

| Keys | What it does |
|---|---|
| Escape in the message box | Go to the newest message; Up and Down arrows then read the conversation |
| Ctrl+W | Close the chat |
| Kasa+Shift+W | Inbox: messages received in this chat this session (arrows, Escape to finish) |
| Kasa+Alt+W | Read the newest received message |
| Kasa+Alt+H | Recent chat announcements from every chat |
| Kasa+Ctrl+W | Automatic chat announcements on or off |
| Kasa+Ctrl+Shift+W | Also read the open chat while another app is in front (off by default) |
| Kasa+Shift+I | Describe the focused photo or sticker |

Nothing is saved to disk and nothing is sent anywhere. Set WhatsApp to English for best results.

## PowerShell and other terminals (0.14.1)
In Windows Terminal (the Windows 11 default for PowerShell and Command Prompt) and in the classic console,
Kasa reads new output by itself as it appears. Up and Down arrows read the command the shell recalls.
Kasa+Alt+Up / Kasa+Alt+Down step through earlier output lines; Kasa+Alt+End reads the last line.
