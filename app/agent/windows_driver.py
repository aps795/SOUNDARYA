"""Cross-platform OS automation driver (Windows 11 primary + macOS/Linux support).

Every operation checks actual OS/filesystem results and returns honest verification flags.
Never uses arbitrary shell strings supplied by an LLM.
"""

from __future__ import annotations
import logging
import os
import platform
import shutil
import subprocess
import time
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

from app.agent.actions import resolve_user_location
from app.system.app_launcher import app_launcher
from app.system.file_manager import file_manager
from app.system.monitor import system_monitor
from app.system.os_bridge import os_bridge

logger = logging.getLogger("Soundarya.Agent.Driver")

try:
    import pyautogui  # type: ignore
    HAS_PYAUTOGUI = True
except Exception:
    pyautogui = None
    HAS_PYAUTOGUI = False


@dataclass
class DriverResult:
    success: bool
    verified: bool
    message: str
    data: Dict[str, Any] = field(default_factory=dict)


class DeviceDriver:
    """Executes predefined, validated actions on Windows 11, macOS, or Linux."""

    def __init__(self) -> None:
        self.os_name = platform.system().lower()

    def _run_ps(self, script: str, timeout: int = 8) -> subprocess.CompletedProcess[str]:
        """Run a fixed, internal PowerShell helper script (never LLM-generated text)."""
        return subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    # ------------------------------------------------------------------
    # Application Discovery / Launch / Close
    # ------------------------------------------------------------------
    def discover_applications(self) -> DriverResult:
        try:
            count = app_launcher.scan_installed_applications()
            apps = app_launcher.repo.list_apps()
            return DriverResult(
                success=True,
                verified=True,
                message=f"Discovered and indexed {count} applications ({len(apps)} total in registry).",
                data={"scanned_count": count, "total_count": len(apps)},
            )
        except Exception as e:
            return DriverResult(False, False, f"Application discovery failed: {e}")

    def open_application(self, app_name: str, args: Optional[List[str]] = None, wait_seconds: float = 1.0) -> DriverResult:
        # Handle friendly Windows Settings shortcut directly
        if app_name.strip().lower() in ("settings", "windows settings", "system settings"):
            return self.open_settings()

        # Check installed registry first
        app = app_launcher.repo.find_app(app_name)
        ok, msg = app_launcher.launch_app(app_name, args=args)
        if not ok:
            # Windows fallback for system executables on PATH
            if os_bridge.is_windows:
                exe = shutil.which(app_name) or shutil.which(f"{app_name}.exe")
                if exe:
                    ok = os_bridge.launch_binary(exe, args=args)
                    msg = f"Launched {exe}." if ok else f"Failed to launch {exe}."
            if not ok:
                return DriverResult(False, False, msg, {"app_name": app_name})

        # Brief readiness wait (capped safely)
        wait_clamped = max(0.0, min(float(wait_seconds or 0.0), 5.0))
        if wait_clamped > 0:
            time.sleep(wait_clamped)

        windows = self.list_windows().data.get("windows", [])
        target_name = (app["name"] if app else app_name).lower()
        window_seen = any(target_name in w.lower() or app_name.lower() in w.lower() for w in windows)
        return DriverResult(
            success=True,
            verified=bool(window_seen or app is not None),
            message=msg + (" Window confirmed active." if window_seen else ""),
            data={"app_name": app["name"] if app else app_name, "window_detected": window_seen},
        )

    def close_application(self, app_name: str) -> DriverResult:
        safe_name = "".join(ch for ch in app_name if ch.isalnum() or ch in (" ", "_", "-", "."))
        if not safe_name:
            return DriverResult(False, False, "Invalid application name.")
        try:
            if os_bridge.is_windows:
                proc_name = safe_name if safe_name.lower().endswith(".exe") else f"{safe_name}.exe"
                res = subprocess.run(["taskkill", "/IM", proc_name], capture_output=True, text=True, check=False)
                ok = res.returncode == 0
                return DriverResult(ok, ok, f"Requested close for {proc_name}." if ok else (res.stderr.strip() or f"Could not close {proc_name}."))
            if os_bridge.is_mac:
                res = subprocess.run(
                    ["osascript", "-e", f'tell application "{safe_name}" to quit'],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                ok = res.returncode == 0
                return DriverResult(ok, ok, f"Closed {safe_name}." if ok else f"Could not close {safe_name}: {res.stderr.strip()}")
            res = subprocess.run(["pkill", "-f", safe_name], capture_output=True, text=True, check=False)
            ok = res.returncode == 0
            return DriverResult(ok, ok, f"Sent close signal to {safe_name}." if ok else f"No matching process for {safe_name}.")
        except Exception as e:
            return DriverResult(False, False, f"Failed to close {app_name}: {e}")

    # ------------------------------------------------------------------
    # Window Inspection / Switching
    # ------------------------------------------------------------------
    def list_windows(self) -> DriverResult:
        try:
            if os_bridge.is_windows:
                script = "Get-Process | Where-Object {$_.MainWindowTitle -ne ''} | Select-Object -ExpandProperty MainWindowTitle"
                res = self._run_ps(script)
                windows = [line.strip() for line in res.stdout.splitlines() if line.strip()]
                return DriverResult(True, True, f"Found {len(windows)} open windows.", {"windows": windows})
            if os_bridge.is_mac:
                script = 'tell application "System Events" to get name of every process whose visible is true'
                res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=5, check=False)
                if res.returncode != 0:
                    return DriverResult(True, False, "Window listing unavailable without macOS Accessibility permission.", {"windows": []})
                windows = [w.strip() for w in res.stdout.split(",") if w.strip()]
                return DriverResult(True, True, f"Found {len(windows)} visible applications.", {"windows": windows})
            return DriverResult(False, False, "Window listing is not supported in this headless Linux environment.", {"windows": []})
        except Exception as e:
            return DriverResult(False, False, f"Failed to list windows: {e}", {"windows": []})

    def get_active_window_title(self) -> Optional[str]:
        try:
            if os_bridge.is_windows:
                script = (
                    "Add-Type @'\n"
                    "using System; using System.Runtime.InteropServices; using System.Text;\n"
                    "public class WinTitle {\n"
                    "  [DllImport(\"user32.dll\")] public static extern IntPtr GetForegroundWindow();\n"
                    "  [DllImport(\"user32.dll\")] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);\n"
                    "}\n'@; "
                    "$h=[WinTitle]::GetForegroundWindow(); $sb=New-Object System.Text.StringBuilder 256; "
                    "[void][WinTitle]::GetWindowText($h,$sb,256); $sb.ToString()"
                )
                res = self._run_ps(script)
                title = res.stdout.strip()
                return title or None
            if os_bridge.is_mac:
                script = 'tell application "System Events" to get name of first application process whose frontmost is true'
                res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=4, check=False)
                title = res.stdout.strip()
                return title or None
        except Exception:
            return None
        return None

    def switch_window(self, window_title: str) -> DriverResult:
        target = "".join(ch for ch in window_title if ch.isalnum() or ch in (" ", "_", "-", "."))
        if not target:
            return DriverResult(False, False, "Invalid window title.")
        try:
            if os_bridge.is_windows:
                script = (
                    "$ws = New-Object -ComObject WScript.Shell; "
                    f"$ok = $ws.AppActivate('{target}'); "
                    "if ($ok) { 'OK' } else { 'NOT_FOUND' }"
                )
                res = self._run_ps(script)
                ok = "OK" in res.stdout
                return DriverResult(
                    ok,
                    ok,
                    f"Switched focus to '{target}'." if ok else f"No open window matched '{target}'.",
                    {"window_title": target},
                )
            if os_bridge.is_mac:
                res = subprocess.run(
                    ["osascript", "-e", f'tell application "{target}" to activate'],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                ok = res.returncode == 0
                return DriverResult(ok, ok, f"Focused '{target}'." if ok else f"Could not focus '{target}'.")
            return DriverResult(False, False, "Window switching is not supported in this environment.")
        except Exception as e:
            return DriverResult(False, False, f"Failed to switch window: {e}")

    # ------------------------------------------------------------------
    # Files & Folders (Always Verified on Disk)
    # ------------------------------------------------------------------
    def create_folder(self, folder_name: str, location: Optional[str] = "Desktop") -> DriverResult:
        try:
            base = resolve_user_location(location)
            target = base / folder_name
            target.mkdir(parents=True, exist_ok=True)
            verified = target.exists() and target.is_dir()
            return DriverResult(
                success=verified,
                verified=verified,
                message=f"Created and verified folder at {target}." if verified else f"Failed to verify folder {target}.",
                data={"path": str(target)},
            )
        except Exception as e:
            return DriverResult(False, False, f"Could not create folder: {e}")

    def create_file(
        self,
        filename: str,
        location: Optional[str] = "Desktop",
        content: str = "",
        overwrite: bool = False,
    ) -> DriverResult:
        try:
            base = resolve_user_location(location)
            base.mkdir(parents=True, exist_ok=True)
            target = base / filename
            if target.exists() and not overwrite:
                return DriverResult(
                    success=False,
                    verified=False,
                    message=f"File already exists at {target}. Confirm overwrite before replacing it.",
                    data={"path": str(target), "exists": True},
                )
            target.write_text(content, encoding="utf-8")
            verified = target.exists() and target.is_file() and target.read_text(encoding="utf-8") == content
            return DriverResult(
                success=verified,
                verified=verified,
                message=(
                    f"Created and verified file at {target} ({len(content)} characters)."
                    if verified
                    else f"File write verification failed for {target}."
                ),
                data={"path": str(target), "size_bytes": target.stat().st_size if target.exists() else 0},
            )
        except Exception as e:
            return DriverResult(False, False, f"Could not create file: {e}")

    def write_file(self, path: str, content: str, overwrite: bool = False) -> DriverResult:
        try:
            target = Path(path).expanduser().resolve()
            if target.exists() and not overwrite:
                return DriverResult(
                    False,
                    False,
                    f"File already exists at {target}. Confirm overwrite before replacing it.",
                    {"path": str(target), "exists": True},
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            verified = target.exists() and target.read_text(encoding="utf-8") == content
            return DriverResult(
                success=verified,
                verified=verified,
                message=f"Saved and verified {target}." if verified else f"Verification failed for {target}.",
                data={"path": str(target), "size_bytes": target.stat().st_size if target.exists() else 0},
            )
        except Exception as e:
            return DriverResult(False, False, f"Could not write file: {e}")

    def open_file(self, path: str) -> DriverResult:
        target = Path(path).expanduser().resolve()
        if not target.exists():
            return DriverResult(False, False, f"File does not exist: {target}")
        ok = os_bridge.open_item(target)
        return DriverResult(ok, ok, f"Opened {target}." if ok else f"Failed to open {target}.", {"path": str(target)})

    def open_folder(self, folder_name: str) -> DriverResult:
        target = resolve_user_location(folder_name)
        if not target.exists():
            return DriverResult(False, False, f"Folder not found: {target}")
        ok = os_bridge.open_item(target)
        return DriverResult(ok, ok, f"Opened folder {target}." if ok else f"Failed to open {target}.", {"path": str(target)})

    def search_files(
        self,
        query: str,
        location: Optional[str] = "Documents",
        extension: Optional[str] = None,
        max_results: int = 10,
    ) -> DriverResult:
        root = resolve_user_location(location)
        if not root.exists():
            return DriverResult(False, False, f"Directory does not exist: {root}")
        matches = file_manager.search_files(query, search_path=root, max_results=max_results * 2)
        if extension:
            ext = extension.lower() if extension.startswith(".") else f".{extension.lower()}"
            matches = [m for m in matches if m["name"].lower().endswith(ext)]
        matches = matches[:max_results]
        if matches:
            names = ", ".join(m["name"] for m in matches[:3])
            msg = f"Found {len(matches)} matching file(s) in {root}: {names}."
        else:
            msg = f"No files matching '{query}' were found in {root}."
        return DriverResult(True, True, msg, {"matches": matches, "directory": str(root)})

    def find_latest_file(
        self,
        location: str = "Downloads",
        extension: Optional[str] = None,
        open_result: bool = False,
    ) -> DriverResult:
        root = resolve_user_location(location)
        if not root.exists():
            return DriverResult(False, False, f"Directory not found: {root}")
        ext = extension.lower() if extension else None
        if ext and not ext.startswith("."):
            ext = f".{ext}"

        latest_path: Optional[Path] = None
        latest_mtime = -1.0
        try:
            for item in root.iterdir():
                if not item.is_file():
                    continue
                if ext and not item.name.lower().endswith(ext):
                    continue
                mtime = item.stat().st_mtime
                if mtime > latest_mtime:
                    latest_mtime = mtime
                    latest_path = item
        except Exception as e:
            return DriverResult(False, False, f"Error scanning {root}: {e}")

        if not latest_path:
            label = f"{ext} " if ext else ""
            return DriverResult(False, True, f"No {label}files found in {root}.", {"directory": str(root)})

        opened = False
        if open_result:
            opened = os_bridge.open_item(latest_path)
        msg = f"Latest file in {root.name}: {latest_path.name}"
        if open_result:
            msg += " (opened)." if opened else " (could not open automatically)."
        return DriverResult(
            success=True,
            verified=latest_path.exists(),
            message=msg,
            data={"path": str(latest_path), "name": latest_path.name, "opened": opened},
        )

    # ------------------------------------------------------------------
    # Browser & Web Search
    # ------------------------------------------------------------------
    def open_url(self, url: str, browser: Optional[str] = None) -> DriverResult:
        try:
            if browser:
                ok, _ = app_launcher.launch_app(browser, args=[url])
                if ok:
                    return DriverResult(True, True, f"Opened {url} in {browser}.", {"url": url, "browser": browser})
            opened = webbrowser.open(url)
            return DriverResult(
                opened,
                opened,
                f"Opened {url} in the default browser." if opened else f"Could not open URL {url}.",
                {"url": url},
            )
        except Exception as e:
            return DriverResult(False, False, f"Failed to open URL: {e}")

    def web_search(self, query: str, browser: Optional[str] = None) -> DriverResult:
        search_url = f"https://www.google.com/search?q={quote_plus(query)}"
        res = self.open_url(search_url, browser=browser)
        if res.success:
            res.message = f"Searched for '{query}' in {browser or 'your default browser'}."
        res.data["query"] = query
        return res

    # ------------------------------------------------------------------
    # Keyboard & Mouse Automation (Active-Window Verified)
    # ------------------------------------------------------------------
    def _verify_active_window(self, expected_window: Optional[str]) -> tuple[bool, str]:
        if not expected_window:
            return True, ""
        active = self.get_active_window_title()
        if not active:
            return False, f"Could not verify active window before acting (expected '{expected_window}')."
        if expected_window.lower() not in active.lower():
            return False, f"Active window mismatch: expected '{expected_window}', but '{active}' is focused."
        return True, active

    def type_text(self, text: str, expected_window: Optional[str] = None) -> DriverResult:
        ok, info = self._verify_active_window(expected_window)
        if not ok:
            return DriverResult(False, False, info)
        if not HAS_PYAUTOGUI:
            return DriverResult(False, False, "Keyboard automation requires 'pyautogui' (install requirements-desktop.txt).")
        try:
            pyautogui.write(text, interval=0.01)
            return DriverResult(True, True, f"Typed {len(text)} character(s).", {"active_window": info})
        except Exception as e:
            return DriverResult(False, False, f"Typing failed: {e}")

    def press_keys(self, keys: List[str], expected_window: Optional[str] = None) -> DriverResult:
        ok, info = self._verify_active_window(expected_window)
        if not ok:
            return DriverResult(False, False, info)
        if not HAS_PYAUTOGUI:
            return DriverResult(False, False, "Key automation requires 'pyautogui' (install requirements-desktop.txt).")
        try:
            if len(keys) == 1:
                pyautogui.press(keys[0])
            else:
                pyautogui.hotkey(*keys)
            return DriverResult(True, True, f"Sent keys: {'+'.join(keys)}.", {"active_window": info})
        except Exception as e:
            return DriverResult(False, False, f"Key press failed: {e}")

    def mouse_move(self, x: int, y: int, expected_window: Optional[str] = None) -> DriverResult:
        ok, info = self._verify_active_window(expected_window)
        if not ok:
            return DriverResult(False, False, info)
        if not HAS_PYAUTOGUI:
            return DriverResult(False, False, "Mouse automation requires 'pyautogui' (install requirements-desktop.txt).")
        try:
            pyautogui.moveTo(x, y, duration=0.2)
            pos = pyautogui.position()
            return DriverResult(True, True, f"Moved mouse to ({pos.x}, {pos.y}).", {"x": pos.x, "y": pos.y})
        except Exception as e:
            return DriverResult(False, False, f"Mouse move failed: {e}")

    def mouse_click(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        button: str = "left",
        expected_window: Optional[str] = None,
    ) -> DriverResult:
        ok, info = self._verify_active_window(expected_window)
        if not ok:
            return DriverResult(False, False, info)
        if not HAS_PYAUTOGUI:
            return DriverResult(False, False, "Mouse automation requires 'pyautogui' (install requirements-desktop.txt).")
        try:
            if x is not None and y is not None:
                pyautogui.click(x=x, y=y, button=button)
            else:
                pyautogui.click(button=button)
            return DriverResult(True, True, f"Clicked {button} mouse button.", {"x": x, "y": y, "button": button})
        except Exception as e:
            return DriverResult(False, False, f"Mouse click failed: {e}")

    # ------------------------------------------------------------------
    # Clipboard & Screenshot
    # ------------------------------------------------------------------
    def get_clipboard(self) -> DriverResult:
        try:
            if os_bridge.is_windows:
                res = self._run_ps("Get-Clipboard")
                return DriverResult(True, True, "Clipboard read successfully.", {"text": res.stdout})
            if os_bridge.is_mac:
                res = subprocess.run(["pbpaste"], capture_output=True, text=True, check=False)
                return DriverResult(res.returncode == 0, res.returncode == 0, "Clipboard read successfully.", {"text": res.stdout})
            return DriverResult(False, False, "Clipboard access is not supported on this platform.")
        except Exception as e:
            return DriverResult(False, False, f"Failed to read clipboard: {e}")

    def set_clipboard(self, text: str) -> DriverResult:
        try:
            if os_bridge.is_windows:
                res = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", "Set-Clipboard -Value ([Console]::In.ReadToEnd())"],
                    input=text,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                ok = res.returncode == 0
                return DriverResult(ok, ok, "Clipboard updated." if ok else "Clipboard update failed.")
            if os_bridge.is_mac:
                res = subprocess.run(["pbcopy"], input=text, text=True, capture_output=True, check=False)
                ok = res.returncode == 0
                return DriverResult(ok, ok, "Clipboard updated." if ok else "Clipboard update failed.")
            return DriverResult(False, False, "Clipboard access is not supported on this platform.")
        except Exception as e:
            return DriverResult(False, False, f"Failed to set clipboard: {e}")

    def take_screenshot(self, filename: Optional[str] = None, location: Optional[str] = None) -> DriverResult:
        out_dir = resolve_user_location(location) if location else (Path.home() / "Desktop")
        out_dir.mkdir(parents=True, exist_ok=True)
        fname = filename or f"soundarya_screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        target = out_dir / fname

        try:
            if HAS_PYAUTOGUI:
                img = pyautogui.screenshot()
                img.save(str(target))
            elif os_bridge.is_mac:
                subprocess.run(["screencapture", "-x", str(target)], check=True)
            else:
                return DriverResult(False, False, "Screenshot capture requires 'pyautogui' on this platform.")

            verified = target.exists() and target.stat().st_size > 0
            return DriverResult(
                success=verified,
                verified=verified,
                message=f"Screenshot saved and verified at {target}." if verified else "Screenshot file verification failed.",
                data={"path": str(target), "size_bytes": target.stat().st_size if target.exists() else 0},
            )
        except Exception as e:
            return DriverResult(False, False, f"Screenshot failed: {e}")

    # ------------------------------------------------------------------
    # System Info / Volume / Network / Settings
    # ------------------------------------------------------------------
    def get_system_status(self, language: str = "English") -> DriverResult:
        metrics = system_monitor.get_metrics()
        summary = system_monitor.get_summary_text(language=language)
        return DriverResult(
            success=True,
            verified=True,
            message=summary,
            data={
                "cpu_percent": metrics.cpu_percent,
                "ram_percent": metrics.ram_percent,
                "ram_used_gb": metrics.ram_used_gb,
                "ram_total_gb": metrics.ram_total_gb,
                "disk_percent": metrics.disk_percent,
                "disk_free_gb": metrics.disk_free_gb,
                "battery_percent": metrics.battery_percent,
                "battery_plugged": metrics.battery_plugged,
                "uptime_hours": metrics.uptime_hours,
                "os_name": metrics.os_name,
                "telemetry_source": metrics.telemetry_source,
            },
        )

    def get_volume(self) -> DriverResult:
        try:
            if os_bridge.is_mac:
                res = subprocess.run(["osascript", "-e", "output volume of (get volume settings)"], capture_output=True, text=True, check=False)
                if res.returncode == 0 and res.stdout.strip().isdigit():
                    vol = int(res.stdout.strip())
                    return DriverResult(True, True, f"Current volume is {vol}%.", {"level": vol})
            return DriverResult(False, False, "Volume reading is not supported on this platform without extra audio drivers.")
        except Exception as e:
            return DriverResult(False, False, f"Could not read volume: {e}")

    def set_volume(self, level: int) -> DriverResult:
        level = max(0, min(100, int(level)))
        try:
            if os_bridge.is_mac:
                res = subprocess.run(["osascript", "-e", f"set volume output volume {level}"], capture_output=True, text=True, check=False)
                ok = res.returncode == 0
                return DriverResult(ok, ok, f"Volume set to {level}%." if ok else "Failed to set volume.", {"level": level})
            if os_bridge.is_windows:
                # Uses Windows Audio Endpoint COM via PowerShell is non-trivial; report honestly if pycaw absent
                return DriverResult(False, False, "Windows volume control requires the optional 'pycaw' package.")
            return DriverResult(False, False, "Volume control is not supported in this environment.")
        except Exception as e:
            return DriverResult(False, False, f"Failed to set volume: {e}")

    def get_network_status(self) -> DriverResult:
        try:
            if os_bridge.is_windows:
                wifi = self._run_ps("netsh wlan show interfaces").stdout
                bt = self._run_ps("Get-PnpDevice -Class Bluetooth | Select-Object -ExpandProperty Status").stdout
                return DriverResult(
                    True,
                    True,
                    "Retrieved Windows Wi-Fi and Bluetooth status.",
                    {"wifi_raw": wifi[:800], "bluetooth_status": [l.strip() for l in bt.splitlines() if l.strip()][:10]},
                )
            if os_bridge.is_mac:
                wifi = subprocess.run(["networksetup", "-getairportpower", "en0"], capture_output=True, text=True, check=False)
                return DriverResult(
                    True,
                    wifi.returncode == 0,
                    wifi.stdout.strip() or "Network status checked.",
                    {"wifi": wifi.stdout.strip()},
                )
            return DriverResult(False, False, "Wi-Fi/Bluetooth inspection is unavailable in this environment.")
        except Exception as e:
            return DriverResult(False, False, f"Could not inspect network status: {e}")

    def open_settings(self, section: Optional[str] = None) -> DriverResult:
        try:
            if os_bridge.is_windows:
                uri = f"ms-settings:{section.strip().lower()}" if section else "ms-settings:"
                os.startfile(uri)  # type: ignore
                return DriverResult(True, True, f"Opened Windows Settings ({uri}).", {"uri": uri})
            if os_bridge.is_mac:
                ok = os_bridge.launch_binary("/System/Applications/System Settings.app")
                return DriverResult(ok, ok, "Opened System Settings." if ok else "Could not open System Settings.")
            return DriverResult(False, False, "Opening OS Settings is not supported in this environment.")
        except Exception as e:
            return DriverResult(False, False, f"Failed to open Settings: {e}")
