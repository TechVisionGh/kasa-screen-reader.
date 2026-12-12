"""Say the time and the battery level in one short sentence (Kasa+Shift+T)."""
from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Optional


@dataclass
class Battery:
    percent: Optional[int]  # None when Windows does not know
    on_power: Optional[bool]  # plugged in
    charging: bool = False
    has_battery: bool = True


def read_battery() -> Optional[Battery]:
    """The battery state from Windows, or None where it cannot be read."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        class SYSTEM_POWER_STATUS(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]

        st = SYSTEM_POWER_STATUS()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            return None
        flag = st.BatteryFlag
        return Battery(
            percent=None if st.BatteryLifePercent == 255 else int(st.BatteryLifePercent),
            on_power={0: False, 1: True}.get(st.ACLineStatus),
            charging=bool(flag != 255 and flag & 8),
            has_battery=not (flag != 255 and flag & 128),
        )
    except Exception:
        return None


def describe_time(now: datetime) -> str:
    hour = now.hour % 12 or 12
    part = "in the morning" if now.hour < 12 else "in the afternoon" if now.hour < 17 else (
        "in the evening" if now.hour < 21 else "at night")
    return f"{hour}:{now.minute:02d} {part}, {now.strftime('%A')} {now.day} {now.strftime('%B')}"


def describe_battery(b: Optional[Battery]) -> str:
    if b is None:
        return "Battery level not known."
    if not b.has_battery:
        return "No battery: running on mains power."
    level = f"Battery {b.percent} percent" if b.percent is not None else "Battery level not known"
    if b.charging:
        return level + ", charging."
    if b.on_power:
        return level + ", plugged in."
    if b.on_power is False:
        return level + ", on battery."
    return level + "."


def time_and_battery(now: Optional[datetime] = None, battery: Optional[Battery] = None,
                     read=read_battery) -> str:
    now = now or datetime.now()
    if battery is None:
        battery = read()
    return f"{describe_time(now)}. {describe_battery(battery)}"
