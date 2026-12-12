"""One-key accessibility barrier logger feeding the Section 9.1 Pass/Partial/Fail scorecard.

When a user hits a wall they press Kasa+F12 (or Kasa+Shift+F12 if they had to get
sighted help). The log captures *where* it happened — app, window, control role, Windows
version — but no typed content, and control names only when policy allows. Entries export
to CSV and to the Markdown scorecard used in pilots, so barriers become evidence an
employer or vendor can act on.
"""

from __future__ import annotations

import csv
import io
import platform
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from .models import AccessibleNode

SCORECARD_FIELDS = [
    "timestamp", "app", "app_version", "windows_version", "task", "step_reached", "obstacle",
    "workaround", "sighted_help_needed", "remedy_owner", "result",
]


@dataclass
class BarrierEntry:
    timestamp: str
    app: str
    app_version: str
    windows_version: str
    task: str
    step_reached: str
    obstacle: str
    workaround: str
    sighted_help_needed: str
    remedy_owner: str
    result: str  # Pass | Partial | Fail


class BarrierLog:
    def __init__(self, path: Optional[Path] = None, record_control_names: bool = True) -> None:
        self.path = path
        self.record_control_names = record_control_names
        self.entries: List[BarrierEntry] = []
        if path and path.exists():
            self._load()

    def _load(self) -> None:
        with self.path.open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                self.entries.append(BarrierEntry(**{k: row.get(k, "") for k in SCORECARD_FIELDS}))

    def log(
        self,
        node: Optional[AccessibleNode],
        sighted_help: bool,
        task: str = "",
        obstacle: str = "",
        app_version: str = "",
    ) -> BarrierEntry:
        if node is None:
            step = "No focused control (focus lost or not exposed)"
            app = ""
        else:
            label = node.name if (self.record_control_names and not node.is_protected) else "[name not recorded]"
            step = f"{node.role.value}: {label[:80]}" + (f" in dialog {node.dialog_title[:60]}" if node.dialog_title else "")
            app = node.app_name
        entry = BarrierEntry(
            timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            app=app,
            app_version=app_version,
            windows_version=f"{platform.system()} {platform.release()} ({platform.version()})",
            task=task,
            step_reached=step,
            obstacle=obstacle or ("Unlabelled or unreachable control" if node is not None and not node.name else ""),
            workaround="Sighted help" if sighted_help else "",
            sighted_help_needed="Yes" if sighted_help else "No",
            remedy_owner="",
            result="Fail" if sighted_help else "Partial",
        )
        self.entries.append(entry)
        self._append_to_file(entry)
        return entry

    def _append_to_file(self, entry: BarrierEntry) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        with self.path.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=SCORECARD_FIELDS)
            if new:
                w.writeheader()
            w.writerow(asdict(entry))

    def to_csv(self) -> str:
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=SCORECARD_FIELDS)
        w.writeheader()
        for e in self.entries:
            w.writerow(asdict(e))
        return buf.getvalue()

    def to_markdown_scorecard(self) -> str:
        head = ["Date", "App", "Version", "Windows", "Task", "Step reached", "Obstacle", "Workaround",
                "Sighted help", "Remedy owner", "Result"]
        lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        for e in self.entries:
            vals = [getattr(e, f.name).replace("|", "/") for f in fields(e)]
            vals[0] = vals[0][:10]
            lines.append("| " + " | ".join(vals) + " |")
        if not self.entries:
            lines.append("| " + " | ".join(["—"] * len(head)) + " |")
        return "\n".join(lines)

    def summary(self) -> str:
        n = len(self.entries)
        helped = sum(1 for e in self.entries if e.sighted_help_needed == "Yes")
        return f"{n} barrier(s) logged; {helped} needed sighted help."
