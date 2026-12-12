# Kasa Screen Reader: update the source, build, then INSTALL OVER the existing Kasa (no second copy).
# Run:  powershell -NoProfile -ExecutionPolicy Bypass -File "%USERPROFILE%\Documents\kasa-rebuild.ps1"
$ErrorActionPreference = "Stop"
$docs = Split-Path -Parent $MyInvocation.MyCommand.Path
Start-Transcript -Path (Join-Path $docs "kasa-build-log.txt") -Force | Out-Null
$ok = $false
try {
    Get-Process KasaScreenReader, KasaConsole, FilipikaAccess, FilipikaAccessConsole -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep -Milliseconds 500
    $app = Join-Path $docs "KasaScreenReader"          # build folder (source + Python tools)
    $old = Join-Path $docs "FilipikaAccess"
    if (-not (Test-Path $app) -and (Test-Path $old)) { Rename-Item $old "KasaScreenReader" }
    if (-not (Test-Path $app)) { New-Item -ItemType Directory $app | Out-Null }
    $tmp = Join-Path $env:TEMP "kasa-src"
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Expand-Archive (Join-Path $docs "KasaScreenReader-src.zip") -DestinationPath $tmp -Force
    foreach ($d in "src", "tests", "docs", "scripts", "installer", "packaging", "build", "dist") {
        if (Test-Path (Join-Path $app $d)) { Remove-Item (Join-Path $app $d) -Recurse -Force }
    }
    Get-ChildItem $app -Filter "*.spec" | Remove-Item -Force
    Copy-Item (Join-Path $tmp "KasaScreenReader\*") $app -Recurse -Force
    Remove-Item $tmp -Recurse -Force
    Set-Location $app
    $venvPy = Join-Path $app ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) { $py = $venvPy } else {
        $py = (& py -3 -c "import sys; print(sys.executable)" 2>$null)
        if (-not $py) { $py = "python" }
    }
    & powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\build_windows.ps1" -Arch x64 -Python $py
    if ($LASTEXITCODE -ne 0) { throw "Build script failed (exit $LASTEXITCODE)." }

    # Install over the existing Kasa: same folder, old files replaced, settings kept (they live in AppData\Roaming).
    $setup = Get-ChildItem (Join-Path $app "dist") -Filter "KasaSetup-*-x64.exe" | Select-Object -First 1
    if (-not $setup) { throw "The installer was not built." }
    Write-Host "== Installing $($setup.Name) over the existing Kasa"
    $p = Start-Process $setup.FullName -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/TASKS="desktopicon"' -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "Installer failed (exit $($p.ExitCode))." }
    $installed = Join-Path $env:LOCALAPPDATA "KasaScreenReader"
    Write-Host "== Installed to $installed (desktop shortcut: Kasa Screen Reader, Ctrl+Alt+K)"

    # Keep ONE copy of the installer in Documents for sharing; remove older copies and build leftovers.
    Copy-Item $setup.FullName (Join-Path $docs "KasaSetup-latest.exe") -Force
    Get-ChildItem $docs -Filter "KasaSetup-*.exe" | Where-Object { $_.Name -ne "KasaSetup-latest.exe" } | Remove-Item -Force
    foreach ($junk in (Join-Path $app "build"), (Join-Path $app "dist\KasaScreenReader")) {
        if (Test-Path $junk) { Remove-Item $junk -Recurse -Force }   # the installed copy is the one you use
    }
    Get-ChildItem $docs -Directory -Filter "FilipikaAccess-old-*" | Remove-Item -Recurse -Force
    if (Test-Path (Join-Path $docs "FilipikaAccess-src.zip")) { Remove-Item (Join-Path $docs "FilipikaAccess-src.zip") -Force }
    Write-Host "== Installer copy: $docs\KasaSetup-latest.exe (older copies and build leftovers removed)"

    # Community Eloquence dictionaries (downloaded to Documents) -> Kasa's settings folder
    $dictSrc = Join-Path $docs "KasaScreenReader-dictionaries"
    $dictDst = Join-Path $env:APPDATA "KasaScreenReader\eloquence\community"
    if (Test-Path $dictSrc) {
        New-Item -ItemType Directory -Force $dictDst | Out-Null
        Copy-Item (Join-Path $dictSrc "*.dic") $dictDst -Force
        Write-Host "== Eloquence community dictionaries installed to $dictDst"
    }

    $console = Join-Path $installed "KasaConsole.exe"
    & $console --say "Kasa Screen Reader is updated. Press Control Alt K to start it."
    $ok = $true
    Write-Host "== ALL DONE"
} catch { Write-Host "== FAILED: $_"; Write-Host $_.ScriptStackTrace }
finally { Stop-Transcript | Out-Null }
if (-not $ok) { Read-Host "Rebuild failed. Press Enter to close" }
