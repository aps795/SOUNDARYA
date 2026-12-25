"""Personal Notes and Memory management plugin for SOUNDARYA."""

from __future__ import annotations
from typing import Dict, Any
from app.core.i18n import get_message
from app.core.state import PermissionLevel, ExecutionResult
from app.plugins.base_plugin import BasePlugin
from app.memory.memory_manager import memory_manager


class MemorySearchPlugin(BasePlugin):
    @property
    def name(self) -> str:
        return "memory:search"

    @property
    def description(self) -> str:
        return "Searches private personal notes and facts database."

    @property
    def required_permission(self) -> PermissionLevel:
        return PermissionLevel.LEVEL_1

    def execute(self, params: Dict[str, Any]) -> ExecutionResult:
        query = params.get("query", "").strip()
        lang = params.get("language", "English")
        if not query:
            return ExecutionResult(success=False, message="Please specify what to search for in notes.")

        results = memory_manager.search(query)
        structured = results.get("structured_memories", [])
        docs = results.get("document_passages", [])

        if structured:
            first = structured[0]
            msg = get_message("memory_found", language=lang, title=first["title"], content=first["content"])
        elif docs:
            first_doc = docs[0]
            msg = get_message("memory_doc_found", language=lang, filename=first_doc["filename"], content=first_doc["content"][:150])
        else:
            msg = get_message("memory_not_found", language=lang, query=query)

        return ExecutionResult(success=True, message=msg, data=results)


class MemoryAddPlugin(BasePlugin):
    @property
    def name(self) -> str:
        return "memory:add"

    @property
    def description(self) -> str:
        return "Saves an approved fact or note to personal memory."

    @property
    def required_permission(self) -> PermissionLevel:
        return PermissionLevel.LEVEL_1

    def execute(self, params: Dict[str, Any]) -> ExecutionResult:
        content = params.get("content", "").strip()
        category = params.get("category", "note")
        title = params.get("title", content[:30])
        lang = params.get("language", "English")

        if not content:
            return ExecutionResult(success=False, message="Memory content cannot be empty.")

        try:
            mem_id = memory_manager.remember_fact(content=content, category=category, title=title)
        except ValueError as e:
            return ExecutionResult(success=False, message=str(e))
        return ExecutionResult(
            success=True,
            message=get_message("memory_saved", language=lang),
            data={"memory_id": mem_id}
        )
