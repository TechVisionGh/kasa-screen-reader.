# Filipika Workplace Pilot Scorecard (Section 9.1 Framework)

Adapted directly from **Section 9.1 (Table 2)** of *Accessibility of Workplace Software for Employees with Visual Impairment* (Benjamin Ofori Ofankor, 2026). Every task is evaluated by independent end-to-end completion (sign in, complete task, correct error, verify result) across blind speech, braille, and low-vision participants.

## 1. Section 9.1 Core Accessibility Checks (Pilot Baseline)

| \# | Section 9.1 Check | How Tested | Automated Sim Status | Live Windows Pilot Status | 
| ----- | ----- | ----- | ----- | ----- | 
| 1 | All interactive elements (buttons, links, form fields) correctly labelled and announced | Keyboard + screen reader full workflow | **Pass** (Custom form audit flags gaps) | Pending Windows Pilot | 
| 2 | No essential information conveyed by color or icon alone | Screen review for color/icon-only states | **Pass** (State flags + OCR disclosure) | Pending Windows Pilot | 
| 3 | Data tables and dashboards retain row/column structure | Cell-by-cell table navigation | **Pass** (Virtualized + Access datasheets) | Pending Windows Pilot | 
| 4 | Authentication and verification steps have a non-visual equivalent | Login, password reset, CAPTCHA with AT only | **Partial** (Blocks inaccessible MFA; reports gap) | Pending Windows Pilot | 
| 5 | Software updates tested with AT before wider roll-out | Change-management & regression suite | **Pass** (Automated CI regression suite) | Pending Employer Audit | 
| 6 | IT support staff can install and troubleshoot screen readers/magnifiers | Helpdesk readiness & Safe Mode recovery | **Pass** (Safe Mode + Inno Setup + User Guide) | Pending Employer Audit | 

## 2. Workplace Task Scorecard (Training Records)

| Workflow | App & Version | Windows Version | Task | Step Reached | Obstacle | Workaround | Sighted Help Needed? | Remedy Owner | Scorecard | 
| ----- | ----- | ----- | ----- | ----- | ----- | ----- | ----- | ----- | ----- | 
| **Telecom Paper Request** | Read Paper + CRM Sim (v0.5.0) | Win 11 23H2 (Target) | Capture handwritten request, rescan unclear digit, update subscriber | Step 4/4 (Simulated) | Glare / ambiguous digit `TEL-884?` | Tactile corner guide + regional rescan | No (Automated); Pending Camera Hardware | Kasa Engineering / Telecom IT | **Partial** (Awaiting USB camera pilot) | 
| **Core Banking** | CoreBanking Sim + Browser | Win 11 23H2 (Target) | Sign in, find customer, verify `GH₵ 450.00`, fix error, confirm | Step 5/5 (Simulated) | Validation error on branch code | Inline validation announcement + readback | No (Automated); Pending Bank UAT | Bank IT / Vendor | **Partial** (Awaiting live bank UAT) | 
| **MS Access & SQL** | Access 365 / SQLite 3 | Win 11 23H2 (Target) | Inspect `NULL` vs `""` vs `0`, fix SQL syntax error, audit custom form | Step 4/4 (SQLite verified) | Unlabeled custom VBA form control | COM metadata mapping where exposed | No for SQLite; Yes if VBA unlabeled | Database Owner | **Partial** (SQLite Pass; Access live pending) | 
| **PowerShell / VS Code** | PowerShell 7 / VS Code 1.90 | Win 11 23H2 (Target) | Enter punctuated command, flood 1,200 lines, review error, fix | Step 4/4 (Buffer verified) | Scrollback truncation beyond 500 lines | Bounded buffer + exact history start notice | No | Kasa Engineering | **Pass** (Automated); Pending ConPTY live | 
| **Excel High Mag + Speech** | Excel 365 + Magnifier | Win 11 23H2 (Target) | Edit cell at high zoom, pin formula bar, sync speech/braille/view | Sync verified | Viewport drift on large sheets | `Kasa+M` View+Braille+Speech sync + Pin | No | Kasa Engineering | **Partial** (Awaiting Windows Mag API) | 
| **WhatsApp & Word** | WhatsApp Desktop + Word | Win 11 23H2 (Target) | Switch to Word, receive 3 msgs/2 chats, alert + headset drop, recover | Step 5/5 (Simulated) | Headset disconnect mid-utterance | Auto-failover to speakers + missed queue | No | Kasa Engineering | **Pass** (Automated); Pending BT hardware | 
