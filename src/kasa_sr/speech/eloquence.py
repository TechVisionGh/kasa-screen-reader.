"""Eloquence / IBM ViaVoice TTS (ECI) speech driver.

ECI.DLL is a 32-bit library and Kasa is a 64-bit program, so the DLL cannot be loaded
in-process. Kasa starts a small 32-bit helper using the 32-bit Windows PowerShell that ships
with every 64-bit Windows (SysWOW64). The helper loads ECI.DLL, speaks straight to the default
audio device, and takes one-line commands on stdin. Nothing extra has to be installed.

Kasa does not include Eloquence or any ECI files. It uses a copy the user already has, for
example the one installed by the IBMTTS add-on for NVDA. Eloquence is commercial software:
the user is responsible for holding a licence for it.
"""

from __future__ import annotations

import glob
import os
import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import List, Optional, Sequence

from .backends import SpeechBackend

ELOQUENCE_VOICES = ["Reed", "Shelley", "Bobby", "Rocko", "Glen", "Sandy", "Grandma", "Grandpa"]
DIALECTS = {65536: "US English", 65537: "British English", 131072: "Castilian Spanish",
            131073: "Latin American Spanish", 196608: "French", 196609: "French Canadian",
            262144: "German", 327680: "Italian", 458752: "Brazilian Portuguese", 589824: "Finnish"}


def find_eci_dll(explicit: Optional[str] = None) -> Optional[str]:
    """ECI.DLL from settings, or from an NVDA add-on (IBMTTS / Eloquence) of the current user."""
    if explicit and os.path.isfile(explicit):
        return explicit
    appdata = os.environ.get("APPDATA", "")
    patterns = [os.path.join(appdata, "nvda", "addons", "*", "synthDrivers", "**", "[eE][cC][iI].[dD][lL][lL]")]
    for pat in patterns:
        hits = sorted(glob.glob(pat, recursive=True))
        if hits:
            return hits[0]
    return None


def pe_machine(path: str) -> str:
    """'x86', 'x64', 'arm64' or 'unknown' from the PE header."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096)
        off = struct.unpack_from("<I", head, 0x3C)[0]
        machine = struct.unpack_from("<H", head, off + 4)[0]
        return {0x14C: "x86", 0x8664: "x64", 0xAA64: "arm64"}.get(machine, "unknown")
    except (OSError, struct.error):
        return "unknown"


def rate_to_eci_speed(rate: int) -> int:
    """Kasa rate -10..10 -> ECI speed 0..250 (0 = 50, the engine's normal speed)."""
    return max(0, min(250, round(50 * 5 ** (rate / 10.0))))


def pitch_to_eci_baseline(pitch: int, base: int = 65) -> int:
    return max(0, min(100, base + pitch * 3))


def sanitize_for_eci(text: str) -> str:
    """ECI treats backquote as the start of an inline annotation; keep text plain and on one line."""
    return text.replace("`", "'").replace("\r", " ").replace("\n", " ").replace("\t", " ")


HOST_SCRIPT = r'''
param([string]$Dll, [int]$Dialect, [string]$Cache)
$ErrorActionPreference = "Stop"
[Console]::InputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$src = @"
using System;
using System.Collections.Concurrent;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
public static class KasaEciHost {
    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibraryW(string p);
    [DllImport("kernel32", CharSet = CharSet.Unicode)] static extern bool SetDllDirectoryW(string p);
    [DllImport("eci.dll")] static extern IntPtr eciNewEx(int dialect);
    [DllImport("eci.dll")] static extern IntPtr eciNew();
    [DllImport("eci.dll")] static extern IntPtr eciDelete(IntPtr h);
    [DllImport("eci.dll")] static extern int eciAddText(IntPtr h, byte[] t);
    [DllImport("eci.dll")] static extern int eciSynthesize(IntPtr h);
    [DllImport("eci.dll")] static extern int eciStop(IntPtr h);
    [DllImport("eci.dll")] static extern int eciSpeaking(IntPtr h);
    [DllImport("eci.dll")] static extern int eciPause(IntPtr h, int on);
    [DllImport("eci.dll")] static extern int eciSetVoiceParam(IntPtr h, int voice, int param, int value);
    [DllImport("eci.dll")] static extern int eciGetVoiceParam(IntPtr h, int voice, int param);
    [DllImport("eci.dll")] static extern int eciCopyVoice(IntPtr h, int from, int to);
    [DllImport("eci.dll")] static extern IntPtr eciNewDict(IntPtr h);
    [DllImport("eci.dll")] static extern int eciLoadDict(IntPtr h, IntPtr d, int volume, byte[] path);
    [DllImport("eci.dll")] static extern int eciSetDict(IntPtr h, IntPtr d);
    static void Say(string s) { Console.Out.WriteLine(s); Console.Out.Flush(); }
    public static void Run(string dll, int dialect) {
        string dir = System.IO.Path.GetDirectoryName(dll);
        SetDllDirectoryW(dir);
        Environment.CurrentDirectory = dir;
        if (LoadLibraryW(dll) == IntPtr.Zero) { Say("ERR LoadLibrary failed " + Marshal.GetLastWin32Error()); return; }
        IntPtr h = eciNewEx(dialect);
        if (h == IntPtr.Zero) h = eciNew();
        if (h == IntPtr.Zero) { Say("ERR eciNew failed"); return; }
        Encoding ansi = Encoding.GetEncoding(1252, new EncoderReplacementFallback("?"), DecoderFallback.ReplacementFallback);
        var q = new BlockingCollection<string>();
        var reader = new Thread(() => { string l; while ((l = Console.In.ReadLine()) != null) q.Add(l); q.Add("Q"); });
        reader.IsBackground = true; reader.Start();
        Say("READY " + eciGetVoiceParam(h, 0, 2));
        bool speaking = false;
        while (true) {
            string cmd;
            if (q.TryTake(out cmd, speaking ? 10 : 100)) {
                int tab = cmd.IndexOf('\t');
                string op = tab < 0 ? cmd : cmd.Substring(0, tab);
                string arg = tab < 0 ? "" : cmd.Substring(tab + 1);
                if (op == "Q") break;
                if (op == "X") { eciStop(h); if (speaking) { speaking = false; Say("D"); } }
                else if (op == "S") {
                    eciStop(h);
                    byte[] b = ansi.GetBytes(arg + "\0");
                    eciAddText(h, b); eciSynthesize(h);
                    speaking = true; Say("B");
                }
                else if (op == "R") eciSetVoiceParam(h, 0, 6, int.Parse(arg));
                else if (op == "P") eciSetVoiceParam(h, 0, 2, int.Parse(arg));
                else if (op == "V") eciSetVoiceParam(h, 0, 7, int.Parse(arg));
                else if (op == "C") { eciCopyVoice(h, int.Parse(arg), 0); Say("BASE " + eciGetVoiceParam(h, 0, 2)); }
                else if (op == "U") eciPause(h, int.Parse(arg));
                else if (op == "DICT") {
                    // arg: main<TAB>root<TAB>abbr (empty = none); reply DICT <main> <root> <abbr> (0 = loaded)
                    string[] p = arg.Split('\t');
                    IntPtr d = eciNewDict(h);
                    string res = "DICT";
                    for (int i = 0; i < 3; i++) {
                        if (i < p.Length && p[i].Length > 0) res += " " + eciLoadDict(h, d, i, ansi.GetBytes(p[i] + "\0"));
                        else res += " -";
                    }
                    eciSetDict(h, d);
                    Say(res);
                }
            }
            if (speaking && eciSpeaking(h) == 0) { speaking = false; Say("D"); }
        }
        eciStop(h); eciDelete(h);
    }
}
"@
$asm = Join-Path $Cache "KasaEciHost32_v2.dll"
if (Test-Path $asm) { try { Add-Type -Path $asm } catch {} }
if (-not ("KasaEciHost" -as [type])) {
    try { Add-Type -TypeDefinition $src -OutputAssembly $asm } catch {}
    if (-not ("KasaEciHost" -as [type]) -and (Test-Path $asm)) { try { Add-Type -Path $asm } catch {} }
    if (-not ("KasaEciHost" -as [type])) { Add-Type -TypeDefinition $src }
}
[KasaEciHost]::Run($Dll, $Dialect)
'''


class EloquenceBackend(SpeechBackend):  # pragma: no cover - needs Windows + ECI.DLL
    name = "eloquence"

    def __init__(self, dll_path: Optional[str] = None, dialect: int = 65536, cache_dir: Optional[Path] = None) -> None:
        import sys
        if sys.platform != "win32":
            raise RuntimeError("Eloquence needs Windows")
        dll = find_eci_dll(dll_path)
        if not dll:
            raise RuntimeError("ECI.DLL not found. Install the IBMTTS/Eloquence add-on for NVDA or set eloquence_dll.")
        arch = pe_machine(dll)
        ps = os.path.join(os.environ.get("WINDIR", r"C:\Windows"),
                          "SysWOW64" if arch == "x86" else "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
        if not os.path.isfile(ps):
            raise RuntimeError(f"PowerShell for {arch} not found at {ps}")
        if cache_dir is None:
            from ..core.settings import default_config_dir
            cache_dir = default_config_dir()
        cache_dir.mkdir(parents=True, exist_ok=True)
        script = cache_dir / "kasa_eci_host.ps1"
        if not script.exists() or script.read_text(encoding="utf-8-sig") != HOST_SCRIPT:
            script.write_text(HOST_SCRIPT, encoding="utf-8-sig")
        self.dll = dll
        self.dialect = dialect
        self.cache_dir = cache_dir
        self._cmd = [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                     "-Dll", dll, "-Dialect", str(dialect), "-Cache", str(cache_dir)]
        self.dict_status = "not loaded"
        self.restarts = 0
        self._voice_index: Optional[int] = None
        self._volume: Optional[int] = None
        self._spawn()

    def _spawn(self) -> None:
        self._err_file = open(self.cache_dir / "eci_host_errors.txt", "ab")
        self._proc = subprocess.Popen(
            self._cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._err_file,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
        self._speaking = False
        self._ready = threading.Event()
        self._dict_reply = threading.Event()
        self._error: Optional[str] = None
        self._base_pitch = 65
        self._last = {"R": None, "P": None, "V": None}
        threading.Thread(target=self._read_loop, args=(self._proc,), name="kasa-eci-reader", daemon=True).start()
        if not self._ready.wait(20):
            self._kill()
            raise RuntimeError("Eloquence helper did not start in time")
        if self._error:
            self._kill()
            raise RuntimeError(self._error)
        self._load_dictionaries()
        if self._voice_index:
            self._send("C", str(self._voice_index))
        if self._volume is not None:
            self._param("V", self._volume)

    def _load_dictionaries(self) -> None:
        from .eloquence_dict import build_dictionaries
        try:
            paths = build_dictionaries(self.cache_dir / "eloquence", self.dialect, [Path(self.dll).parent])
        except Exception as exc:  # dictionaries are an improvement, never a reason to go silent
            self.dict_status = f"error building dictionaries: {exc}"
            return
        args = "\t".join(str(paths[k]) if paths[k] else "" for k in ("main", "root", "abbr"))
        self._dict_reply.clear()
        self._send("DICT", args)
        self._dict_reply.wait(5)

    def _kill(self) -> None:
        try:
            self._proc.kill()
        except Exception:
            pass

    def _ensure_alive(self) -> None:
        """Eloquence can crash on rare words; restart the helper instead of falling silent."""
        if self._proc.poll() is not None:
            self.restarts += 1
            self._spawn()

    def _read_loop(self, proc) -> None:
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("READY"):
                try:
                    self._base_pitch = int(line.split()[1])
                except (IndexError, ValueError):
                    pass
                self._ready.set()
            elif line.startswith("BASE"):
                try:
                    self._base_pitch = int(line.split()[1])
                except (IndexError, ValueError):
                    pass
            elif line == "B":
                self._speaking = True
            elif line == "D":
                self._speaking = False
            elif line.startswith("DICT"):
                self.dict_status = line
                self._dict_reply.set()
            elif line.startswith("ERR"):
                self._error = line[4:]
                self._ready.set()
        if proc is not self._proc:
            return
        self._speaking = False
        if not self._ready.is_set():
            self._error = self._error or "Eloquence helper exited"
            self._ready.set()

    def _send(self, op: str, arg: str = "") -> None:
        if self._proc.poll() is not None:
            raise RuntimeError("Eloquence helper is not running")
        self._proc.stdin.write((f"{op}\t{arg}\n" if arg != "" else f"{op}\n").encode("utf-8"))
        self._proc.stdin.flush()

    def _param(self, op: str, value: int) -> None:
        if self._last.get(op) != value:
            self._send(op, str(value))
            self._last[op] = value

    def speak(self, text: str, rate: int, pitch: int) -> None:
        self._ensure_alive()
        self._param("R", rate_to_eci_speed(rate))
        self._param("P", pitch_to_eci_baseline(pitch, self._base_pitch))
        try:
            self._send("S", sanitize_for_eci(text))
        except (OSError, RuntimeError):
            self.restarts += 1
            self._spawn()
            self._param("R", rate_to_eci_speed(rate))
            self._send("S", sanitize_for_eci(text))
        self._speaking = True

    def cancel(self) -> None:
        self._speaking = False
        if self._proc.poll() is None:
            self._send("X")

    def pause(self) -> None:
        self._send("U", "1")

    def resume(self) -> None:
        self._send("U", "0")

    def is_speaking(self) -> bool:
        return self._speaking

    def set_volume(self, volume: int) -> None:
        self._volume = max(0, min(100, int(volume)))
        self._param("V", self._volume)

    def list_voices(self) -> List[str]:
        return list(ELOQUENCE_VOICES)

    def select_voice(self, hints: Sequence[str]) -> Optional[str]:
        for hint in hints:
            for i, name in enumerate(ELOQUENCE_VOICES, start=1):
                if hint.lower() in name.lower():
                    self._voice_index = i
                    self._send("C", str(i))
                    self._last["P"] = None  # new voice has its own base pitch
                    time.sleep(0.05)
                    return name
        return None

    def close(self) -> None:
        try:
            self._send("Q")
        except Exception:
            pass
        try:
            self._proc.wait(timeout=2)
        except Exception:
            self._proc.kill()
