"""Hybrid AI Provider Router (OpenAI <-> Ollama <-> Offline Fallback) with auto-fallback."""

from __future__ import annotations
import logging
from typing import Any, Dict, List, Optional, Tuple

from app.ai.ollama_provider import OllamaProvider
from app.ai.openai_provider import OpenAIProvider
from app.ai.rule_fallback_provider import RuleFallbackProvider
from app.core.config import config

logger = logging.getLogger("Soundarya.AI.Hybrid")


def build_system_prompt(language: str = "English", rag_context: str = "") -> str:
    """Create a concise system prompt respecting the selected response language."""
    base = (
        "You are SOUNDARYA, a warm, calm, clear, and polite personal AI assistant "
        "with a gentle, respectful Indian English tone. "
        f"Always respond clearly and politely in {language}. "
        "Never claim you performed a computer action unless verified by a tool. "
        "Never fabricate personal memories or documents."
    )
    if rag_context.strip():
        base += f"\n\nGrounded local context (cite filenames when referencing documents):\n{rag_context.strip()}"
    return base


class HybridAIRouter:
    """Selects the best configured AI provider and falls back automatically on failure."""

    def __init__(
        self,
        openai_provider: Optional[OpenAIProvider] = None,
        ollama_provider: Optional[OllamaProvider] = None,
        fallback_provider: Optional[RuleFallbackProvider] = None,
    ) -> None:
        self.openai = openai_provider or OpenAIProvider()
        self.ollama = ollama_provider or OllamaProvider()
        self.fallback = fallback_provider or RuleFallbackProvider()
        self.last_provider_used: str = "fallback"

    def _provider_order(self) -> List[Tuple[str, Any]]:
        pref = (config.ai_provider or "fallback").lower().strip()
        if pref == "openai":
            return [("openai", self.openai), ("ollama", self.ollama), ("fallback", self.fallback)]
        if pref == "ollama":
            return [("ollama", self.ollama), ("openai", self.openai), ("fallback", self.fallback)]
        return [("fallback", self.fallback), ("ollama", self.ollama), ("openai", self.openai)]

    def get_status(self) -> Dict[str, Any]:
        return {
            "configured_provider": config.ai_provider,
            "last_provider_used": self.last_provider_used,
            "openai_configured": self.openai.is_available(),
            "ollama_model": self.ollama.model,
            "openai_model": self.openai.model,
        }

    def respond(
        self,
        prompt: str,
        language: str = "English",
        history: Optional[List[Dict[str, str]]] = None,
        rag_context: str = "",
        allow_cloud_rag: bool = False,
    ) -> Tuple[str, str]:
        """Generate a response with automatic fallback.

        Privacy guarantee: personal `rag_context` is passed to local providers (Ollama/fallback),
        and is NEVER sent to cloud OpenAI unless `allow_cloud_rag=True`.
        Returns (reply_text, provider_name).
        """
        for name, provider in self._provider_order():
            try:
                if not provider.is_available():
                    continue
                if name == "fallback":
                    text = provider.generate_response(prompt=prompt, history=history, language=language)
                else:
                    # Privacy: strip local personal context before calling cloud OpenAI unless approved
                    ctx = rag_context if (name != "openai" or allow_cloud_rag) else ""
                    sys_prompt = build_system_prompt(language=language, rag_context=ctx)
                    text = provider.generate_response(prompt=prompt, system_prompt=sys_prompt, history=history)
                self.last_provider_used = name
                return text, name
            except Exception as e:
                logger.warning(f"Provider '{name}' failed, falling back to next option: {e}")

        self.last_provider_used = "fallback"
        return self.fallback.generate_response(prompt=prompt, language=language), "fallback"


# Global instance
hybrid_router = HybridAIRouter()
