"""Security, control-mode, emergency-stop, and permission enforcement engine for SOUNDARYA."""

from __future__ import annotations
import logging
import threading
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Tuple
from app.core.config import config
from app.core.state import ActionRequest, PermissionLevel
from app.database.repositories import AuditLogRepository

logger = logging.getLogger("Soundarya.Security")


class ControlMode(str, Enum):
    """Three user-configurable device automation modes."""
    SAFE = "safe"          # Mode 1: Approved apps, read/search, safe file creation
    ASSISTED = "assisted"  # Mode 2: Normal keyboard/mouse automation, confirm sensitive/overwrite
    ADVANCED = "advanced"  # Mode 3: Broader automation after explicit config; never bypass OS security


# Action sets for control-mode checks
INPUT_AUTOMATION_ACTIONS = {"type_text", "press_keys", "mouse_move", "mouse_click"}
ALWAYS_CONFIRM_ACTIONS = {
    "file:delete",
    "folder:delete",
    "process:kill",
    "close_application",
    "memory:delete",
    "memory:clear_all",
    "script:execute",
    "set_clipboard",
    "get_clipboard",
    "system:screenshot",
    "take_screenshot",
}
STRICTLY_PROHIBITED_ACTIONS = {
    "system:shutdown_force",
    "security:disable_firewall",
    "credentials:read_passwords",
    "filesystem:format_drive",
    "arbitrary_shell_injection",
    "execute_shell",
    "admin_command",
}


class SecurityManager:
    """Enforces 3-tier permissions, 3 control modes, emergency STOP, and persistent audit logs."""

    def __init__(self, audit_repo: Optional[AuditLogRepository] = None) -> None:
        self.permissions = config.permissions.get("levels", {})
        self.confirmation_handler: Optional[Callable[[ActionRequest], bool]] = None
        self.action_history: List[Dict[str, Any]] = []
        self._audit_repo = audit_repo
        self._lock = threading.Lock()
        self._emergency_stop = False

        initial_mode = config.default_control_mode
        try:
            self.control_mode = ControlMode(initial_mode)
        except ValueError:
            self.control_mode = ControlMode.ASSISTED

    @property
    def audit_repo(self) -> AuditLogRepository:
        if self._audit_repo is None:
            self._audit_repo = AuditLogRepository()
        return self._audit_repo

    def set_control_mode(self, mode: str | ControlMode) -> ControlMode:
        """Update active control mode safely."""
        with self._lock:
            self.control_mode = mode if isinstance(mode, ControlMode) else ControlMode(mode.lower().strip())
            logger.info(f"Control mode set to: {self.control_mode.value.upper()}")
            return self.control_mode

    def trigger_emergency_stop(self) -> None:
        """Engage global automation kill switch immediately."""
        with self._lock:
            self._emergency_stop = True
            logger.warning("EMERGENCY STOP ACTIVATED — all device automation halted.")

    def reset_emergency_stop(self) -> None:
        """Clear global automation kill switch."""
        with self._lock:
            self._emergency_stop = False
            logger.info("Emergency STOP cleared — automation re-enabled.")

    def is_stopped(self) -> bool:
        with self._lock:
            return self._emergency_stop

    def register_confirmation_handler(self, handler: Callable[[ActionRequest], bool]) -> None:
        """Register a UI callback (modal dialog or voice confirmation prompt) for Level 2 operations."""
        self.confirmation_handler = handler

    def classify_action(self, action_name: str, parameters: Optional[Dict[str, Any]] = None) -> PermissionLevel:
        """Determine permission tier for a given action string."""
        params = parameters or {}

        # Level 3 Prohibited Check
        level_3 = self.permissions.get("level_3", {})
        prohibited = set(level_3.get("prohibited_actions", [])) | STRICTLY_PROHIBITED_ACTIONS
        if action_name in prohibited:
            return PermissionLevel.LEVEL_3

        # Overwriting an existing file always requires confirmation
        if action_name in ("write_file", "create_file") and params.get("overwrite") is True:
            return PermissionLevel.LEVEL_2

        # Keyboard & mouse automation blocked/confirmed in Safe Mode
        if action_name in INPUT_AUTOMATION_ACTIONS:
            if self.control_mode == ControlMode.SAFE:
                return PermissionLevel.LEVEL_2
            return PermissionLevel.LEVEL_1

        # Level 2 Confirmation Check
        level_2 = self.permissions.get("level_2", {})
        confirmation_required = set(level_2.get("allowed_actions", [])) | ALWAYS_CONFIRM_ACTIONS
        if action_name in confirmation_required:
            return PermissionLevel.LEVEL_2

        return PermissionLevel.LEVEL_1

    def validate_and_authorize(self, request: ActionRequest, source: str = "desktop") -> Tuple[bool, Optional[str]]:
        """Validate whether an action can proceed under emergency stop, control mode, and tier."""
        if self.is_stopped():
            msg = "Emergency STOP is active. Clear the stop state before executing actions."
            request.permission_level = self.classify_action(request.action_name, request.parameters)
            self._log_audit(request, allowed=False, reason=msg, source=source, status="blocked_emergency_stop")
            return False, msg

        level = self.classify_action(request.action_name, request.parameters)
        request.permission_level = level

        logger.info(
            f"Evaluating action '{request.action_name}' mode={self.control_mode.value} tier=[{level.value}]"
        )

        if level == PermissionLevel.LEVEL_3:
            msg = f"SECURITY ALERT: Action '{request.action_name}' is strictly RESTRICTED and was blocked."
            logger.warning(msg)
            self._log_audit(request, allowed=False, reason="Level 3 Violation", source=source, status="blocked")
            return False, msg

        if level == PermissionLevel.LEVEL_2:
            if request.confirmed:
                self._log_audit(request, allowed=True, reason="User previously confirmed", source=source, status="authorized")
                return True, None

            if self.confirmation_handler:
                user_approved = self.confirmation_handler(request)
                if user_approved:
                    request.confirmed = True
                    self._log_audit(request, allowed=True, reason="User confirmed via dialog", source=source, status="authorized")
                    return True, None
                self._log_audit(request, allowed=False, reason="User rejected authorization", source=source, status="denied")
                return False, "Operation cancelled by user."

            msg = f"Action '{request.action_name}' requires explicit user confirmation."
            self._log_audit(request, allowed=False, reason=msg, source=source, status="confirmation_required")
            return False, msg

        self._log_audit(request, allowed=True, reason="Safe Level 1 Action", source=source, status="authorized")
        return True, None

    def record_execution_result(
        self,
        request: ActionRequest,
        success: bool,
        verified: bool,
        message: str,
        source: str = "desktop",
    ) -> None:
        """Persist post-execution outcome and verification status."""
        status = "completed" if success and verified else ("unverified" if success else "failed")
        self._log_audit(
            request,
            allowed=True,
            reason=message,
            source=source,
            verified=verified,
            status=status,
        )

    def _log_audit(
        self,
        request: ActionRequest,
        allowed: bool,
        reason: str,
        source: str = "desktop",
        verified: bool = False,
        status: str = "logged",
    ) -> None:
        entry = {
            "timestamp": request.timestamp.isoformat(),
            "action_id": request.action_id,
            "action_name": request.action_name,
            "source": source,
            "control_mode": self.control_mode.value,
            "params": request.parameters,
            "level": request.permission_level.value,
            "allowed": allowed,
            "verified": verified,
            "status": status,
            "reason": reason,
        }
        self.action_history.append(entry)
        try:
            self.audit_repo.log_action(
                action_id=request.action_id,
                action_name=request.action_name,
                parameters=request.parameters,
                permission_level=request.permission_level.value,
                allowed=allowed,
                message=reason,
                source=source,
                control_mode=self.control_mode.value,
                verified=verified,
                status=status,
            )
        except Exception as e:
            logger.debug(f"Could not persist audit log: {e}")


# Global instance
security_engine = SecurityManager()
