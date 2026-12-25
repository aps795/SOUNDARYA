"""Unit tests for Phase 5 Hybrid AI Router, RAG context, and memory privacy guard."""

import unittest

from app.ai.hybrid_router import HybridAIRouter, build_system_prompt
from app.memory.memory_manager import MemoryManager, looks_sensitive


class _FailingProvider:
    model = "fail-model"

    def is_available(self) -> bool:
        return True

    def generate_response(self, prompt: str, system_prompt=None, history=None) -> str:
        raise RuntimeError("Network down")


class _RecordingProvider:
    def __init__(self, reply: str, model: str = "rec-model") -> None:
        self.reply = reply
        self.model = model
        self.last_system_prompt = ""

    def is_available(self) -> bool:
        return True

    def generate_response(self, prompt: str, system_prompt=None, history=None) -> str:
        self.last_system_prompt = system_prompt or ""
        return self.reply


class TestHybridAIRouterAndPrivacy(unittest.TestCase):
    def test_auto_fallback_when_primary_fails(self) -> None:
        ollama = _RecordingProvider("Local Ollama answer")
        router = HybridAIRouter(openai_provider=_FailingProvider(), ollama_provider=ollama)
        # Force OpenAI-first preference via order patch
        router._provider_order = lambda: [("openai", router.openai), ("ollama", router.ollama), ("fallback", router.fallback)]  # type: ignore

        text, provider = router.respond("Hello", language="English", rag_context="Secret doc note")
        self.assertEqual(text, "Local Ollama answer")
        self.assertEqual(provider, "ollama")
        self.assertIn("Secret doc note", ollama.last_system_prompt)

    def test_cloud_openai_does_not_receive_rag_without_permission(self) -> None:
        openai = _RecordingProvider("Cloud answer")
        router = HybridAIRouter(openai_provider=openai, ollama_provider=_FailingProvider())
        router._provider_order = lambda: [("openai", openai), ("fallback", router.fallback)]  # type: ignore

        _, provider = router.respond("Summarize", language="English", rag_context="PRIVATE_LOCAL_NOTE")
        self.assertEqual(provider, "openai")
        self.assertNotIn("PRIVATE_LOCAL_NOTE", openai.last_system_prompt)

        # Explicitly approved cloud RAG includes context
        router.respond("Summarize", language="English", rag_context="PRIVATE_LOCAL_NOTE", allow_cloud_rag=True)
        self.assertIn("PRIVATE_LOCAL_NOTE", openai.last_system_prompt)

    def test_system_prompt_includes_language(self) -> None:
        prompt = build_system_prompt(language="Hindi", rag_context="[Document: notes.txt] Hello")
        self.assertIn("Hindi", prompt)
        self.assertIn("notes.txt", prompt)

    def test_sensitive_memory_guard(self) -> None:
        self.assertTrue(looks_sensitive("my openai key is sk-1234567890abcdefghij"))
        self.assertTrue(looks_sensitive("password is supersecretpassword"))
        self.assertTrue(looks_sensitive("ghp_12345678901234567890abcd"))
        self.assertFalse(looks_sensitive("My project deadline is November 15"))

        mm = MemoryManager()
        with self.assertRaises(ValueError):
            mm.remember_fact("my password is verySecretValue123")


if __name__ == "__main__":
    unittest.main()
