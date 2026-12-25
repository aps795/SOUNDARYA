"""High-level Personal Memory, Privacy Guard, and RAG Context Manager for SOUNDARYA."""

from __future__ import annotations
import json
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.database.repositories import PersonalMemoryRepository, TaskRepository, UserProfileRepository
from app.memory.vector_store import vector_store

logger = logging.getLogger("Soundarya.Memory.Manager")

_SENSITIVE_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"),      # OpenAI-style key
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),         # GitHub classic PAT
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), # GitHub fine-grained PAT
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),             # AWS access key
    re.compile(r"\bpassword\s*(?:is|=|:)\s*\S+", re.IGNORECASE),
    re.compile(r"\bapi[_\s-]*key\s*(?:is|=|:)\s*\S+", re.IGNORECASE),
)


def looks_sensitive(text: str) -> bool:
    """Detect passwords, API keys, or access tokens that must not be stored as ordinary memory."""
    sample = text or ""
    return any(pat.search(sample) for pat in _SENSITIVE_PATTERNS)


class MemoryManager:
    """Manages personal knowledge, goals, facts, RAG context, and privacy operations."""

    def __init__(self) -> None:
        self.mem_repo = PersonalMemoryRepository()
        self.profile_repo = UserProfileRepository()
        self.task_repo = TaskRepository()
        self.vector_store = vector_store

    def remember_fact(self, content: str, category: str = "fact", title: Optional[str] = None) -> int:
        """Store an authorized non-sensitive fact or note in the SQLite database."""
        if looks_sensitive(content):
            raise ValueError(
                "Refused to store sensitive information (password, API key, or token) in ordinary personal memory."
            )
        t = title or content[:35]
        return self.mem_repo.add_memory(
            category=category,
            title=t,
            content=content,
            importance=4,
        )

    def ingest_document(self, file_path: str | Path) -> int:
        """Index a user-approved document into the local vector store."""
        return self.vector_store.ingest_document(file_path)

    def search(self, query: str) -> Dict[str, Any]:
        """Search across both structured personal memories and vectorized documents."""
        db_results = self.mem_repo.search_memories(query, limit=5)
        doc_results = self.vector_store.search(query, top_k=3)
        return {
            "structured_memories": db_results,
            "document_passages": doc_results,
        }

    def build_rag_context(self, query: str, max_items: int = 3) -> str:
        """Build a concise local context string with source citations for LLM prompts."""
        results = self.search(query)
        parts: List[str] = []
        for m in results.get("structured_memories", [])[:max_items]:
            parts.append(f"[Memory: {m['title']}] {m['content']}")
        for d in results.get("document_passages", [])[:max_items]:
            parts.append(f"[Document: {d['filename']}] {d['content'][:350]}")
        return "\n".join(parts)

    def export_all_data(self, export_path: str | Path) -> bool:
        """Export full database content to a clean, user-controlled JSON archive."""
        path = Path(export_path)
        data = {
            "exported_at": datetime.utcnow().isoformat(),
            "profile": self.profile_repo.get_profile(),
            "memories": self.mem_repo.list_memories(limit=1000),
            "tasks": self.task_repo.list_tasks(),
        }
        try:
            path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
            return True
        except Exception as e:
            logger.error(f"Export failed: {e}")
            return False

    def clear_all_personal_data(self) -> int:
        """Execute approved privacy wipe of all personal memories."""
        return self.mem_repo.clear_all()


# Global instance
memory_manager = MemoryManager()
