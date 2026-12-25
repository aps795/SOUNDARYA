"""High-performance Localhost Web Server and REST API for SOUNDARYA."""

from __future__ import annotations
import os
import sys
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, parse_qs
from http.server import HTTPServer, BaseHTTPRequestHandler
from dataclasses import asdict

from app.core.config import config
from app.core.engine import core_engine
from app.core.security import ControlMode, security_engine
from app.agent.device_agent import device_agent
from app.ai.hybrid_router import hybrid_router
from app.voice.tts import tts_engine
from app.voice.voice_controller import voice_controller
from app.system.monitor import system_monitor
from app.system.app_launcher import app_launcher
from app.memory.memory_manager import memory_manager

logger = logging.getLogger("Soundarya.WebServer")

WEB_DIR = Path(__file__).resolve().parent / "web"


class SoundaryaHTTPHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        """Silent logging for clean terminal output."""
        return

    def _send_json(self, data: Any, status_code: int = 200) -> None:
        payload = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self) -> None:
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.end_headers()

    def do_GET(self) -> None:
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        query = parse_qs(parsed_url.query)

        # 1. Root Single Page Application
        if path == "/" or path == "/index.html":
            index_path = WEB_DIR / "index.html"
            if index_path.exists():
                content = index_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
            else:
                self.send_error(404, "index.html not found")
            return

        # 2. Telemetry API
        if path == "/api/telemetry":
            metrics = system_monitor.get_metrics()
            self._send_json(asdict(metrics))
            return

        # 3. Apps API
        if path == "/api/apps":
            rescan = query.get("rescan", ["false"])[0].lower() == "true"
            if rescan:
                app_launcher.scan_installed_applications()
            apps = app_launcher.repo.list_apps()
            self._send_json(apps)
            return

        # 4. Memories API
        if path == "/api/memories":
            search_query = query.get("q", [""])[0]
            if search_query:
                memories = memory_manager.mem_repo.search_memories(search_query)
            else:
                memories = memory_manager.mem_repo.list_memories(limit=100)
            self._send_json(memories)
            return

        # 5. Settings & Control Mode API
        if path == "/api/settings":
            self._send_json({
                "language": core_engine.get_language(),
                "supported_languages": ["English", "Hindi", "Hinglish"],
                "control_mode": security_engine.control_mode.value,
                "supported_modes": [m.value for m in ControlMode],
                "emergency_stop": security_engine.is_stopped(),
                "ai_provider": config.ai_provider,
            })
            return

        # 6. Audit Log API
        if path == "/api/audit":
            logs = security_engine.audit_repo.list_recent(limit=50)
            self._send_json({"logs": logs})
            return

        # 7. Device Agent Actions Catalog
        if path == "/api/agent/actions":
            self._send_json({"actions": device_agent.list_actions()})
            return

        # 8. Paired Mobile Devices (no token hashes exposed)
        if path == "/api/devices":
            self._send_json({"devices": device_agent.device_repo.list_devices()})
            return

        # 9. Voice Subsystem Status
        if path == "/api/voice/status":
            self._send_json(voice_controller.get_status())
            return

        # 10. Hybrid AI Status
        if path == "/api/ai/status":
            self._send_json(hybrid_router.get_status())
            return

        self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        content_length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(content_length) if content_length > 0 else b""

        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            payload = {}

        # 1. Process Natural Language Command
        if path == "/api/command":
            cmd = payload.get("command", "").strip()
            if not cmd:
                self._send_json({"success": False, "reply": "No command provided."}, 400)
                return

            reply = core_engine.process_command(cmd, speak_output=False)
            self._send_json({
                "success": True,
                "command": cmd,
                "reply": reply,
                "state": core_engine.state.value
            })
            return

        # 2. Launch Specific Application
        if path == "/api/launch":
            app_name = payload.get("app_name", "").strip()
            success, msg = app_launcher.launch_app(app_name)
            self._send_json({"success": success, "message": msg})
            return

        # 3. Add Memory
        if path == "/api/memories":
            title = payload.get("title", "")
            content = payload.get("content", "")
            category = payload.get("category", "note")
            mem_id = memory_manager.remember_fact(content=content, category=category, title=title or None)
            self._send_json({"success": True, "memory_id": mem_id})
            return

        # 4. Update Settings (Language & Control Mode)
        if path == "/api/settings":
            updated = {}
            if "language" in payload:
                updated["language"] = core_engine.set_language(str(payload["language"]))
            if "control_mode" in payload:
                try:
                    mode = security_engine.set_control_mode(str(payload["control_mode"]))
                    updated["control_mode"] = mode.value
                except ValueError:
                    self._send_json({"success": False, "error": "Invalid control mode."}, 400)
                    return
            self._send_json({
                "success": True,
                "language": core_engine.get_language(),
                "control_mode": security_engine.control_mode.value,
                "emergency_stop": security_engine.is_stopped(),
            })
            return

        # 5. Emergency STOP kill switch
        if path == "/api/stop":
            security_engine.trigger_emergency_stop()
            self._send_json({
                "success": True,
                "emergency_stop": True,
                "message": "Emergency STOP activated. All automation halted.",
            })
            return

        # 6. Clear Emergency STOP
        if path == "/api/reset":
            security_engine.reset_emergency_stop()
            self._send_json({
                "success": True,
                "emergency_stop": False,
                "message": "Emergency STOP cleared. Automation ready.",
            })
            return

        # 7. Voice Settings (rate, volume, voice_name, enabled)
        if path == "/api/voice/settings":
            status = tts_engine.configure(
                enabled=payload.get("enabled"),
                rate=payload.get("rate"),
                volume=payload.get("volume"),
                voice_name=payload.get("voice_name"),
            )
            self._send_json({"success": True, "tts": status})
            return

        # 8. Stop active voice output
        if path == "/api/voice/stop":
            stopped = tts_engine.stop()
            self._send_json({"success": True, "interrupted": stopped})
            return

        self.send_error(404, "Not Found")


def run_server(port: int = 8080, host: str = "127.0.0.1") -> None:
    server_address = (host, port)
    httpd = HTTPServer(server_address, SoundaryaHTTPHandler)
    print(f"◈ SOUNDARYA Web Server is ONLINE:")
    print(f"◈ URL: http://{host}:{port}")
    print(f"◈ Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n◈ Server stopped.")
        httpd.server_close()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.getenv("PORT", "8080"))
    default_host = "0.0.0.0" if (os.getenv("RENDER") or os.getenv("PORT")) else "127.0.0.1"
    host = os.getenv("HOST", default_host)
    run_server(port=port, host=host)
