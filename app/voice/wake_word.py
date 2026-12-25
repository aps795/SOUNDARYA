"""Offline wake-phrase and voice-interruption detector for SOUNDARYA."""

from __future__ import annotations
import re
from typing import Tuple

DEFAULT_WAKE_PHRASES = (
    "hey soundarya",
    "hi soundarya",
    "hello soundarya",
    "ok soundarya",
    "okay soundarya",
    "suno soundarya",
    "soundarya",
    "हे सौंदर्य",
    "सौंदर्य",
)

INTERRUPT_STOP_PHRASES = (
    "soundarya stop",
    "stop soundarya",
    "emergency stop",
    "halt automation",
    "stop speaking",
    "be quiet",
    "stop listening",
)


class WakeWordDetector:
    """Detects wake phrases and stop/interrupt commands in English, Hindi, and Hinglish."""

    def __init__(self, wake_word: str = "soundarya") -> None:
        self.wake_word = wake_word.strip().lower() or "soundarya"
        phrases = list(DEFAULT_WAKE_PHRASES)
        if self.wake_word not in phrases:
            phrases.insert(0, f"hey {self.wake_word}")
            phrases.insert(1, self.wake_word)
        # Match longer phrases first so "hey soundarya" strips cleanly before "soundarya"
        phrases.sort(key=len, reverse=True)
        escaped = [re.escape(p) for p in phrases]
        self._wake_pattern = re.compile(
            r"^\s*(?:" + "|".join(escaped) + r")[,:.\s]*(.*)$",
            flags=re.IGNORECASE,
        )

    def detect_and_extract(self, text: str) -> Tuple[bool, str]:
        """Return (wake_detected, command_after_wake_phrase)."""
        raw = (text or "").strip()
        if not raw:
            return False, ""
        match = self._wake_pattern.match(raw)
        if match:
            return True, match.group(1).strip()
        return False, ""

    def is_interrupt_stop(self, text: str) -> bool:
        """Return True when the user asks SOUNDARYA to stop immediately."""
        normalized = re.sub(r"[,!.?]+", "", (text or "").strip().lower()).strip()
        return normalized in INTERRUPT_STOP_PHRASES or normalized == f"{self.wake_word} stop"


wake_detector = WakeWordDetector()
