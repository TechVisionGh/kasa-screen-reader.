import sqlite3
import unittest

from kasa_sr.core.models import AccessibleNode, Role, SemanticOrigin
from kasa_sr.core.security import SecurityManager
from kasa_sr.enterprise.access_db import AccessDatabaseNavigator, AccessFieldMeta
from kasa_sr.enterprise.terminal_ide import BlockKind, DiagnosticItem, TerminalReviewBuffer, VSCodeIDEIntegration


class TestTerminalAndAccess(unittest.TestCase):
    def test_terminal_flood_error_review_and_unfinished_command_preservation(self) -> None:
        sec = SecurityManager()
        term = TerminalReviewBuffer(sec, max_logical_lines=500, terminal_width=40)

        # Unfinished command with punctuation
        term.set_input_state('python3 -c "print(1/0)" --verbose', caret_pos=18)
        # Run and flood 1,200 lines so history truncates cleanly
        term.append_output_lines([f"PS C:\\work> python3 -c \"print(1/0)\""], verified_exit_code=1)
        term.append_output_lines(["ZeroDivisionError: division by zero"])
        flood = [f"log line {i}" for i in range(1200)]
        term.append_output_lines(flood)

        self.assertEqual(len(term.logical_lines), 500)
        self.assertIn("Partial host history", term.history_coverage_notice())
        err_blk = term.navigate_block(BlockKind.ERROR)
        self.assertIsNotNone(err_blk)
        self.assertIn("ZeroDivisionError", err_blk.logical_lines[0])

        # Return to exact input position without disturbing unfinished command
        buf, caret = term.return_to_input()
        self.assertEqual(buf, 'python3 -c "print(1/0)" --verbose')
        self.assertEqual(caret, 18)

        # Password prompt suppressed
        self.assertEqual(term.set_input_state("MySecret123!", 12, is_password_prompt=True), "[Protected input suppressed]")

    def test_vscode_diagnostic_jump_and_return(self) -> None:
        ide = VSCodeIDEIntegration()
        ide.active_file = "main.py"
        ide.cursor_line = 10
        ide.cursor_column = 4
        ide.diagnostics.append(DiagnosticItem("db.py", 42, 9, "error", "Undefined variable 'conn'"))
        msg = ide.jump_to_diagnostic(0)
        self.assertIn("line 42, column 9", msg)
        self.assertEqual(ide.return_from_diagnostic(), ("main.py", 10, 4))

    def test_access_null_empty_zero_and_real_sqlite_query(self) -> None:
        nav = AccessDatabaseNavigator()
        cols = [
            AccessFieldMeta("ID", "AutoNumber", required=True),
            AccessFieldMeta("MiddleName", "Short Text"),
            AccessFieldMeta("Balance", "Currency"),
        ]
        nav.load_datasheet(cols, [[1, None, 0], [2, "", 150.25]])

        self.assertIn("NULL", nav.move_cell(0, 1))
        self.assertIn("0 (numeric zero)", nav.move_cell(0, 1))
        self.assertIn("empty string", nav.move_cell(1, -1))

        # Real SQLite execution + SQL error reporting
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE subscribers (id INTEGER PRIMARY KEY, phone TEXT, balance REAL)")
        conn.execute("INSERT INTO subscribers VALUES (1, '+233241234567', 0.0)")
        ok, msg = nav.execute_sqlite_query(conn, "SELECT id, phone, balance FROM subscribers")
        self.assertTrue(ok)
        self.assertIn("1 rows", msg)

        ok_err, err_msg = nav.execute_sqlite_query(conn, "SELEC * FROM subscribers")
        self.assertFalse(ok_err)
        self.assertIn("SQL Error at line 1", err_msg)

        # Custom Access form audit
        issues = nav.audit_custom_access_form([
            AccessibleNode("txt_custom_1", "", Role.EDIT, origin=SemanticOrigin.UIA),
            AccessibleNode("txt_custom_2", "", Role.EDIT, origin=SemanticOrigin.VENDOR_INTEGRATION),
        ])
        self.assertEqual(len(issues), 2)
        self.assertTrue(issues[0].requires_database_owner_fix)
        self.assertFalse(issues[1].requires_database_owner_fix)


if __name__ == "__main__":
    unittest.main()
