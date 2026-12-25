"""Unified Voice Interaction Controller for SOUNDARYA."""

from __future__ import annotations
import logging
import threading
from typing import Any, Callable, Dict, Optional

from app.core.security import security_engine
from app.voice.stt import stt_engine
from app.voice.tts import tts_engine
from app.voice.wake_word import WakeWordDetector, wake_detector

logger = logging.getLogger("Soundarya.Voice.Controller")


class VoiceController:
    """Coordinates Push-to-Talk, explicit-consent Continuous Listening, wake phrase, and interruption."""

    def __init__(self, detector: Optional[WakeWordDetector] = None) -> None:
        self.detector = detector or wake_detector
        self.continuous_mode = False
        self.muted = False
        self.listening = False
        self.language = "English"
        self.on_speech_detected: Optional[Callable[[str], None]] = None
        self.on_interrupt_stop: Optional[Callable[[], None]] = None
        self._continuous_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def set_callback(self, callback: Callable[[str], None]) -> None:
        self.on_speech_detected = callback

    def set_stop_callback(self, callback: Callable[[], None]) -> None:
        self.on_interrupt_stop = callback

    def set_language(self, language: str) -> None:
        self.language = language or "English"

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        if self.muted:
            self.stop_all()
        logger.info(f"Microphone mute state: {self.muted}")
        return self.muted

    def stop_all(self) -> None:
        """Stop active speech output immediately and pause listening if active."""
        tts_engine.stop()
        self.listening = False
        if self.on_interrupt_stop:
            self.on_interrupt_stop()

    def handle_transcribed_text(self, text: str, require_wake_word: bool = False) -> Optional[str]:
        """Process transcribed text for interruption stop, wake phrase, and callback dispatch."""
        cleaned = (text or "").strip()
        if not cleaned:
            return None

        # Always honor voice STOP interruption immediately
        if self.detector.is_interrupt_stop(cleaned):
            logger.warning(f"Voice interrupt STOP detected: '{cleaned}'")
            tts_engine.stop()
            security_engine.trigger_emergency_stop()
            if self.on_interrupt_stop:
                self.on_interrupt_stop()
            return "STOP"

        command = cleaned
        if require_wake_word:
            triggered, remainder = self.detector.detect_and_extract(cleaned)
            if not triggered:
                return None
            command = remainder or cleaned

        if command and self.on_speech_detected:
            self.on_speech_detected(command)
        return command

    def start_push_to_talk(self) -> bool:
        """Initiate a single microphone capture session when unmuted."""
        if self.muted or self.listening or not stt_engine.is_available():
            return False

        def _capture() -> None:
            self.listening = True
            try:
                text = stt_engine.transcribe_from_mic(timeout_sec=5.0, language=self.language)
                if text:
                    self.handle_transcribed_text(text, require_wake_word=False)
            finally:
                self.listening = False

        threading.Thread(target=_capture, daemon=True).start()
        return True

    def enable_continuous_mode(self, enabled: bool) -> None:
        """Toggle continuous wake-phrase listening with explicit user consent."""
        self.continuous_mode = bool(enabled)
        if self.continuous_mode:
            self._stop_event.clear()
            self._continuous_thread = threading.Thread(target=self._continuous_worker, daemon=True)
            self._continuous_thread.start()
            logger.info("Continuous wake-phrase listening enabled.")
        else:
            self._stop_event.set()
            logger.info("Continuous voice listening stopped.")

    def _continuous_worker(self) -> None:
        while not self._stop_event.is_set():
            if self.muted or not stt_engine.is_available():
                self._stop_event.wait(0.5)
                continue
            self.listening = True
            try:
                text = stt_engine.transcribe_from_mic(timeout_sec=4.0, language=self.language)
            finally:
                self.listening = False
            if text:
                # Allow interrupting ongoing speech via "SOUNDARYA STOP"
                if self.detector.is_interrupt_stop(text):
                    self.handle_transcribed_text(text, require_wake_word=False)
                elif not tts_engine.is_speaking:
                    self.handle_transcribed_text(text, require_wake_word=True)

    def get_status(self) -> Dict[str, Any]:
        return {
            "muted": self.muted,
            "listening": self.listening,
            "continuous_mode": self.continuous_mode,
            "language": self.language,
            "wake_word": self.detector.wake_word,
            "stt": stt_engine.get_status(),
            "tts": tts_engine.get_status(),
        }


# Global instance
voice_controller = VoiceController()
