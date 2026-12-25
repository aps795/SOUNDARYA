"""Comprehensive tests for SOUNDARYA Local Device Agent, security modes, pairing, and planner."""

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from app.agent.actions import validate_action_request
from app.agent.agent_server import AgentRequestHandler
from app.agent.device_agent import LocalDeviceAgent, _hash_token
from app.agent.task_planner import is_emergency_stop_command, plan_compound_command
from app.core.security import ControlMode, SecurityManager
from app.database.db_engine import DatabaseEngine
from app.database.repositories import AuditLogRepository, PairedDeviceRepository


class TestDeviceAgentValidation(unittest.TestCase):
    def test_rejects_arbitrary_shell_action(self) -> None:
        ok, err, _ = validate_action_request("execute_shell", {"cmd": "rm -rf /"})
        self.assertFalse(ok)
        self.assertIn("not in the allowed", err or "")

    def test_rejects_path_traversal_filename(self) -> None:
        ok, err, _ = validate_action_request("create_file", {"filename": "../evil.py"})
        self.assertFalse(ok)
        self.assertIn("path separators", err or "")

    def test_rejects_dangerous_key_combo(self) -> None:
        ok, err, _ = validate_action_request("press_keys", {"keys": "ctrl+alt+delete"})
        self.assertFalse(ok)
        self.assertIn("blocked", err or "")

    def test_rejects_invalid_url_scheme(self) -> None:
        ok, err, _ = validate_action_request("open_url", {"url": "file:///etc/passwd"})
        self.assertFalse(ok)
        self.assertIn("http", err or "")

    def test_validates_volume_bounds(self) -> None:
        ok, _, params = validate_action_request("set_volume", {"level": 50})
        self.assertTrue(ok)
        self.assertEqual(params["level"], 50)
        bad, _, _ = validate_action_request("set_volume", {"level": 150})
        self.assertFalse(bad)


class TestTaskPlanner(unittest.TestCase):
    def test_vscode_calculator_desktop_plan(self) -> None:
        plan = plan_compound_command(
            "Hey SOUNDARYA, open Visual Studio Code, create a new Python file named main.py, "
            "write a calculator program, and save it on my Desktop."
        )
        self.assertIsNotNone(plan)
        assert plan is not None
        self.assertEqual(plan[0]["action"], "create_file")
        self.assertEqual(plan[0]["params"]["filename"], "main.py")
        self.assertEqual(plan[0]["params"]["location"], "Desktop")
        self.assertIn("def add(", plan[0]["params"]["content"])
        self.assertEqual(plan[1]["action"], "open_application")
        self.assertEqual(plan[1]["params"]["app_name"], "Visual Studio Code")

    def test_notepad_leave_application_plan(self) -> None:
        plan = plan_compound_command("Open Notepad and write a leave application.")
        assert plan is not None
        self.assertEqual(plan[0]["action"], "create_file")
        self.assertIn("Application for Leave", plan[0]["params"]["content"])
        self.assertEqual(plan[1]["params"]["app_name"], "Notepad")

    def test_excel_expense_sheet_plan(self) -> None:
        plan = plan_compound_command("Open Excel and create a monthly expense sheet.")
        assert plan is not None
        self.assertEqual(plan[0]["params"]["filename"], "monthly_expense_sheet.csv")
        self.assertIn("Category,Description,Budget,Actual", plan[0]["params"]["content"])

    def test_create_folder_plan(self) -> None:
        plan = plan_compound_command("Create a folder named My Projects on Desktop.")
        assert plan is not None
        self.assertEqual(plan[0]["action"], "create_folder")
        self.assertEqual(plan[0]["params"]["folder_name"], "My Projects")
        self.assertEqual(plan[0]["params"]["location"], "Desktop")

    def test_latest_pdf_plan(self) -> None:
        plan = plan_compound_command("Open my Downloads folder and find the latest PDF.")
        assert plan is not None
        self.assertEqual(plan[0]["action"], "find_latest_file")
        self.assertEqual(plan[0]["params"]["location"], "Downloads")
        self.assertEqual(plan[0]["params"]["extension"], ".pdf")

    def test_chrome_search_plan(self) -> None:
        plan = plan_compound_command("Open Chrome and search for Python tutorials.")
        assert plan is not None
        self.assertEqual(plan[0]["action"], "web_search")
        self.assertEqual(plan[0]["params"]["browser"], "Chrome")
        self.assertEqual(plan[0]["params"]["query"], "Python tutorials")

    def test_emergency_stop_detection(self) -> None:
        self.assertTrue(is_emergency_stop_command("SOUNDARYA STOP"))
        self.assertTrue(is_emergency_stop_command("emergency stop!"))
        self.assertFalse(is_emergency_stop_command("open chrome"))


class TestDeviceAgentExecutionAndSecurity(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()
        self.db_engine = DatabaseEngine(Path(self.tmp) / "test_agent.db")
        self.audit_repo = AuditLogRepository(self.db_engine)
        self.device_repo = PairedDeviceRepository(self.db_engine)
        self.security = SecurityManager(audit_repo=self.audit_repo)
        self.agent = LocalDeviceAgent(security=self.security, device_repo=self.device_repo)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_create_verify_and_protect_overwrite(self) -> None:
        res = self.agent.execute_action(
            "create_file",
            {"filename": "calc.py", "location": self.tmp, "content": "print(2 + 2)\n"},
        )
        self.assertTrue(res.success)
        self.assertTrue(res.data["verified"])
        target = Path(self.tmp) / "calc.py"
        self.assertTrue(target.exists())
        self.assertEqual(target.read_text(encoding="utf-8"), "print(2 + 2)\n")

        # Without overwrite confirmation, must refuse
        dup = self.agent.execute_action(
            "create_file",
            {"filename": "calc.py", "location": self.tmp, "content": "new", "overwrite": False},
        )
        self.assertFalse(dup.success)
        self.assertEqual(target.read_text(encoding="utf-8"), "print(2 + 2)\n")

        # Audit log persisted
        logs = self.audit_repo.list_recent(limit=10)
        self.assertGreaterEqual(len(logs), 2)

    def test_create_folder_and_find_latest(self) -> None:
        folder_res = self.agent.execute_action(
            "create_folder",
            {"folder_name": "My Projects", "location": self.tmp},
        )
        self.assertTrue(folder_res.success)
        self.assertTrue((Path(self.tmp) / "My Projects").is_dir())

        pdf = Path(self.tmp) / "latest.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        latest = self.agent.execute_action(
            "find_latest_file",
            {"location": self.tmp, "extension": "pdf", "open_result": False},
        )
        self.assertTrue(latest.success)
        self.assertEqual(latest.data["name"], "latest.pdf")

    def test_emergency_stop_halts_actions(self) -> None:
        self.security.trigger_emergency_stop()
        res = self.agent.execute_action("get_system_status", {})
        self.assertFalse(res.success)
        self.assertIn("Emergency STOP", res.message)

        self.security.reset_emergency_stop()
        res2 = self.agent.execute_action("get_system_status", {})
        self.assertTrue(res2.success)

    def test_safe_mode_requires_confirmation_for_typing(self) -> None:
        self.security.set_control_mode(ControlMode.SAFE)
        res = self.agent.execute_action("type_text", {"text": "hello"})
        self.assertFalse(res.success)
        self.assertIn("confirmation", res.message.lower())

    def test_secure_pairing_stores_only_token_hash(self) -> None:
        req = self.agent.request_pairing("phone-1", "Pixel 9")
        code = req["pairing_code"]

        bad_ok, bad_tok, _ = self.agent.approve_pairing("phone-1", "000000")
        self.assertFalse(bad_ok)
        self.assertIsNone(bad_tok)

        ok, token, _ = self.agent.approve_pairing("phone-1", code)
        self.assertTrue(ok)
        self.assertIsNotNone(token)
        assert token is not None

        # Raw token must NOT be stored anywhere in paired_devices
        devices = self.device_repo.list_devices()
        self.assertEqual(len(devices), 1)
        self.assertNotIn("token_hash", devices[0])
        self.assertEqual(self.agent.verify_bearer_token(token), "mobile:phone-1")

        # Revoke invalidates token
        self.device_repo.revoke_device("phone-1")
        self.assertIsNone(self.agent.verify_bearer_token(token))

        # Sanity check hash helper differs from plaintext
        self.assertNotEqual(_hash_token(token), token)

    def test_agent_http_auth_enforcement(self) -> None:
        class FakeSocket:
            def __init__(self, data: bytes) -> None:
                self._r = io.BytesIO(data)
                self._w = io.BytesIO()
            def makefile(self, mode: str, *a, **kw):
                return self._r if "r" in mode else self._w
            def sendall(self, b: bytes) -> None:
                self._w.write(b)

        class TestHandler(AgentRequestHandler):
            agent = self.agent

        # Health endpoint open
        s1 = FakeSocket(b"GET /agent/health HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n")
        TestHandler(s1, ("127.0.0.1", 50000), None)
        self.assertIn(b"200 OK", s1._w.getvalue())

        # Execute endpoint requires bearer auth
        s2 = FakeSocket(
            b"POST /agent/execute HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\nContent-Length: 32\r\n\r\n"
            b'{"action":"get_system_status"}'
        )
        TestHandler(s2, ("127.0.0.1", 50000), None)
        self.assertIn(b"401", s2._w.getvalue())

        # Remote IP cannot approve pairing
        s3 = FakeSocket(
            b"POST /agent/pair/approve HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            b"Content-Type: application/json\r\nContent-Length: 45\r\n\r\n"
            b'{"device_id":"x","pairing_code":"123456"}'
        )
        TestHandler(s3, ("192.168.1.50", 50000), None)
        self.assertIn(b"403", s3._w.getvalue())


if __name__ == "__main__":
    unittest.main()
