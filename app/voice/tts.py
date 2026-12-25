"""Text-to-Speech synthesis coordinator for SOUNDARYA.

Defaults to a clear, soft, and polite UK English female voice profile (`en-GB`):
  - Windows 11: Auto-selects installed UK female voice (Libby / Sonia / Hazel / Susan, en-GB).
  - macOS: Auto-selects installed UK female voice (Serena / Kate / Martha / Stephanie, falling back to Moira/Samantha).
  - Piper TTS: Uses configured local neural ONNX voice model when `piper` binary & model are set.
  - Safe stdin piping (no PowerShell quote injection) and immediate interruption via `stop()`.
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
from typing import Any, Dict, List, Optional

from app.core.config import config
from app.system.os_bridge import os_bridge

logger = logging.getLogger("Soundarya.Voice.TTS")

# Preferred UK English female voices (never picking male voices like Daniel/George/Arthur/Ryan)
UK_FEMALE_MAC_VOICES = ("Serena", "Kate", "Martha", "Stephanie", "Tessa", "Moira", "Samantha")
UK_FEMALE_WIN_VOICES = (
    "Microsoft Libby",
    "Microsoft Sonia",
    "Microsoft Hazel",
    "Microsoft Susan",
    "Microsoft Serena",
    "Microsoft Kate",
    "Libby",
    "Sonia",
    "Hazel",
    "Susan",
    "Serena",
    "Kate",
    "Google UK English Female",
)
MALE_VOICE_HINTS = (
    "daniel", "george", "arthur", "ryan", "oliver", "malcolm", "gordon",
    "rishi", "ravi", "prabhat", "madhur", "hemant", "david", "mark", "alex", "fred",
)

DEFAULT_SOFT_RATE = 165      # Calm, clear, unhurried words per minute
DEFAULT_SOFT_VOLUME = 0.88   # Gentle, pleasant volume


def clean_speech_text(text: str) -> str:
    """Strip markdown markers so speech output sounds smooth and clear."""
    cleaned = re.sub(r"[*_#`>]+", "", text or "")
    cleaned = re.sub(r"[◈•]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def select_best_macos_female_voice(available_lines: str) -> Optional[str]:
    """Pick the best installed UK female macOS voice (never choosing male voices like Daniel)."""
    installed: List[str] = []
    for line in (available_lines or "").splitlines():
        parts = line.split()
        if parts:
            installed.append(parts[0].strip())

    installed_lower = {name.lower(): name for name in installed}
    for candidate in UK_FEMALE_MAC_VOICES:
        if candidate.lower() in installed_lower:
            return installed_lower[candidate.lower()]

    # Fallback: any installed en_GB voice that is not a known male voice
    for line in (available_lines or "").splitlines():
        if "en_GB" in line and not any(m in line.lower() for m in MALE_VOICE_HINTS):
            parts = line.split()
            if parts:
                return parts[0].strip()
    return None


def _build_windows_sapi_script(sapi_rate: int, sapi_vol: int, explicit_voice: str = "") -> str:
    """Build a safe PowerShell script that selects a UK English female voice and reads text from stdin."""
    if explicit_voice:
        safe_explicit = explicit_voice.replace("'", "''")
        voice_block = f"try {{ $s.SelectVoice('{safe_explicit}') }} catch {{ }}"
    else:
        hints_ps = ",".join(f"'{h}'" for h in UK_FEMALE_WIN_VOICES)
        voice_block = (
            f"$preferred = @({hints_ps}); "
            "$voices = $s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo }; "
            "$picked = $null; "
            "foreach ($p in $preferred) { "
            "  $match = $voices | Where-Object { $_.Name -like ('*' + $p + '*') } | Select-Object -First 1; "
            "  if ($match) { $picked = $match.Name; break } "
            "}; "
            "if (-not $picked) { "
            "  $match = $voices | Where-Object { $_.Culture.Name -eq 'en-GB' -and $_.Gender -eq 'Female' } | Select-Object -First 1; "
            "  if ($match) { $picked = $match.Name } "
            "}; "
            "if (-not $picked) { "
            "  $match = $voices | Where-Object { $_.Gender -eq 'Female' } | Select-Object -First 1; "
            "  if ($match) { $picked = $match.Name } "
            "}; "
            "if ($picked) { $s.SelectVoice($picked) }"
        )
    return (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"{voice_block}; "
        f"$s.Rate = {sapi_rate}; $s.Volume = {sapi_vol}; "
        "$text = [Console]::In.ReadToEnd(); $s.Speak($text)"
    )


class TextToSpeechEngine:
    """Manages clear, soft, polite UK English female speech synthesis with safe interruption."""

    def __init__(self) -> None:
        self.enabled = config.voice_output_enabled
        self.voice_profile: str = str(
            os.getenv("VOICE_PROFILE") or config.get_setting("voice", "voice_profile", "uk_female_soft")
        )
        self.preferred_locale: str = str(
            os.getenv("VOICE_LOCALE") or config.get_setting("voice", "preferred_locale", "en-GB")
        )
        self.rate: int = int(os.getenv("VOICE_RATE") or config.get_setting("voice", "speech_rate", DEFAULT_SOFT_RATE))
        self.volume: float = float(
            os.getenv("VOICE_VOLUME") or config.get_setting("voice", "speech_volume", DEFAULT_SOFT_VOLUME)
        )
        self.voice_name: str = os.getenv("VOICE_NAME", "") or str(config.get_setting("voice", "voice_name", ""))
        self.piper_model_path: str = os.getenv("PIPER_MODEL_PATH", "")
        self.lock = threading.Lock()
        self._is_speaking = False
        self._active_process: Optional[subprocess.Popen[Any]] = None
        self._detected_voice: Optional[str] = None

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    def resolve_voice_name(self) -> str:
        """Resolve explicit voice name or auto-select the best installed Indian female voice."""
        if self.voice_name:
            return self.voice_name
        if self._detected_voice:
            return self._detected_voice
        if os_bridge.is_mac and shutil.which("say"):
            try:
                out = subprocess.check_output(["say", "-v", "?"], text=True, timeout=3, stderr=subprocess.DEVNULL)
                chosen = select_best_macos_female_voice(out)
                if chosen:
                    self._detected_voice = chosen
                    return chosen
            except Exception:
                pass
        return ""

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
            self._detected_voice = None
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
            "voice_profile": self.voice_profile,
            "preferred_locale": self.preferred_locale,
            "active_engine": active_engine,
            "selected_voice": self.resolve_voice_name() or "auto (uk female)",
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
                        self._run_process(
                            [piper_bin, "--model", self.piper_model_path, "--output_file", wav_path],
                            stdin_text=cleaned,
                        )
                        if os_bridge.is_mac and shutil.which("afplay"):
                            self._run_process(["afplay", "-v", str(self.volume), wav_path])
                        elif os_bridge.is_windows:
                            ps_play = "(New-Object Media.SoundPlayer ([Console]::In.ReadToEnd().Trim())).PlaySync()"
                            self._run_process(["powershell", "-NoProfile", "-Command", ps_play], stdin_text=wav_path)
                        elif shutil.which("aplay"):
                            self._run_process(["aplay", wav_path])
                        return
                    finally:
                        Path(wav_path).unlink(missing_ok=True)

                # 2. Native OS speech synthesis (Indian female, clear, soft, polite)
                if os_bridge.is_mac and shutil.which("say"):
                    chosen_voice = self.resolve_voice_name()
                    cmd = ["say", "-r", str(self.rate)]
                    if chosen_voice:
                        cmd.extend(["-v", chosen_voice])
                    cmd.append(cleaned)
                    self._run_process(cmd)
                elif os_bridge.is_windows and shutil.which("powershell"):
                    sapi_rate = max(-10, min(10, int((self.rate - 180) / 15)))
                    sapi_vol = int(round(self.volume * 100))
                    ps_cmd = _build_windows_sapi_script(sapi_rate, sapi_vol, self.voice_name)
                    self._run_process(
                        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                        stdin_text=cleaned,
                    )
                elif shutil.which("espeak"):
                    # Prefer UK English female voice variant if available
                    self._run_process([
                        "espeak",
                        "-v", "en-gb+f3",
                        "-s", str(self.rate),
                        "-p", "54",
                        "-a", str(int(self.volume * 170)),
                        cleaned,
                    ])
            except Exception as e:
                logger.error(f"TTS vocalization failed: {e}")
            finally:
                self._active_process = None
                self._is_speaking = False


# Global instance
tts_engine = TextToSpeechEngine()
