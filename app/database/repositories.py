"""Data access repositories for SOUNDARYA Personal Database."""

from __future__ import annotations
import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional
from app.database.db_engine import DatabaseEngine, db_engine


class UserProfileRepository:
    def __init__(self, engine: DatabaseEngine = db_engine) -> None:
        self.engine = engine

    def get_profile(self) -> Dict[str, Any]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM user_profiles ORDER BY id ASC LIMIT 1")
            row = cursor.fetchone()
            if row:
                return dict(row)
            # Create default profile
            cursor.execute(
                "INSERT INTO user_profiles (preferred_name, preferred_language) VALUES (?, ?)",
                ("User", "English")
            )
            conn.commit()
            return {
                "id": cursor.lastrowid,
                "preferred_name": "User",
                "preferred_language": "English",
                "voice_gender": "female",
                "voice_rate": 175
            }

    def update_profile(self, name: str, language: str, voice_rate: int = 175) -> None:
        profile = self.get_profile()
        with self.engine.get_connection() as conn:
            conn.execute(
                """
                UPDATE user_profiles
                SET preferred_name = ?, preferred_language = ?, voice_rate = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (name, language, voice_rate, profile["id"])
            )
            conn.commit()


class PersonalMemoryRepository:
    def __init__(self, engine: DatabaseEngine = db_engine) -> None:
        self.engine = engine

    def add_memory(self, category: str, title: str, content: str, tags: str = "", importance: int = 3) -> int:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO personal_memories (category, title, content, tags, importance)
                VALUES (?, ?, ?, ?, ?)
                """,
                (category, title, content, tags, importance)
            )
            conn.commit()
            return cursor.lastrowid or 0

    def search_memories(self, query: str, limit: int = 10) -> List[Dict[str, Any]]:
        search_pattern = f"%{query}%"
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT * FROM personal_memories
                WHERE title LIKE ? OR content LIKE ? OR tags LIKE ?
                ORDER BY importance DESC, updated_at DESC
                LIMIT ?
                """,
                (search_pattern, search_pattern, search_pattern, limit)
            )
            return [dict(row) for row in cursor.fetchall()]

    def list_memories(self, category: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            if category:
                cursor.execute(
                    "SELECT * FROM personal_memories WHERE category = ? ORDER BY updated_at DESC LIMIT ?",
                    (category, limit)
                )
            else:
                cursor.execute(
                    "SELECT * FROM personal_memories ORDER BY updated_at DESC LIMIT ?",
                    (limit,)
                )
            return [dict(row) for row in cursor.fetchall()]

    def delete_memory(self, memory_id: int) -> bool:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM personal_memories WHERE id = ?", (memory_id,))
            conn.commit()
            return cursor.rowcount > 0

    def clear_all(self) -> int:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM personal_memories")
            conn.commit()
            return cursor.rowcount


class AppRegistryRepository:
    def __init__(self, engine: DatabaseEngine = db_engine) -> None:
        self.engine = engine

    def register_app(self, name: str, executable_path: str, aliases: List[str], category: str = "general") -> None:
        aliases_json = json.dumps([a.lower().strip() for a in aliases])
        with self.engine.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO app_registry (name, executable_path, aliases, category)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    executable_path = excluded.executable_path,
                    aliases = excluded.aliases,
                    category = excluded.category
                """,
                (name, executable_path, aliases_json, category)
            )
            conn.commit()

    def find_app(self, search_term: str) -> Optional[Dict[str, Any]]:
        term = search_term.lower().strip()
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM app_registry")
            rows = [dict(r) for r in cursor.fetchall()]

        # Exact name match
        for r in rows:
            if r["name"].lower() == term:
                return r

        # Alias match
        for r in rows:
            try:
                aliases = json.loads(r["aliases"])
            except Exception:
                aliases = []
            if term in [a.lower() for a in aliases]:
                return r

        # Substring in name or alias
        for r in rows:
            if term in r["name"].lower():
                return r
            try:
                aliases = json.loads(r["aliases"])
                if any(term in a.lower() for a in aliases):
                    return r
            except Exception:
                pass

        return None

    def list_apps(self) -> List[Dict[str, Any]]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM app_registry ORDER BY launch_count DESC, name ASC")
            return [dict(row) for row in cursor.fetchall()]

    def record_launch(self, app_id: int) -> None:
        with self.engine.get_connection() as conn:
            conn.execute(
                """
                UPDATE app_registry
                SET launch_count = launch_count + 1,
                    last_launched_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (app_id,)
            )
            conn.commit()


class ConversationRepository:
    def __init__(self, engine: DatabaseEngine = db_engine) -> None:
        self.engine = engine

    def log_message(self, session_id: str, role: str, content: str, intent: str = "", tool_used: str = "") -> int:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO conversation_messages (session_id, role, content, intent, tool_used)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, role, content, intent, tool_used)
            )
            conn.commit()
            return cursor.lastrowid or 0

    def get_recent(self, session_id: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            if session_id:
                cursor.execute(
                    "SELECT * FROM conversation_messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                    (session_id, limit)
                )
            else:
                cursor.execute(
                    "SELECT * FROM conversation_messages ORDER BY id DESC LIMIT ?",
                    (limit,)
                )
            rows = cursor.fetchall()
            # Return in chronological order
            return [dict(r) for r in reversed(rows)]


class TaskRepository:
    def __init__(self, engine: DatabaseEngine = db_engine) -> None:
        self.engine = engine

    def add_task(self, title: str, description: str = "", priority: str = "medium", due_date: Optional[str] = None) -> int:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO task_reminders (title, description, priority, due_date)
                VALUES (?, ?, ?, ?)
                """,
                (title, description, priority, due_date)
            )
            conn.commit()
            return cursor.lastrowid or 0

    def list_tasks(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            if status:
                cursor.execute(
                    "SELECT * FROM task_reminders WHERE status = ? ORDER BY id DESC",
                    (status,)
                )
            else:
                cursor.execute("SELECT * FROM task_reminders ORDER BY id DESC")
            return [dict(row) for row in cursor.fetchall()]

    def complete_task(self, task_id: int) -> bool:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE task_reminders
                SET status = 'completed', completed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (task_id,)
            )
            conn.commit()
            return cursor.rowcount > 0


class AuditLogRepository:
    """Persistent security and device-action audit log repository."""

    def __init__(self, engine: DatabaseEngine = db_engine) -> None:
        self.engine = engine

    def log_action(
        self,
        action_id: str,
        action_name: str,
        parameters: Dict[str, Any],
        permission_level: str,
        allowed: bool,
        message: str = "",
        source: str = "desktop",
        control_mode: str = "assisted",
        verified: bool = False,
        status: str = "logged",
    ) -> int:
        params_json = json.dumps(parameters, default=str)
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO audit_logs (
                    action_id, action_name, source, control_mode,
                    parameters_json, permission_level, allowed, verified, status, message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action_id,
                    action_name,
                    source,
                    control_mode,
                    params_json,
                    permission_level,
                    1 if allowed else 0,
                    1 if verified else 0,
                    status,
                    message,
                ),
            )
            conn.commit()
            return cursor.lastrowid or 0

    def list_recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            rows = []
            for r in cursor.fetchall():
                item = dict(r)
                item["allowed"] = bool(item.get("allowed"))
                item["verified"] = bool(item.get("verified"))
                try:
                    item["parameters"] = json.loads(item.get("parameters_json") or "{}")
                except Exception:
                    item["parameters"] = {}
                rows.append(item)
            return rows


class PairedDeviceRepository:
    """Stores approved mobile/client devices using SHA-256 hashed tokens only."""

    def __init__(self, engine: DatabaseEngine = db_engine) -> None:
        self.engine = engine

    def upsert_device(self, device_id: str, device_name: str, token_hash: str, approved: bool = False) -> None:
        with self.engine.get_connection() as conn:
            conn.execute(
                """
                INSERT INTO paired_devices (device_id, device_name, token_hash, approved, last_seen_at)
                VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(device_id) DO UPDATE SET
                    device_name = excluded.device_name,
                    token_hash = excluded.token_hash,
                    approved = excluded.approved,
                    last_seen_at = CURRENT_TIMESTAMP
                """,
                (device_id, device_name, token_hash, 1 if approved else 0),
            )
            conn.commit()

    def get_by_token_hash(self, token_hash: str) -> Optional[Dict[str, Any]]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM paired_devices WHERE token_hash = ? AND approved = 1 LIMIT 1",
                (token_hash,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            conn.execute(
                "UPDATE paired_devices SET last_seen_at = CURRENT_TIMESTAMP WHERE id = ?",
                (row["id"],),
            )
            conn.commit()
            return dict(row)

    def list_devices(self) -> List[Dict[str, Any]]:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, device_id, device_name, approved, last_seen_at, created_at FROM paired_devices ORDER BY last_seen_at DESC"
            )
            rows = []
            for r in cursor.fetchall():
                item = dict(r)
                item["approved"] = bool(item.get("approved"))
                rows.append(item)
            return rows

    def revoke_device(self, device_id: str) -> bool:
        with self.engine.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE paired_devices SET approved = 0 WHERE device_id = ?", (device_id,))
            conn.commit()
            return cursor.rowcount > 0
