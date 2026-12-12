; Kasa Screen Reader Accessible Windows Installer (Inno Setup 6)
; Supports per-user least-privilege install, Safe Mode shortcut, and clean rollback/uninstall.

#ifndef MyAppVersion
  #define MyAppVersion "0.15.0"
#endif
#ifndef MyArch
  #define MyArch "x64"
#endif

[Setup]
AppId={{8D6B4A2E-1B3C-4E7B-9E2A-4F6D1A2C3B4D}
AppName=Kasa Screen Reader
AppVersion={#MyAppVersion}
AppPublisher=Kasa Screen Reader contributors
AppPublisherURL=https://github.com/kasa-screen-reader
DefaultDirName={localappdata}\KasaScreenReader
DefaultGroupName=Kasa Screen Reader
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=KasaSetup-{#MyAppVersion}-{#MyArch}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
#if MyArch == "ARM64"
ArchitecturesAllowed=arm64
ArchitecturesInstallIn64BitMode=arm64
#else
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif
CloseApplications=yes
UninstallDisplayIcon={app}\KasaScreenReader.exe
; Updates install over the old version: same AppId and folder, no questions asked again, old files removed.
UsePreviousAppDir=yes
UsePreviousTasks=yes
DisableDirPage=auto
DisableProgramGroupPage=auto
DisableReadyPage=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &Desktop shortcut"; GroupDescription: "Additional icons:"
Name: "safemodeicon"; Description: "Create a &Safe Mode recovery shortcut"; GroupDescription: "Recovery:"

[InstallDelete]
; Remove the previous version's program libraries before copying the new ones, so nothing old piles up.
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\docs"

[Files]
Source: "..\dist\KasaScreenReader\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\Kasa Screen Reader"; Filename: "{app}\KasaScreenReader.exe"; HotKey: ctrl+alt+k; Comment: "Start Kasa (Ctrl+Alt+K)"
Name: "{group}\Kasa Screen Reader (Safe Mode)"; Filename: "{app}\KasaScreenReader.exe"; Parameters: "--safe-mode"
Name: "{group}\Keyboard Reference & User Guide"; Filename: "notepad.exe"; Parameters: """{app}\docs\USER_GUIDE_AND_KEYMAP.md"""
Name: "{autodesktop}\Kasa Screen Reader"; Filename: "{app}\KasaScreenReader.exe"; HotKey: ctrl+alt+k; Comment: "Start Kasa (Ctrl+Alt+K)"; Tasks: desktopicon

[Run]
Filename: "{app}\KasaScreenReader.exe"; Description: "Launch Kasa Screen Reader"; Flags: nowait postinstall skipifsilent
; Kasa+U updates run the installer silently with /LAUNCH: start the new Kasa afterwards.
Filename: "{app}\KasaScreenReader.exe"; Flags: nowait; Check: LaunchRequested

[Code]
function LaunchRequested(): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/LAUNCH') = 0 then
      Result := True;
end;

// Close a running Kasa before files are replaced (an update while Kasa is talking must still succeed).
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM KasaScreenReader.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM KasaConsole.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(400);
  Result := '';
end;
