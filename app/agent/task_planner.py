"""Multi-step natural language command planner for SOUNDARYA Local Device Agent.

Converts English, Hindi, and Hinglish device-control commands into ordered,
validated action lists — never arbitrary shell commands.
"""

from __future__ import annotations
import re
from typing import Any, Dict, List, Optional

from app.agent.actions import resolve_user_location
from app.agent.content_templates import generate_content_for_request


def _strip_wake_word(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^(?:hey|hi|hello|suno|ok)?\s*soundarya[,:\s]*", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"[,:\s]*soundarya\s*$", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned


def _detect_location(lower: str, default: str = "Desktop") -> str:
    for loc in ("desktop", "downloads", "documents", "pictures", "music"):
        if loc in lower:
            return loc.capitalize()
    return default


def is_emergency_stop_command(text: str) -> bool:
    """Detect voice/text emergency stop phrases like 'SOUNDARYA STOP'."""
    raw = text.strip().lower()
    normalized = re.sub(r"[,!.?]+", "", raw).strip()
    return normalized in (
        "soundarya stop",
        "stop soundarya",
        "emergency stop",
        "stop all",
        "halt automation",
        "abort",
    )


def plan_compound_command(text: str) -> Optional[List[Dict[str, Any]]]:
    """Return an ordered list of validated device-agent actions, or None if not a device command."""
    cleaned = _strip_wake_word(text)
    lower = cleaned.lower()

    # 1. VS Code / Editor + create file + write program/content + save at location
    # Example: "open Visual Studio Code, create a new Python file named main.py, write a calculator program, and save it on my Desktop"
    if ("create" in lower or "make" in lower or "new" in lower) and "file" in lower:
        file_match = re.search(r"(?:named|called)\s+([a-zA-Z0-9_.\-]+)", cleaned, flags=re.IGNORECASE)
        if not file_match:
            file_match = re.search(r"\b([a-zA-Z0-9_\-]+\.(?:py|txt|md|js|html|css|json|csv|java))\b", cleaned, flags=re.IGNORECASE)
        filename = file_match.group(1).strip() if file_match else None
        if filename:
            location = _detect_location(lower, default="Desktop")
            content = generate_content_for_request(lower)
            if not content:
                # Support explicit inline content: "with content ..."
                c_match = re.search(r"(?:with content|containing)\s+[\"']?(.+?)[\"']?$", cleaned, flags=re.IGNORECASE)
                if c_match:
                    content = c_match.group(1)
            full_path = str(resolve_user_location(location) / filename)

            steps: List[Dict[str, Any]] = [
                {
                    "action": "create_file",
                    "params": {
                        "filename": filename,
                        "location": location,
                        "content": content,
                        "overwrite": False,
                    },
                }
            ]
            if any(k in lower for k in ("visual studio code", "vs code", "vscode")):
                steps.append({"action": "open_application", "params": {"app_name": "Visual Studio Code", "args": [full_path], "wait_seconds": 0.5}})
            elif "notepad" in lower:
                steps.append({"action": "open_application", "params": {"app_name": "Notepad", "args": [full_path], "wait_seconds": 0.5}})
            return steps

    # 2. Open Notepad and write a leave application / note
    if "notepad" in lower and ("write" in lower or "leave" in lower):
        content = generate_content_for_request(lower) or "Draft note created by SOUNDARYA.\n"
        filename = "leave_application.txt" if "leave" in lower else "soundarya_note.txt"
        location = _detect_location(lower, default="Desktop")
        full_path = str(resolve_user_location(location) / filename)
        return [
            {"action": "create_file", "params": {"filename": filename, "location": location, "content": content, "overwrite": False}},
            {"action": "open_application", "params": {"app_name": "Notepad", "args": [full_path], "wait_seconds": 0.5}},
        ]

    # 3. Create Excel / CSV monthly expense sheet
    if "expense" in lower and ("excel" in lower or "sheet" in lower or "csv" in lower):
        filename = "monthly_expense_sheet.csv"
        location = _detect_location(lower, default="Desktop")
        content = generate_content_for_request("monthly expense sheet")
        full_path = str(resolve_user_location(location) / filename)
        steps = [
            {"action": "create_file", "params": {"filename": filename, "location": location, "content": content, "overwrite": False}},
        ]
        if "excel" in lower:
            steps.append({"action": "open_application", "params": {"app_name": "Microsoft Excel", "args": [full_path], "wait_seconds": 0.5}})
        return steps

    # 4. Create a folder (e.g., "Create a folder named My Projects on Desktop")
    folder_create = re.search(
        r"(?:create|make)\s+(?:a\s+)?(?:new\s+)?folder\s+(?:named|called)\s+([a-zA-Z0-9_\-\s]+?)(?:\s+(?:on|in|at)\s+(?:my\s+)?(desktop|downloads|documents|pictures|music))?\s*[.!?]*$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if folder_create:
        folder_name = folder_create.group(1).strip().strip('"').strip("'")
        location = (folder_create.group(2) or _detect_location(lower, default="Desktop")).capitalize()
        return [{"action": "create_folder", "params": {"folder_name": folder_name, "location": location}}]

    # 5. Open folder and find latest file (e.g., "Open my Downloads folder and find the latest PDF")
    if "latest" in lower and ("find" in lower or "open" in lower or "show" in lower):
        location = _detect_location(lower, default="Downloads")
        ext_match = re.search(r"\b(pdf|docx?|xlsx?|pptx?|txt|py|png|jpe?g|zip|csv)\b", lower)
        ext = f".{ext_match.group(1)}" if ext_match else None
        open_result = "open" in lower and ("file" in lower or ext is not None)
        return [
            {"action": "find_latest_file", "params": {"location": location, "extension": ext, "open_result": open_result}}
        ]

    # 6. Open browser and search for <query>
    web_match = re.search(
        r"(?:open\s+(chrome|google chrome|edge|microsoft edge|safari|firefox|browser)\s+and\s+)?search(?:\s+the\s+web)?\s+(?:for|about)\s+(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    if web_match and "note" not in lower and "memory" not in lower and "file" not in lower:
        browser = web_match.group(1).strip() if web_match.group(1) else None
        query = web_match.group(2).strip().rstrip(".")
        return [{"action": "web_search", "params": {"query": query, "browser": browser}}]

    # 7. Volume control
    vol_match = re.search(r"(?:set|change)\s+volume\s+(?:to\s+)?(\d{1,3})\s*%?", lower)
    if vol_match:
        level = max(0, min(100, int(vol_match.group(1))))
        return [{"action": "set_volume", "params": {"level": level}}]
    if "get volume" in lower or "what is the volume" in lower or "current volume" in lower:
        return [{"action": "get_volume", "params": {}}]

    # 8. Open Windows / System Settings
    if re.search(r"\bopen\s+(?:windows\s+|system\s+)?settings\b", lower):
        return [{"action": "open_settings", "params": {}}]

    # 9. Screenshot
    if any(w in lower for w in ("take a screenshot", "take screenshot", "capture screen", "screenshot")):
        return [{"action": "take_screenshot", "params": {}}]

    # 10. Close application
    close_match = re.match(r"^(?:close|quit|exit)\s+([a-zA-Z0-9_\-\s]+?)\s*$", lower)
    if close_match:
        app = close_match.group(1).strip()
        if app not in ("soundarya", "this", "app", "session"):
            return [{"action": "close_application", "params": {"app_name": app}}]

    # 11. Network / Wi-Fi / Bluetooth status
    if any(w in lower for w in ("wi-fi status", "wifi status", "bluetooth status", "network status")):
        return [{"action": "get_network_status", "params": {}}]

    return None
