"""Windows built-in OCR (Windows.Media.Ocr), offline, for programs that expose no accessible text:
PuTTY, Git Bash (mintty), 3270 mainframe emulators, remote desktop and Citrix windows, games,
images, and custom-drawn controls.

Windows OCR is a WinRT API. It is driven from Windows PowerShell 5.1 (PowerShell 7 cannot load
these WinRT types), kept running as a helper so each recognition takes a fraction of a second.
Screen content is captured and recognised locally; nothing leaves the PC.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

OCR_SCRIPT = r'''
$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [Text.Encoding]::UTF8
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type @"
using System; using System.Runtime.InteropServices;
public static class KasaDpi { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }
"@
[KasaDpi]::SetProcessDPIAware() | Out-Null
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($engine -eq $null) { [Console]::Out.WriteLine("ERR No OCR language is installed in Windows"); [Console]::Out.Flush(); exit 1 }
[Console]::Out.WriteLine("READY " + [Windows.Media.Ocr.OcrEngine]::MaxImageDimension + " " + $engine.RecognizerLanguage.LanguageTag)
[Console]::Out.Flush()
while ($true) {
    $line = [Console]::In.ReadLine()
    if ($line -eq $null -or $line -eq "Q") { break }
    try {
        $p = $line.Split([char]32, 7)  # at most 7 parts: a file path with spaces stays whole
        $x = [int]$p[1]; $y = [int]$p[2]; $w = [int]$p[3]; $h = [int]$p[4]
        $s = [double]::Parse($p[5], [Globalization.CultureInfo]::InvariantCulture)
        $bmp = New-Object System.Drawing.Bitmap $w, $h
        $g = [System.Drawing.Graphics]::FromImage($bmp); $g.CopyFromScreen($x, $y, 0, 0, $bmp.Size); $g.Dispose()
        if ($s -ne 1.0) {
            $sw = [int]($w * $s); $sh = [int]($h * $s)
            $big = New-Object System.Drawing.Bitmap $sw, $sh
            $g2 = [System.Drawing.Graphics]::FromImage($big)
            $g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
            $g2.DrawImage($bmp, 0, 0, $sw, $sh); $g2.Dispose(); $bmp.Dispose(); $bmp = $big
        }
        if ($p[0] -eq "P") {
            # Screenshot for AI: save a PNG and stop here (no OCR).
            $bmp.Save($p[6], [System.Drawing.Imaging.ImageFormat]::Png); $bmp.Dispose()
            [Console]::Out.WriteLine("SAVED")
            [Console]::Out.WriteLine("END"); [Console]::Out.Flush()
            continue
        }
        $ms = New-Object System.IO.MemoryStream
        $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Bmp); $bmp.Dispose(); $ms.Position = 0
        $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms)
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $sb = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($engine.RecognizeAsync($sb)) ([Windows.Media.Ocr.OcrResult])
        foreach ($l in $res.Lines) {
            $minx = 1e9; $miny = 1e9; $maxx = 0; $maxy = 0
            foreach ($wd in $l.Words) {
                $r = $wd.BoundingRect
                if ($r.X -lt $minx) { $minx = $r.X }; if ($r.Y -lt $miny) { $miny = $r.Y }
                if ($r.X + $r.Width -gt $maxx) { $maxx = $r.X + $r.Width }
                if ($r.Y + $r.Height -gt $maxy) { $maxy = $r.Y + $r.Height }
            }
            $ox = [int]($x + $minx / $s); $oy = [int]($y + $miny / $s)
            $ow = [int](($maxx - $minx) / $s); $oh = [int](($maxy - $miny) / $s)
            [Console]::Out.WriteLine("L`t$ox`t$oy`t$ow`t$oh`t" + $l.Text.Replace("`t", " "))
        }
    } catch {
        [Console]::Out.WriteLine("ERR " + $_.Exception.Message.Replace("`r", " ").Replace("`n", " "))
    }
    [Console]::Out.WriteLine("END")
    [Console]::Out.Flush()
}
'''


@dataclass
class OcrLine:
    text: str
    x: int
    y: int
    width: int
    height: int

    @property
    def center(self):
        return self.x + self.width // 2, self.y + self.height // 2


def choose_scale(width: int, height: int, max_dimension: int) -> float:
    """Enlarge small regions (better accuracy on terminal fonts); shrink anything over OCR's limit."""
    biggest = max(width, height, 1)
    return round(max(0.1, min(2.0, (max_dimension - 2) / biggest)), 3)


def parse_ocr_lines(lines: List[str]) -> List[OcrLine]:
    out: List[OcrLine] = []
    for raw in lines:
        parts = raw.split("\t", 5)
        if len(parts) == 6 and parts[0] == "L":
            try:
                out.append(OcrLine(parts[5].strip(), int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])))
            except ValueError:
                continue
    return out


class WindowsOcr:  # pragma: no cover - Windows only
    def __init__(self, cache_dir: Optional[Path] = None) -> None:
        if sys.platform != "win32":
            raise RuntimeError("Windows OCR needs Windows 10 or 11")
        if cache_dir is None:
            from ..core.settings import default_config_dir
            cache_dir = default_config_dir()
        cache_dir.mkdir(parents=True, exist_ok=True)
        script = cache_dir / "kasa_ocr_helper.ps1"
        if not script.exists() or script.read_text(encoding="utf-8-sig") != OCR_SCRIPT:
            script.write_text(OCR_SCRIPT, encoding="utf-8-sig")
        ps = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        self._lock = threading.Lock()
        self._lines: "queue.Queue[str]" = queue.Queue()
        self._proc = subprocess.Popen(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000,
        )
        threading.Thread(target=self._reader, name="kasa-ocr-reader", daemon=True).start()
        try:
            first = self._lines.get(timeout=25)
        except queue.Empty:
            self.close()
            raise RuntimeError("Windows OCR helper did not start")
        if not first.startswith("READY"):
            self.close()
            raise RuntimeError(first[4:] if first.startswith("ERR") else first)
        parts = first.split()
        self.max_dimension = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 2600
        self.language = parts[2] if len(parts) > 2 else ""

    def _reader(self) -> None:
        for raw in self._proc.stdout:
            self._lines.put(raw.decode("utf-8", "replace").rstrip("\r\n"))
        self._lines.put("ERR helper exited")

    def recognize(self, x: int, y: int, width: int, height: int, timeout: float = 20.0) -> List[OcrLine]:
        if width < 4 or height < 4:
            return []
        scale = choose_scale(width, height, self.max_dimension)
        with self._lock:
            self._proc.stdin.write(f"R {x} {y} {width} {height} {scale}\n".encode("utf-8"))
            self._proc.stdin.flush()
            got: List[str] = []
            error = None
            while True:
                line = self._lines.get(timeout=timeout)
                if line == "END":
                    break
                if line.startswith("ERR"):
                    error = line[4:]
                    if "exited" in line:
                        break
                else:
                    got.append(line)
        if error and not got:
            raise RuntimeError(error)
        return parse_ocr_lines(got)

    def capture_png(self, x: int, y: int, width: int, height: int, max_edge: int = 1568):
        """PNG bytes of a screen region, shrunk so the longest side is at most max_edge. Returns (png, scale)."""
        import tempfile
        scale = round(min(1.0, max_edge / max(width, height, 1)), 4)
        fd, path = tempfile.mkstemp(suffix=".png", prefix="kasa_")
        os.close(fd)
        try:
            with self._lock:
                self._proc.stdin.write(f"P {x} {y} {width} {height} {scale} {path}\n".encode("utf-8"))
                self._proc.stdin.flush()
                while True:
                    line = self._lines.get(timeout=20)
                    if line == "END":
                        break
                    if line.startswith("ERR"):
                        raise RuntimeError(line[4:])
            with open(path, "rb") as fh:
                return fh.read(), scale
        finally:
            try:
                os.remove(path)  # screenshots are never kept on disk
            except OSError:
                pass

    def close(self) -> None:
        try:
            self._proc.stdin.write(b"Q\n")
            self._proc.stdin.flush()
            self._proc.wait(timeout=2)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass


def foreground_window_rect():  # pragma: no cover - Windows only
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.WinDLL("user32")
    u32.GetForegroundWindow.restype = wintypes.HWND
    hwnd = u32.GetForegroundWindow()
    rect = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(rect))
    return hwnd, rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def click_at(x: int, y: int) -> None:  # pragma: no cover - Windows only
    import ctypes
    u32 = ctypes.WinDLL("user32")
    u32.SetCursorPos(int(x), int(y))
    u32.mouse_event(0x0002, 0, 0, 0, 0)  # left down
    u32.mouse_event(0x0004, 0, 0, 0, 0)  # left up
