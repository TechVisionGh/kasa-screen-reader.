# Writing a speech driver for Kasa

Kasa is open source (MIT licence). Anyone can add a speech engine without rebuilding Kasa.

## Where drivers go
Put one Python file per driver in:

    %APPDATA%\KasaScreenReader\drivers\

Kasa loads every `*.py` file there at start-up. Choose the driver with **Kasa+Ctrl+Left/Right** until you
hear "Synthesizer", then **Kasa+Ctrl+Up/Down**. If a driver fails, Kasa falls back to Windows voices and
keeps talking. Drivers run with Kasa's permissions: only install drivers you trust.

## The interface
```python
from kasa_sr.speech.backends import SpeechBackend

DRIVER_NAME = "myengine"          # shown in the synthesizer list

class Driver(SpeechBackend):
    name = "myengine"
    def __init__(self):            # no arguments; raise an exception if the engine is missing
        ...
    def speak(self, text, rate, pitch):   # rate and pitch are -10..10; must return quickly (async)
        ...
    def cancel(self): ...                 # stop immediately
    def is_speaking(self): return False   # True while audio is playing
    def set_volume(self, volume): ...     # 0..100 (optional)
    def list_voices(self): return []      # names for Kasa+Shift+V and the Voice setting (optional)
    def select_voice(self, hints): ...    # pick the first voice whose name contains a hint (optional)
    def pause(self): ...                  # optional
    def resume(self): ...                 # optional
    def close(self): ...                  # optional
```
All methods are called on Kasa's speech thread. A call that takes more than 2 seconds is treated as a
hang: Kasa restarts speech on the next driver.

## 32-bit engines
Kasa is 64-bit. A 32-bit engine DLL (for example ECI.DLL for Eloquence/IBMTTS) cannot be loaded directly;
run it in a 32-bit helper process and talk to it over a pipe. `kasa_sr/speech/eloquence.py` is a complete
example that uses the 32-bit Windows PowerShell already present on 64-bit Windows.

## Engines that already work without a driver
Any engine that installs itself as a SAPI5 voice appears under Windows voices: RHVoice, eSpeak NG,
Code Factory Eloquence for SAPI, and Microsoft natural voices via NaturalVoiceSAPIAdapter.
