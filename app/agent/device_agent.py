"""SOUNDARYA Local Device Agent — validated execution, verification, audit, and pairing."""

from __future__ import annotations
import hashlib
import logging
import secrets
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from app.agent.actions import list_action_schemas, validate_action_request
from app.agent.windows_driver import DeviceDriver, DriverResult
from app.core.security import SecurityManager, security_engine
from app.core.state import ActionRequest, ExecutionResult
from app.database.repositories import PairedDeviceRepository

logger = logging.getLogger("Soundarya.Agent")


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class LocalDeviceAgent:
    """Secure execution boundary between SOUNDARYA AI brain / mobile app and the host OS."""

    def __init__(
        self,
        driver: Optional[DeviceDriver] = None,
        security: Optional[SecurityManager] = None,
        device_repo: Optional[PairedDeviceRepository] = None,
    ) -> None:
        self.driver = driver or DeviceDriver()
        self.security = security or security_engine
        self._device_repo = device_repo
        self._pending_pairings: Dict[str, Dict[str, Any]] = {}
        # Local in-memory token for trusted same-process / local UI requests
        self.local_session_token = secrets.token_urlsafe(32)

    @property
    def device_repo(self) -> PairedDeviceRepository:
        if self._device_repo is None:
            self._device_repo = PairedDeviceRepository()
        return self._device_repo

    # ------------------------------------------------------------------
    # Action Execution Pipeline
    # ------------------------------------------------------------------
    def execute_action(
        self,
        action_name: str,
        parameters: Optional[Dict[str, Any]] = None,
        source: str = "desktop",
        confirmed: bool = False,
    ) -> ExecutionResult:
        """Validate, authorize, execute, verify, and audit a predefined action."""
        action_id = str(uuid.uuid4())[:8]

        # 1. Validate against strict allowlist and sanitize arguments
        is_valid, err, clean_params = validate_action_request(action_name, parameters or {})
        if not is_valid:
            return ExecutionResult(
                success=False,
                message=err or "Invalid action request.",
                error=err,
                action_id=action_id,
                data={"verified": False, "action_name": action_name},
            )

        # 2. Enforce Emergency STOP, control mode, and permission tier
        req = ActionRequest(
            action_id=action_id,
            action_name=action_name,
            category="device_agent",
            parameters=clean_params,
            confirmed=confirmed,
        )
        allowed, deny_reason = self.security.validate_and_authorize(req, source=source)
        if not allowed:
            return ExecutionResult(
                success=False,
                message=deny_reason or "Action blocked by security policy.",
                error=deny_reason,
                action_id=action_id,
                data={"verified": False, "action_name": action_name, "permission_level": req.permission_level.value},
            )

        # 3. Dispatch to validated driver method
        method = getattr(self.driver, action_name, None)
        if not callable(method):
            msg = f"Driver method for '{action_name}' is not implemented."
            self.security.record_execution_result(req, False, False, msg, source=source)
            return ExecutionResult(False, msg, error=msg, action_id=action_id, data={"verified": False})

        try:
            result: DriverResult = method(**clean_params)
        except TypeError as e:
            msg = f"Invalid parameters for '{action_name}': {e}"
            self.security.record_execution_result(req, False, False, msg, source=source)
            return ExecutionResult(False, msg, error=str(e), action_id=action_id, data={"verified": False})
        except Exception as e:
            msg = f"Error executing '{action_name}': {e}"
            logger.exception(msg)
            self.security.record_execution_result(req, False, False, msg, source=source)
            return ExecutionResult(False, msg, error=str(e), action_id=action_id, data={"verified": False})

        # 4. Persist verified execution outcome to audit log
        self.security.record_execution_result(req, result.success, result.verified, result.message, source=source)
        data = dict(result.data or {})
        data["verified"] = result.verified
        data["action_name"] = action_name
        return ExecutionResult(
            success=result.success,
            message=result.message,
            data=data,
            error=None if result.success else result.message,
            action_id=action_id,
        )

    def execute_plan(
        self,
        steps: List[Dict[str, Any]],
        source: str = "desktop",
        confirmed: bool = False,
    ) -> ExecutionResult:
        """Execute a sequence of validated actions and stop on first failure."""
        if not steps:
            return ExecutionResult(False, "No actions in execution plan.", data={"steps": [], "verified": False})

        step_results: List[Dict[str, Any]] = []
        all_ok = True
        all_verified = True
        messages: List[str] = []

        for idx, step in enumerate(steps, start=1):
            if self.security.is_stopped():
                stop_msg = "Execution halted: Emergency STOP is active."
                messages.append(stop_msg)
                all_ok = False
                all_verified = False
                break

            action_name = step.get("action", "")
            params = step.get("params", {})
            res = self.execute_action(action_name, params, source=source, confirmed=confirmed)
            verified = bool((res.data or {}).get("verified", False))
            step_results.append({
                "step": idx,
                "action": action_name,
                "success": res.success,
                "verified": verified,
                "message": res.message,
                "data": res.data,
            })
            messages.append(f"Step {idx} ({action_name}): {res.message}")
            if not res.success:
                all_ok = False
                all_verified = False
                break
            if not verified:
                all_verified = False

        return ExecutionResult(
            success=all_ok,
            message="\n".join(messages),
            data={"steps": step_results, "verified": all_verified},
        )

    def list_actions(self) -> List[Dict[str, Any]]:
        return list_action_schemas()

    # ------------------------------------------------------------------
    # Secure Mobile / Client Pairing (SHA-256 Token Hashing)
    # ------------------------------------------------------------------
    def request_pairing(self, device_id: str, device_name: str, ttl_seconds: int = 300) -> Dict[str, Any]:
        """Generate a short-lived 6-digit pairing code that must be approved locally."""
        clean_id = device_id.strip()
        clean_name = device_name.strip() or "Mobile Device"
        if not clean_id:
            raise ValueError("device_id is required.")
        code = f"{secrets.randbelow(1000000):06d}"
        self._pending_pairings[clean_id] = {
            "device_id": clean_id,
            "device_name": clean_name,
            "code": code,
            "expires_at": time.time() + ttl_seconds,
        }
        return {"device_id": clean_id, "device_name": clean_name, "pairing_code": code, "expires_in": ttl_seconds}

    def approve_pairing(self, device_id: str, pairing_code: str) -> Tuple[bool, Optional[str], str]:
        """Verify pairing code locally and issue a one-time plaintext bearer token (only hash is stored)."""
        entry = self._pending_pairings.get(device_id)
        if not entry:
            return False, None, "No pending pairing request found for this device."
        if time.time() > entry["expires_at"]:
            self._pending_pairings.pop(device_id, None)
            return False, None, "Pairing code expired. Please request a new code."
        if not secrets.compare_digest(entry["code"], pairing_code.strip()):
            return False, None, "Invalid pairing code."

        token = secrets.token_urlsafe(32)
        self.device_repo.upsert_device(
            device_id=entry["device_id"],
            device_name=entry["device_name"],
            token_hash=_hash_token(token),
            approved=True,
        )
        self._pending_pairings.pop(device_id, None)
        return True, token, f"Device '{entry['device_name']}' paired successfully."

    def verify_bearer_token(self, token: Optional[str]) -> Optional[str]:
        """Return device source label if token is the local session token or an approved paired device."""
        if not token:
            return None
        if secrets.compare_digest(token, self.local_session_token):
            return "local_ui"
        device = self.device_repo.get_by_token_hash(_hash_token(token))
        if device:
            return f"mobile:{device['device_id']}"
        return None


# Global singleton instance
device_agent = LocalDeviceAgent()
