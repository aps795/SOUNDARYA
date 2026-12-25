"""Rule-based offline conversational fallback provider for SOUNDARYA."""

from __future__ import annotations
from typing import List, Dict, Optional
from app.ai.provider_base import BaseAIProvider


class RuleFallbackProvider(BaseAIProvider):
    """Provides offline conversational responses (English default, Hindi/Hinglish supported)."""

    def is_available(self) -> bool:
        return True

    def generate_response(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        history: Optional[List[Dict[str, str]]] = None,
        language: str = "English",
    ) -> str:
        p = prompt.lower().strip()
        lang = (language or "English").lower()

        if any(w in p for w in ["hello", "namaste", "hi", "hey", "salam", "good morning", "good evening"]):
            if lang == "hinglish":
                return "Namaste! Main Soundarya hoon. Bataiye, aaj hum kya execute karein?"
            if lang == "hindi":
                return "नमस्ते! मैं SOUNDARYA हूँ। बताइए, मैं आपकी क्या मदद कर सकती हूँ?"
            return "Hello! SOUNDARYA is online and ready. How can I help you today?"

        if any(w in p for w in ["who are you", "kaun ho", "tumhara naam", "your name", "introduce"]):
            if lang == "hinglish":
                return (
                    "Main hoon SOUNDARYA — aapka Personal AI Assistant. "
                    "Main apps launch kar sakti hoon, files manage kar sakti hoon, system monitor kar sakti hoon, "
                    "aur English, Hindi, ya Hinglish mein baat kar sakti hoon."
                )
            if lang == "hindi":
                return (
                    "मैं SOUNDARYA हूँ — आपकी निजी AI सहायक। मैं ऐप्स खोल सकती हूँ, फ़ाइलें बना और खोज सकती हूँ, "
                    "और सिस्टम की स्थिति बता सकती हूँ।"
                )
            return (
                "I am SOUNDARYA — your personal AI assistant. "
                "I can launch and automate applications, create and search files, monitor system health, "
                "manage personal memory, and communicate in English, Hindi, or Hinglish."
            )

        if any(w in p for w in ["kaise ho", "how are you", "sab theek"]):
            if lang == "hinglish":
                return "Main bilkul theek hoon! Sabhi systems active hain. Bataiye kya karna hai?"
            return "All systems are operational and running smoothly. What would you like me to do?"

        if any(w in p for w in ["help", "madad", "kya kar sakti ho", "features", "what can you do"]):
            if lang == "hinglish":
                return (
                    "Aap mujhse ye sab karwa sakte hain:\n"
                    "1. Apps kholna: 'Chrome kholo', 'Open Visual Studio Code'\n"
                    "2. Files & Folders: 'Create a folder named My Projects on Desktop', 'Downloads open karo'\n"
                    "3. Coding automation: 'Open Visual Studio Code, create a new Python file named main.py, write a calculator program, and save it on my Desktop'\n"
                    "4. System status: 'System status batao', 'Show battery'\n"
                    "5. Memory & Tasks: 'Remember that ...', 'Show pending tasks'"
                )
            return (
                "Here is what I can do right now:\n"
                "1. Applications: 'Open Visual Studio Code', 'Open Chrome and search for Python tutorials'\n"
                "2. Files & Folders: 'Create a folder named My Projects on Desktop', 'Open my Downloads folder and find the latest PDF'\n"
                "3. Automation: 'Open Visual Studio Code, create a new Python file named main.py, write a calculator program, and save it on my Desktop'\n"
                "4. System Controls: 'Show system status', 'Take a screenshot', 'Open Settings', 'Set volume to 50%'\n"
                "5. Memory & Tasks: 'Remember that ...', 'Search notes for ...', 'Show pending tasks'"
            )

        if lang == "hinglish":
            return (
                f"Maine aapka message note kar liya: '{prompt}'. "
                "Online AI replies ke liye Settings/.env mein OpenAI ya Ollama configure karein."
            )
        return (
            f"I received your request: '{prompt}'. "
            "I am running in offline fallback mode right now — configure OpenAI or Ollama in Settings/.env for full AI answers."
        )
