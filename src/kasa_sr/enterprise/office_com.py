"""Excel and Microsoft Access helpers through each program's own object model (COM).

UI Automation in Excel and Access gives cell positions and values, but misses things a worker needs:
the cell address and whether it holds a formula in Excel; and in Access, a control's real field
name, its data source and the record number — essential on employer-built forms where controls
have no labels (Microsoft notes legacy and heavily customised Access forms don't fully expose UIA).
All calls are read-only and fail quietly: Kasa falls back to UI Automation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional


@dataclass
class OfficeInfo:
    prefix: str = ""   # spoken before the normal announcement
    suffix: str = ""   # spoken after it
    replace_name: Optional[str] = None  # better name for an unlabelled control


def _get_active(progid: str) -> Any:  # pragma: no cover - Windows only
    import win32com.client  # type: ignore
    return win32com.client.GetActiveObject(progid)


def excel_info(get_app: Callable[[], Any] = lambda: _get_active("Excel.Application"),
               header_row: Optional[int] = 1) -> Optional[OfficeInfo]:
    try:
        app = get_app()
        cell = app.ActiveCell
        if cell is None:
            return None
        address = str(cell.Address(False, False))
        text = str(cell.Text or "")
        info = OfficeInfo()
        parts = []
        if header_row and cell.Row > header_row:
            header = str(app.ActiveSheet.Cells(header_row, cell.Column).Text or "").strip()
            if header:
                parts.append(header)
        parts.append(text if text else "blank")
        parts.append(address)
        if cell.HasFormula:
            parts.append("has formula")
        if cell.Comment is not None:
            parts.append("has note")
        info.replace_name = " ".join(parts)
        return info
    except Exception:
        return None


def excel_formula(get_app: Callable[[], Any] = lambda: _get_active("Excel.Application")) -> str:
    try:
        cell = get_app().ActiveCell
        return f"{cell.Address(False, False)} formula {cell.Formula}" if cell.HasFormula else "No formula."
    except Exception:
        return "Excel did not answer."


class AccessTracker:
    """Remembers the last form and record so 'record 4 of 120' is only said when it changes."""

    def __init__(self, get_app: Callable[[], Any] = lambda: _get_active("Access.Application")) -> None:
        self.get_app = get_app
        self._last_record = None

    def info(self, current_name: str = "") -> Optional[OfficeInfo]:
        try:
            app = self.get_app()
        except Exception:
            return None
        out = OfficeInfo()
        try:
            ctl = app.Screen.ActiveControl
        except Exception:
            ctl = None
        if ctl is not None and not current_name.strip():
            label = ""
            try:
                label = str(ctl.Controls(0).Caption or "")  # attached label
            except Exception:
                pass
            source = ""
            try:
                source = str(ctl.ControlSource or "")
            except Exception:
                pass
            name = ""
            try:
                name = str(ctl.Name or "")
            except Exception:
                pass
            best = label or source or name
            if best:
                out.replace_name = best + (f" (field {source})" if source and source != best else "")
        try:
            form = app.Screen.ActiveForm
            record = int(form.CurrentRecord)
            try:
                total = int(form.RecordsetClone.RecordCount)
            except Exception:
                total = 0
            key = (str(form.Name), record)
            if key != self._last_record:
                self._last_record = key
                out.suffix = f"record {record}" + (f" of {total}" if total else "")
        except Exception:
            pass
        return out if (out.replace_name or out.suffix) else None
