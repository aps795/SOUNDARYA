"""Task and schedule management plugin for SOUNDARYA."""

from __future__ import annotations
from typing import Dict, Any
from app.core.i18n import get_message
from app.core.state import PermissionLevel, ExecutionResult
from app.plugins.base_plugin import BasePlugin
from app.database.repositories import TaskRepository


class TaskListPlugin(BasePlugin):
    @property
    def name(self) -> str:
        return "task:list"

    @property
    def description(self) -> str:
        return "Retrieves today's schedule and pending tasks."

    @property
    def required_permission(self) -> PermissionLevel:
        return PermissionLevel.LEVEL_1

    def execute(self, params: Dict[str, Any]) -> ExecutionResult:
        lang = params.get("language", "English")
        repo = TaskRepository()
        tasks = repo.list_tasks(status="pending")
        if tasks:
            task_titles = "\n".join([f"• {t['title']}" for t in tasks[:5]])
            msg = get_message("tasks_header", language=lang, items=task_titles)
        else:
            msg = get_message("tasks_empty", language=lang)

        return ExecutionResult(success=True, message=msg, data={"tasks": tasks})


class TaskAddPlugin(BasePlugin):
    @property
    def name(self) -> str:
        return "task:add"

    @property
    def description(self) -> str:
        return "Adds a new task or reminder."

    @property
    def required_permission(self) -> PermissionLevel:
        return PermissionLevel.LEVEL_1

    def execute(self, params: Dict[str, Any]) -> ExecutionResult:
        title = params.get("title", "").strip()
        lang = params.get("language", "English")
        if not title:
            return ExecutionResult(success=False, message="Task title cannot be empty.")

        repo = TaskRepository()
        task_id = repo.add_task(title=title)
        return ExecutionResult(
            success=True,
            message=get_message("task_added", language=lang, title=title),
            data={"task_id": task_id}
        )
