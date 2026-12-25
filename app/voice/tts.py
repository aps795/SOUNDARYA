"""Text-to-Speech synthesis coordinator for SOUNDARYA.

Supports:
  - Piper TTS (local offline neural TTS) when `piper` binary & model are configured.
  - Native OS speech synthesis (Windows System.Speech via safe stdin, macOS `say`, Linux `espeak`).
  - Immediate voice interruption (`stop()`) and configurable rate/volume/voice.
"""

from __future__ import annotations
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from app.core.config import config
from app.system.os_bridge import os_bridge

logger = logging.getLogger("Soundarya.Voice.TTS")


def clean_speech_text(text: str) -> str:
    """Strip markdown markers so speech output sounds natural."""
    cleaned = re.sub(r"[*_#`>]+", "", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class TextToSpeechEngine:
    """Manages local speech synthesis with safe process handling and interruption."""

    def __init__(self) -> None:
        self.enabled = config.voice_output_enabled
        self.rate: int = int(os.getenv("VOICE_RATE") or config.get_setting("voice", "speech_rate", 180))
        self.volume: float = float(os.getenv("VOICE_VOLUME") or config.get_setting("voice", "speech_volume", 0.95))
        self.voice_name: str = os.getenv("VOICE_NAME", "")
        self.piper_model_path: str = os.getenv("PIPER_MODEL_PATH", "")
        self.lock = threading.Lock()
        self._is_speaking = False
        self._active_process: Optional[subprocess.Popen[Any]] = None

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    def configure(
        self,
        enabled: Optional[bool] = None,
        rate: Optional[int] = None,
        volume: Optional[float] = None,
        voice_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update speech settings with safe clamping."""
        if enabled is not None:
            self.enabled = bool(enabled)
        if rate is not None:
            self.rate = max(80, min(320, int(rate)))
        if volume is not None:
            self.volume = max(0.0, min(1.0, float(volume)))
        if voice_name is not None:
            self.voice_name = str(voice_name).strip()
        return self.get_status()

    def get_status(self) -> Dict[str, Any]:
        piper_bin = shutil.which("piper")
        piper_ready = bool(piper_bin and self.piper_model_path and Path(self.piper_model_path).exists())
        native_engine = "none"
        if os_bridge.is_mac and shutil.which("say"):
            native_engine = "macos_say"
        elif os_bridge.is_windows and shutil.which("powershell"):
            native_engine = "windows_sapi"
        elif shutil.which("espeak"):
            native_engine = "espeak"

        active_engine = "piper" if piper_ready else native_engine
        return {
            "enabled": self.enabled,
            "speaking": self._is_speaking,
            "active_engine": active_engine,
            "piper_ready": piper_ready,
            "rate": self.rate,
            "volume": self.volume,
            "voice_name": self.voice_name,
        }

    def stop(self) -> bool:
        """Immediately interrupt active speech synthesis."""
        proc = self._active_process
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                self._is_speaking = False
                return True
            except Exception as e:
                logger.error(f"Failed to interrupt TTS process: {e}")
        self._is_speaking = False
        return False

    def speak(self, text: str, non_blocking: bool = True) -> None:
        """Synthesize and vocalize the given text."""
        if not self.enabled or not text.strip():
            return
        if non_blocking:
            threading.Thread(target=self._synthesize_sync, args=(text,), daemon=True).start()
        else:
            self._synthesize_sync(text)

    def _run_process(self, cmd: list[str], stdin_text: Optional[str] = None) -> None:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if stdin_text is not None else None,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self._active_process = proc
        if stdin_text is not None and proc.stdin is not None:
            try:
                proc.stdin.write(stdin_text)
                proc.stdin.close()
            except BrokenPipeError:
                pass
        proc.wait()

    def _synthesize_sync(self, text: str) -> None:
        with self.lock:
            self._is_speaking = True
            try:
                cleaned = clean_speech_text(text)
                if not cleaned:
                    return

                # 1. Local Piper neural TTS (when binary and model are configured)
                piper_bin = shutil.which("piper")
                if piper_bin and self.piper_model_path and Path(self.piper_model_path).exists():
                    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                        wav_path = tmp.name
                    try:
                        self._run_process([piper_bin, "--model", self.piper_model_path, "--output_file", wav_path], stdin_text=cleaned)
                        if os_bridge.is_mac and shutil.which("afplay"):
                            self._run_process(["afplay", wav_path])
                        elif os_bridge.is_windows:
                            ps_play = "(New-Object Media.SoundPlayer ([Console]::In.ReadToEnd().Trim())).PlaySync()"
                            self._run_process(["powershell", "-NoProfile", "-Command", ps_play], stdin_text=wav_path)
                        elif shutil.which("aplay"):
                            self._run_process(["aplay", wav_path])
                        return
                    finally:
                        Path(wav_path).unlink(missing_ok=True)

                # 2. Native OS speech synthesis (injection-safe via stdin/argv)
                if os_bridge.is_mac and shutil.which("say"):
                    cmd = ["say", "-r", str(self.rate)]
                    if self.voice_name:
                        cmd.extend(["-v", self.voice_name])
                    cmd.append(cleaned)
                    self._run_process(cmd)
                elif os_bridge.is_windows and shutil.which("powershell"):
                    sapi_rate = max(-10, min(10, int((self.rate - 180) / 15)))
                    sapi_vol = int(round(self.volume * 100))
                    ps_cmd = (
                        "Add-Type -AssemblyName System.Speech; "
                        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                        f"$s.Rate = {sapi_rate}; $s.Volume = {sapi_vol}; "
                        "$text = [Console]::In.ReadToEnd(); $s.Speak($text)"
                    )
                    self._run_process(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd], stdin_text=cleaned)
                elif shutil.which("espeak"):
                    self._run_process(["espeak", "-s", str(self.rate), "-a", str(int(self.volume * 200)), cleaned])
            except Exception as e:
                logger.error(f"TTS vocalization failed: {e}")
            finally:
                self._active_process = None
                self._is_speaking = False


# Global instance
tts_engine = TextToSpeechEngine()
