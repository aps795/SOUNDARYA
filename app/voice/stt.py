"""Speech-to-Text audio transcription engine for SOUNDARYA.

Supports:
  1. faster-whisper (local, offline, English + Hindi) when installed.
  2. SpeechRecognition (Google Web Speech API, en-US / hi-IN / en-IN) as optional fallback.
Never pretends a microphone capture succeeded if required packages are missing.
"""

from __future__ import annotations
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger("Soundarya.Voice.STT")

try:
    from faster_whisper import WhisperModel  # type: ignore
    HAS_FASTER_WHISPER = True
except ImportError:
    WhisperModel = None
    HAS_FASTER_WHISPER = False

try:
    import speech_recognition as sr  # type: ignore
    HAS_SR = True
except ImportError:
    sr = None
    HAS_SR = False


def language_to_whisper_code(language: str) -> Optional[str]:
    """Map SOUNDARYA language setting to Whisper ISO code (None = auto-detect for Hinglish)."""
    lang = (language or "English").strip().lower()
    if lang == "english":
        return "en"
    if lang == "hindi":
        return "hi"
    return None  # Auto-detect Hindi/English mixed speech (Hinglish)


def language_to_sr_locale(language: str) -> str:
    """Map SOUNDARYA language setting to SpeechRecognition locale."""
    lang = (language or "English").strip().lower()
    if lang == "hindi":
        return "hi-IN"
    if lang == "hinglish":
        return "en-IN"
    return "en-US"


class SpeechToTextEngine:
    """Captures microphone input and transcribes audio with honest backend status."""

    def __init__(self, preferred_engine: str = "auto", whisper_model_size: str = "base") -> None:
        self.preferred_engine = (os.getenv("SOUNDARYA_STT_ENGINE") or preferred_engine).lower()
        self.whisper_model_size = os.getenv("WHISPER_MODEL_SIZE") or whisper_model_size
        self._whisper_model: Any = None
        self.recognizer = sr.Recognizer() if HAS_SR else None
        if self.recognizer:
            self.recognizer.energy_threshold = 400
            self.recognizer.dynamic_energy_threshold = True

    def get_status(self) -> Dict[str, Any]:
        active = "none"
        if self.preferred_engine == "faster-whisper" and HAS_FASTER_WHISPER:
            active = "faster-whisper"
        elif self.preferred_engine == "speech_recognition" and HAS_SR:
            active = "speech_recognition"
        elif HAS_FASTER_WHISPER:
            active = "faster-whisper"
        elif HAS_SR:
            active = "speech_recognition"
        return {
            "available": active != "none",
            "active_engine": active,
            "faster_whisper_installed": HAS_FASTER_WHISPER,
            "speech_recognition_installed": HAS_SR,
            "whisper_model_size": self.whisper_model_size,
        }

    def is_available(self) -> bool:
        return bool(self.get_status()["available"])

    def _get_whisper_model(self) -> Any:
        if self._whisper_model is None and HAS_FASTER_WHISPER:
            logger.info(f"Loading faster-whisper model '{self.whisper_model_size}' (CPU int8)...")
            self._whisper_model = WhisperModel(self.whisper_model_size, device="cpu", compute_type="int8")
        return self._whisper_model

    def transcribe_file(self, audio_path: str | Path, language: str = "English") -> Optional[str]:
        """Transcribe a WAV/MP3/FLAC file using faster-whisper or SpeechRecognition."""
        path = Path(audio_path)
        if not path.exists():
            logger.warning(f"Audio file not found: {path}")
            return None

        status = self.get_status()
        engine = status["active_engine"]
        if engine == "faster-whisper":
            try:
                model = self._get_whisper_model()
                lang_code = language_to_whisper_code(language)
                segments, _ = model.transcribe(str(path), language=lang_code, beam_size=1)
                text = " ".join(seg.text.strip() for seg in segments).strip()
                return text or None
            except Exception as e:
                logger.error(f"faster-whisper transcription failed: {e}")
                return None

        if engine == "speech_recognition" and self.recognizer:
            try:
                with sr.AudioFile(str(path)) as source:
                    audio = self.recognizer.record(source)
                return self.recognizer.recognize_google(audio, language=language_to_sr_locale(language))
            except Exception as e:
                logger.error(f"SpeechRecognition file transcription failed: {e}")
                return None

        logger.warning("No STT engine installed (install faster-whisper or SpeechRecognition).")
        return None

    def transcribe_from_mic(self, timeout_sec: float = 5.0, language: str = "English") -> Optional[str]:
        """Record audio from active microphone and transcribe to text."""
        if not HAS_SR or not self.recognizer:
            logger.warning("Microphone capture requires SpeechRecognition + PyAudio.")
            return None

        try:
            with sr.Microphone() as source:
                logger.info("Listening for audio input...")
                self.recognizer.adjust_for_ambient_noise(source, duration=0.4)
                audio = self.recognizer.listen(source, timeout=timeout_sec, phrase_time_limit=12.0)

                if HAS_FASTER_WHISPER and self.preferred_engine in ("auto", "faster-whisper"):
                    import tempfile
                    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                        tmp.write(audio.get_wav_data())
                        tmp_path = Path(tmp.name)
                    try:
                        return self.transcribe_file(tmp_path, language=language)
                    finally:
                        tmp_path.unlink(missing_ok=True)

                locale = language_to_sr_locale(language)
                text = self.recognizer.recognize_google(audio, language=locale)
                logger.info(f"Transcribed audio ({locale}): '{text}'")
                return text
        except sr.WaitTimeoutError:
            logger.info("Microphone timed out waiting for speech.")
            return None
        except sr.UnknownValueError:
            logger.info("Speech was unintelligible.")
            return None
        except Exception as e:
            logger.error(f"STT transcription failure: {e}")
            return None


# Global instance
stt_engine = SpeechToTextEngine()
