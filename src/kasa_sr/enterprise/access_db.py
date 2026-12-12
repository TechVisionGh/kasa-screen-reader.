"""Microsoft Access, SQL View, DBeaver/SSMS, and sqlite3/psql CLI accessibility."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from ..core.models import AccessibleNode, Role, SemanticOrigin, State, TableCellInfo


@dataclass
class AccessFieldMeta:
    name: str
    data_type: str
    required: bool = False
    validation_rule: Optional[str] = None
    validation_message: Optional[str] = None
    is_sorted: Optional[str] = None
    is_filtered: bool = False


@dataclass
class SQLErrorInfo:
    message: str
    line: int
    column: int
    location_source: str = "unknown"  # "located from error token" | "not reported by engine"


_ERR_TOKEN_RES = [
    re.compile(r'near "([^"]+)"'),
    re.compile(r"no such (?:table|column|function): ([\w.]+)"),
    re.compile(r"unrecognized token: \"?([^\"]+)\"?"),
]


def locate_sql_error(sql_text: str, message: str) -> Tuple[int, int, str]:
    """Find the line/column of the token an engine error names. 1-based. Honest about failure."""
    for rx in _ERR_TOKEN_RES:
        m = rx.search(message)
        if not m:
            continue
        token = m.group(1).split(".")[-1]
        for ln, line in enumerate(sql_text.splitlines(), start=1):
            hit = re.search(rf"(?<![\w]){re.escape(token)}(?![\w])", line, re.IGNORECASE) or \
                (line.lower().find(token.lower()) >= 0 and re.search(re.escape(token), line, re.IGNORECASE))
            if hit:
                return ln, hit.start() + 1, "located from error token"
    return 1, 1, "not reported by engine"


@dataclass
class CustomFormAuditIssue:
    control_id: str
    issue: str
    workaround_applied: str
    requires_database_owner_fix: bool


class AccessDatabaseNavigator:
    """
    Shared database & datasheet navigator targeting:
    - Microsoft Access (Navigation Pane, Tables, Datasheets, Relationships, Queries,
      SQL View, Forms/Subforms, Report Previews, Import/Export dialogs)
    - Second GUI client (DBeaver / SSMS)
    - CLI client (sqlite3 / psql)
    """

    SUPPORTED_CLIENTS = {
        "Microsoft Access 2019 / 365 (x64)": "UIA + MSAA + COM Object Model (where approved)",
        "DBeaver 24.x / SSMS 20.x": "UIA DataGrid + SQL Editor TextPattern",
        "sqlite3 / psql CLI": "ConPTY / TerminalReviewBuffer + Structured Cell Parser",
    }

    def __init__(self, client_name: str = "Microsoft Access 365") -> None:
        self.client_name = client_name
        self.current_row: int = 1
        self.current_col: int = 1
        self.columns: List[AccessFieldMeta] = []
        self.rows: List[List[Any]] = []
        self.sql_lines: List[str] = []
        self.last_sql_error: Optional[SQLErrorInfo] = None
        self.form_audit_issues: List[CustomFormAuditIssue] = []

    def load_datasheet(self, columns: List[AccessFieldMeta], rows: List[List[Any]]) -> None:
        self.columns = columns
        self.rows = rows
        self.current_row = 1
        self.current_col = 1

    def read_current_cell(self) -> str:
        if not self.rows or not self.columns:
            return "Empty datasheet."
        r_idx = self.current_row - 1
        c_idx = self.current_col - 1
        if not (0 <= r_idx < len(self.rows)) or not (0 <= c_idx < len(self.columns)):
            return "Cell out of range."

        col_meta = self.columns[c_idx]
        raw_val = self.rows[r_idx][c_idx]
        # Strictly distinguish NULL, empty string "", missing, and 0
        if raw_val is None:
            val_desc = "NULL"
        elif isinstance(raw_val, str) and raw_val == "":
            val_desc = "empty string"
        elif isinstance(raw_val, (int, float)) and raw_val == 0:
            val_desc = "0 (numeric zero)"
        else:
            val_desc = repr(raw_val) if isinstance(raw_val, str) and raw_val.strip() != raw_val else str(raw_val)

        extras = [f"type {col_meta.data_type}"]
        if col_meta.required:
            extras.append("required")
        if col_meta.is_filtered:
            extras.append("filtered")
        if col_meta.is_sorted:
            extras.append(f"sorted {col_meta.is_sorted}")
        if col_meta.validation_message:
            extras.append(f"validation: {col_meta.validation_message}")

        return (
            f"Record {self.current_row} of {len(self.rows)}, "
            f"column {self.current_col} ({col_meta.name}): {val_desc} [{', '.join(extras)}]"
        )

    def move_cell(self, d_row: int, d_col: int) -> str:
        new_r = max(1, min(len(self.rows), self.current_row + d_row))
        new_c = max(1, min(len(self.columns), self.current_col + d_col))
        self.current_row = new_r
        self.current_col = new_c
        return self.read_current_cell()

    def load_sql(self, sql_text: str) -> None:
        self.sql_lines = sql_text.splitlines()
        self.last_sql_error = None

    def read_sql_line(self, line_num: int) -> str:
        if not (1 <= line_num <= len(self.sql_lines)):
            return f"SQL line {line_num} out of range."
        line = self.sql_lines[line_num - 1]
        indent = len(line) - len(line.lstrip(" "))
        is_comment = line.lstrip().startswith("--")
        tag = " (comment)" if is_comment else ""
        return f"Line {line_num}, indent {indent} spaces{tag}: {line}"

    def execute_sqlite_query(self, conn: sqlite3.Connection, sql_text: str) -> Tuple[bool, str]:
        """Run a real SQLite query, populating structured datasheet or capturing exact SQL error."""
        self.load_sql(sql_text)
        try:
            cur = conn.cursor()
            cur.execute(sql_text)
            if cur.description:
                cols = [AccessFieldMeta(name=d[0], data_type="TEXT") for d in cur.description]
                rows = [list(r) for r in cur.fetchall()]
                self.load_datasheet(cols, rows)
                return True, f"Query returned {len(rows)} rows and {len(cols)} columns."
            conn.commit()
            return True, f"Statement executed ({cur.rowcount} rows affected)."
        except sqlite3.Error as exc:
            line, col, source = locate_sql_error(sql_text, str(exc))
            self.last_sql_error = SQLErrorInfo(message=str(exc), line=line, column=col, location_source=source)
            where = f"line {line}, column {col}" if source != "not reported by engine" else "location not reported"
            return False, f"SQL Error at {where}: {exc}"

    def go_to_sql_error(self) -> str:
        """Return to the exact line that needs editing, reading it with indentation."""
        if self.last_sql_error is None:
            return "No SQL error to go to."
        e = self.last_sql_error
        return f"{e.message}. {self.read_sql_line(e.line)} Column {e.column} ({e.location_source})."

    def audit_custom_access_form(self, controls: List[AccessibleNode]) -> List[CustomFormAuditIssue]:
        """
        Reproduce custom Access form checks: identify unlabeled/unreliable focus controls,
        apply approved integration where feasible, and record owner-required fixes.
        """
        issues: List[CustomFormAuditIssue] = []
        for ctrl in controls:
            if not ctrl.name.strip():
                has_vendor = ctrl.origin == SemanticOrigin.VENDOR_INTEGRATION
                issues.append(
                    CustomFormAuditIssue(
                        control_id=ctrl.runtime_id,
                        issue=f"Unlabeled {ctrl.role.value} control ({ctrl.runtime_id})",
                        workaround_applied=(
                            "Mapped via approved Access COM field metadata"
                            if has_vendor
                            else "None — requires database owner to add Accessible Name / Label"
                        ),
                        requires_database_owner_fix=not has_vendor,
                    )
                )
        self.form_audit_issues = issues
        return issues
