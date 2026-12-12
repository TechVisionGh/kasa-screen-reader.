<#
.SYNOPSIS
    Builds Kasa Screen Reader for Windows (x64 or ARM64): tests, two executables, optional installer.
.DESCRIPTION
    Requires Windows 10/11 and Python 3.10+ on PATH. Installs build dependencies into a local .venv.
    Produces:
      dist\KasaScreenReader\KasaScreenReader.exe          (windowed screen reader)
      dist\KasaScreenReader\KasaConsole.exe   (same program with a console, for --diag / --say)
      dist\KasaSetup-<version>.exe           (if Inno Setup 6 is installed)
#>
param(
    [ValidateSet("x64", "ARM64")]
    [string]$Arch = "x64",
    [string]$Version = "0.15.1",
    [switch]$SkipInstaller,
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
Write-Host "Building Kasa Screen Reader v$Version ($Arch) in $(Get-Location)"

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $Python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create virtual environment with $Python." }
}
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --upgrade pip --quiet
& $py -m pip install --quiet "comtypes>=1.4.0" "pywin32>=306" "pyinstaller>=6.0"
if ($LASTEXITCODE -ne 0) { throw "Dependency install failed." }

# Unit tests before packaging
$env:PYTHONPATH = "src"
& $py -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw "Unit tests failed; aborting Windows build." }

# Pre-generate the UI Automation COM wrapper so the frozen app does not need to write it at runtime
& $py -c "import comtypes.client as c; c.GetModule('UIAutomationCore.dll'); print('UIA typelib wrapper ready')"
if ($LASTEXITCODE -ne 0) { throw "Could not generate UI Automation wrapper." }

$common = @(
    "--noconfirm", "--clean",
    "--paths", "src",
    "--collect-submodules", "comtypes.gen",
    "--hidden-import", "win32com.client",
    "--hidden-import", "pythoncom",
    "--add-data", "docs;docs",
    "--add-data", "src\kasa_sr\speech\dictionaries;kasa_sr\speech\dictionaries"
)

& $py -m PyInstaller @common --windowed --name "KasaScreenReader" "packaging\kasa_launcher.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (windowed) failed." }
& $py -m PyInstaller @common --console --name "KasaConsole" --distpath "build\console-dist" "packaging\kasa_launcher.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller (console) failed." }
Copy-Item "build\console-dist\KasaConsole\KasaConsole.exe" "dist\KasaScreenReader\" -Force

$ExePath = "dist\KasaScreenReader\KasaScreenReader.exe"
$Hash = (Get-FileHash -Path $ExePath -Algorithm SHA256).Hash
"$Hash  KasaScreenReader.exe ($Arch v$Version)" | Out-File -FilePath "dist\KasaScreenReader.sha256" -Encoding utf8
Write-Host "Built $ExePath (SHA256: $Hash)"

# Smoke test the frozen build
& "dist\KasaScreenReader\KasaConsole.exe" --diag
if ($LASTEXITCODE -ne 0) { throw "Frozen build failed its --diag smoke test." }

if (-not $SkipInstaller) {
    $Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($Iscc) {
        & $Iscc /DMyAppVersion=$Version /DMyArch=$Arch "installer\kasa_sr.iss"
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed." }
    } else {
        Write-Warning "Inno Setup 6 not found; skipping installer. Install with: winget install JRSoftware.InnoSetup"
    }
}
Write-Host "BUILD OK"
