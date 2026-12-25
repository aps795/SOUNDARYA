"""Validated action schemas and argument sanitization for SOUNDARYA Local Device Agent.

The AI brain must NEVER emit arbitrary shell commands. Every device action
must match one of these predefined, validated schemas.
"""

from __future__ import annotations
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse


@dataclass(frozen=True)
class ActionSpec:
    name: str
    description: str
    required_params: Tuple[str, ...] = ()
    optional_params: Tuple[str, ...] = ()
    requires_verification: bool = True
    permission_tier: str = "SAFE"


ACTION_SPECS: Dict[str, ActionSpec] = {
    "discover_applications": ActionSpec(
        name="discover_applications",
        description="Scan and index installed applications dynamically.",
    ),
    "open_application": ActionSpec(
        name="open_application",
        description="Launch an installed application by name or alias.",
        required_params=("app_name",),
        optional_params=("args", "wait_seconds"),
    ),
    "close_application": ActionSpec(
        name="close_application",
        description="Request closing a running application (confirmation required).",
        required_params=("app_name",),
        permission_tier="CONFIRMATION_REQUIRED",
    ),
    "list_windows": ActionSpec(
        name="list_windows",
        description="List currently visible application windows.",
    ),
    "switch_window": ActionSpec(
        name="switch_window",
        description="Bring an open window matching title/app name to focus.",
        required_params=("window_title",),
    ),
    "create_folder": ActionSpec(
        name="create_folder",
        description="Create a folder at a safe user location and verify it exists.",
        required_params=("folder_name",),
        optional_params=("location",),
    ),
    "create_file": ActionSpec(
        name="create_file",
        description="Create a new file (and optional content) at a safe user location and verify it.",
        required_params=("filename",),
        optional_params=("location", "content", "overwrite"),
    ),
    "write_file": ActionSpec(
        name="write_file",
        description="Write text content to a file and verify its contents on disk.",
        required_params=("path", "content"),
        optional_params=("overwrite",),
    ),
    "open_file": ActionSpec(
        name="open_file",
        description="Open a local file with its default application.",
        required_params=("path",),
    ),
    "open_folder": ActionSpec(
        name="open_folder",
        description="Open a standard user folder or specified directory.",
        required_params=("folder_name",),
    ),
    "search_files": ActionSpec(
        name="search_files",
        description="Search for files by name or extension inside a directory.",
        required_params=("query",),
        optional_params=("location", "extension", "max_results"),
    ),
    "find_latest_file": ActionSpec(
        name="find_latest_file",
        description="Find the most recently modified file (optionally filtered by extension).",
        required_params=("location",),
        optional_params=("extension", "open_result"),
    ),
    "open_url": ActionSpec(
        name="open_url",
        description="Open an HTTP/HTTPS URL in the default or requested browser.",
        required_params=("url",),
        optional_params=("browser",),
    ),
    "web_search": ActionSpec(
        name="web_search",
        description="Open a browser and search for a query.",
        required_params=("query",),
        optional_params=("browser",),
    ),
    "type_text": ActionSpec(
        name="type_text",
        description="Type text into the verified active window.",
        required_params=("text",),
        optional_params=("expected_window",),
    ),
    "press_keys": ActionSpec(
        name="press_keys",
        description="Send safe keyboard shortcut keys to the verified active window.",
        required_params=("keys",),
        optional_params=("expected_window",),
    ),
    "mouse_move": ActionSpec(
        name="mouse_move",
        description="Move mouse pointer to screen coordinates (x, y).",
        required_params=("x", "y"),
        optional_params=("expected_window",),
    ),
    "mouse_click": ActionSpec(
        name="mouse_click",
        description="Click mouse button at screen coordinates or current position.",
        optional_params=("x", "y", "button", "expected_window"),
    ),
    "get_clipboard": ActionSpec(
        name="get_clipboard",
        description="Read current clipboard text (permission required).",
        permission_tier="CONFIRMATION_REQUIRED",
    ),
    "set_clipboard": ActionSpec(
        name="set_clipboard",
        description="Copy text to the clipboard (permission required).",
        required_params=("text",),
        permission_tier="CONFIRMATION_REQUIRED",
    ),
    "take_screenshot": ActionSpec(
        name="take_screenshot",
        description="Capture a screenshot and verify the saved image file (permission required).",
        optional_params=("filename", "location"),
        permission_tier="CONFIRMATION_REQUIRED",
    ),
    "get_system_status": ActionSpec(
        name="get_system_status",
        description="Fetch genuine CPU, RAM, disk, battery, and OS information.",
        optional_params=("language",),
    ),
    "get_volume": ActionSpec(
        name="get_volume",
        description="Read current system output volume percentage.",
    ),
    "set_volume": ActionSpec(
        name="set_volume",
        description="Set system output volume percentage (0-100).",
        required_params=("level",),
    ),
    "get_network_status": ActionSpec(
        name="get_network_status",
        description="Check Wi-Fi and Bluetooth status where supported by the OS.",
    ),
    "open_settings": ActionSpec(
        name="open_settings",
        description="Open operating system Settings.",
        optional_params=("section",),
    ),
}

# Dangerous keyboard shortcuts blocked even in Advanced Mode
BLOCKED_KEY_COMBOS = {
    ("ctrl", "alt", "delete"),
    ("alt", "f4"),
    ("win", "r"),
    ("meta", "q"),
}

STANDARD_LOCATIONS = ("desktop", "downloads", "documents", "pictures", "music", "home")


def resolve_user_location(location: Optional[str]) -> Path:
    """Resolve a friendly location name ('Desktop', 'Downloads', etc.) or explicit path."""
    home = Path.home()
    if not location:
        return home / "Desktop"
    loc = location.strip()
    lower = loc.lower()
    mapping = {
        "desktop": home / "Desktop",
        "downloads": home / "Downloads",
        "documents": home / "Documents",
        "pictures": home / "Pictures",
        "music": home / "Music",
        "home": home,
    }
    if lower in mapping:
        return mapping[lower]
    return Path(loc).expanduser().resolve()


def sanitize_filename(name: str) -> str:
    """Reject path traversal or invalid filename characters."""
    cleaned = name.strip()
    if not cleaned:
        raise ValueError("Filename cannot be empty.")
    if ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise ValueError("Filename must not contain path separators or '..'.")
    if re.search(r'[<>:"|?*\x00-\x1f]', cleaned):
        raise ValueError("Filename contains invalid characters.")
    return cleaned


def validate_action_request(action_name: str, parameters: Dict[str, Any]) -> Tuple[bool, Optional[str], Dict[str, Any]]:
    """Validate an action name and its arguments against ACTION_SPECS."""
    spec = ACTION_SPECS.get(action_name)
    if not spec:
        return False, f"Action '{action_name}' is not in the allowed device-control action list.", {}

    params = dict(parameters or {})
    for req in spec.required_params:
        val = params.get(req)
        if val is None or (isinstance(val, str) and not val.strip()):
            return False, f"Missing required parameter '{req}' for action '{action_name}'.", {}

    # Action-specific validation
    if action_name in ("create_file", "create_folder"):
        key = "filename" if action_name == "create_file" else "folder_name"
        try:
            params[key] = sanitize_filename(str(params[key]))
        except ValueError as e:
            return False, str(e), {}

    if action_name == "open_url":
        parsed = urlparse(str(params["url"]).strip())
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return False, "Only valid http:// or https:// URLs are allowed.", {}

    if action_name == "set_volume":
        try:
            level = int(params["level"])
        except (TypeError, ValueError):
            return False, "Volume 'level' must be an integer between 0 and 100.", {}
        if not 0 <= level <= 100:
            return False, "Volume 'level' must be between 0 and 100.", {}
        params["level"] = level

    if action_name == "press_keys":
        keys = params["keys"]
        if isinstance(keys, str):
            keys = [k.strip().lower() for k in keys.replace("-", "+").split("+") if k.strip()]
        elif isinstance(keys, list):
            keys = [str(k).strip().lower() for k in keys if str(k).strip()]
        else:
            return False, "'keys' must be a key combo string or list of keys.", {}
        if tuple(keys) in BLOCKED_KEY_COMBOS:
            return False, f"Key combination {keys} is blocked for safety.", {}
        params["keys"] = keys

    if action_name in ("mouse_move", "mouse_click"):
        if "x" in params and params["x"] is not None:
            try:
                params["x"] = int(params["x"])
            except (TypeError, ValueError):
                return False, "Coordinate 'x' must be an integer.", {}
        if "y" in params and params["y"] is not None:
            try:
                params["y"] = int(params["y"])
            except (TypeError, ValueError):
                return False, "Coordinate 'y' must be an integer.", {}
        if action_name == "mouse_click":
            btn = str(params.get("button", "left")).lower()
            if btn not in ("left", "right", "middle"):
                return False, "Mouse 'button' must be 'left', 'right', or 'middle'.", {}
            params["button"] = btn

    if action_name == "find_latest_file":
        ext = params.get("extension")
        if ext:
            ext_str = str(ext).strip().lower()
            params["extension"] = ext_str if ext_str.startswith(".") else f".{ext_str}"

    if action_name == "take_screenshot" and params.get("filename"):
        try:
            params["filename"] = sanitize_filename(str(params["filename"]))
        except ValueError as e:
            return False, str(e), {}

    return True, None, params


def list_action_schemas() -> List[Dict[str, Any]]:
    """Return serializable action catalog for UI / API / Android app discovery."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "required_params": list(spec.required_params),
            "optional_params": list(spec.optional_params),
            "permission_tier": spec.permission_tier,
            "requires_verification": spec.requires_verification,
        }
        for spec in ACTION_SPECS.values()
    ]
