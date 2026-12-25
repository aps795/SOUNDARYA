"""Secure local HTTP API server for the SOUNDARYA Local Device Agent.

Binds strictly to 127.0.0.1 by default so the laptop is never exposed directly to the public internet.
"""

from __future__ import annotations
import json
import platform
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import urlparse

from app.agent.device_agent import LocalDeviceAgent, device_agent
from app.agent.task_planner import plan_compound_command
from app.core.config import config


class AgentRequestHandler(BaseHTTPRequestHandler):
    agent: LocalDeviceAgent = device_agent

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, payload: Any, status_code: int = 200) -> None:
        data = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "http://127.0.0.1")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def _extract_bearer(self) -> str:
        auth = self.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        return ""

    def _is_loopback_client(self) -> bool:
        client_ip = self.client_address[0] if self.client_address else ""
        return client_ip in ("127.0.0.1", "::1")

    def do_OPTIONS(self) -> None:
        self._send_json({"ok": True}, 200)

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        if path == "/agent/health":
            self._send_json({
                "status": "online",
                "os": f"{platform.system()} {platform.release()}",
                "control_mode": self.agent.security.control_mode.value,
                "emergency_stop": self.agent.security.is_stopped(),
            })
            return

        if path == "/agent/actions":
            self._send_json({"actions": self.agent.list_actions()})
            return

        source = self.agent.verify_bearer_token(self._extract_bearer())
        if not source:
            self._send_json({"error": "Authentication required."}, 401)
            return

        if path == "/agent/audit":
            logs = self.agent.security.audit_repo.list_recent(limit=50)
            self._send_json({"logs": logs})
            return

        if path == "/agent/devices":
            devices = self.agent.device_repo.list_devices()
            self._send_json({"devices": devices})
            return

        self._send_json({"error": "Not found."}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        body = self._read_json()

        # Pairing request (generates code; does NOT grant access yet)
        if path == "/agent/pair/request":
            try:
                info = self.agent.request_pairing(
                    device_id=str(body.get("device_id", "")),
                    device_name=str(body.get("device_name", "Mobile Device")),
                )
                self._send_json({"success": True, **info})
            except ValueError as e:
                self._send_json({"success": False, "error": str(e)}, 400)
            return

        # Pairing approval MUST come from loopback (the local laptop owner)
        if path == "/agent/pair/approve":
            if not self._is_loopback_client():
                self._send_json({"success": False, "error": "Pairing approval is allowed only on the local laptop."}, 403)
                return
            ok, token, msg = self.agent.approve_pairing(
                device_id=str(body.get("device_id", "")),
                pairing_code=str(body.get("pairing_code", "")),
            )
            if ok:
                self._send_json({"success": True, "token": token, "message": msg})
            else:
                self._send_json({"success": False, "error": msg}, 400)
            return

        # All remaining endpoints require authenticated bearer token
        source = self.agent.verify_bearer_token(self._extract_bearer())
        if not source:
            self._send_json({"success": False, "error": "Unauthorized. Pair this device first."}, 401)
            return

        if path == "/agent/stop":
            self.agent.security.trigger_emergency_stop()
            self._send_json({"success": True, "emergency_stop": True, "message": "Emergency STOP activated."})
            return

        if path == "/agent/reset":
            if not self._is_loopback_client():
                self._send_json({"success": False, "error": "Only the local laptop can clear Emergency STOP."}, 403)
                return
            self.agent.security.reset_emergency_stop()
            self._send_json({"success": True, "emergency_stop": False, "message": "Emergency STOP cleared."})
            return

        if path == "/agent/execute":
            action = str(body.get("action", "")).strip()
            params = body.get("params") if isinstance(body.get("params"), dict) else {}
            confirmed = bool(body.get("confirmed", False))
            res = self.agent.execute_action(action, params, source=source, confirmed=confirmed)
            self._send_json({
                "success": res.success,
                "message": res.message,
                "data": res.data,
                "action_id": res.action_id,
            }, 200 if res.success else 400)
            return

        if path == "/agent/command":
            command = str(body.get("command", "")).strip()
            confirmed = bool(body.get("confirmed", False))
            plan = plan_compound_command(command)
            if not plan:
                self._send_json({"success": False, "error": "No device-control plan matched this command."}, 400)
                return
            res = self.agent.execute_plan(plan, source=source, confirmed=confirmed)
            self._send_json({
                "success": res.success,
                "message": res.message,
                "data": res.data,
            }, 200 if res.success else 400)
            return

        self._send_json({"error": "Not found."}, 404)


def run_agent_server(host: str | None = None, port: int | None = None) -> None:
    bind_host = host or config.agent_host
    bind_port = port or config.agent_port
    server = HTTPServer((bind_host, bind_port), AgentRequestHandler)
    print(f"◈ SOUNDARYA Local Device Agent listening on http://{bind_host}:{bind_port}")
    print(f"◈ Local session token (for trusted local UI): {device_agent.local_session_token}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n◈ Local Device Agent stopped.")
        server.server_close()


if __name__ == "__main__":
    run_agent_server()
