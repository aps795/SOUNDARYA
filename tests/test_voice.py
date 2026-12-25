"""Unit tests for Phase 3 Voice Integration (wake word, STT/TTS status, interruption)."""

import unittest

from app.core.security import security_engine
from app.voice.stt import SpeechToTextEngine, language_to_sr_locale, language_to_whisper_code
from app.voice.tts import (
    TextToSpeechEngine,
    _build_windows_sapi_script,
    clean_speech_text,
    select_best_macos_female_voice,
)
from app.voice.voice_controller import VoiceController
from app.voice.wake_word import WakeWordDetector


class TestWakeWordDetector(unittest.TestCase):
    def setUp(self) -> None:
        self.detector = WakeWordDetector("soundarya")

    def test_english_wake_phrase_extraction(self) -> None:
        ok, cmd = self.detector.detect_and_extract("Hey SOUNDARYA, open Visual Studio Code")
        self.assertTrue(ok)
        self.assertEqual(cmd, "open Visual Studio Code")

    def test_hinglish_and_hindi_wake_phrases(self) -> None:
        ok1, cmd1 = self.detector.detect_and_extract("Suno soundarya, Chrome kholo")
        self.assertTrue(ok1)
        self.assertEqual(cmd1, "Chrome kholo")

        ok2, _ = self.detector.detect_and_extract("हे सौंदर्य समय बताओ")
        self.assertTrue(ok2)

    def test_ignores_unrelated_speech(self) -> None:
        ok, cmd = self.detector.detect_and_extract("what is the weather tomorrow")
        self.assertFalse(ok)
        self.assertEqual(cmd, "")

    def test_interrupt_stop_phrases(self) -> None:
        self.assertTrue(self.detector.is_interrupt_stop("SOUNDARYA STOP"))
        self.assertTrue(self.detector.is_interrupt_stop("stop speaking!"))
        self.assertFalse(self.detector.is_interrupt_stop("open settings"))


class TestSTTTTSAndController(unittest.TestCase):
    def tearDown(self) -> None:
        security_engine.reset_emergency_stop()

    def test_language_mappings(self) -> None:
        self.assertEqual(language_to_whisper_code("English"), "en")
        self.assertEqual(language_to_whisper_code("Hindi"), "hi")
        self.assertIsNone(language_to_whisper_code("Hinglish"))

        self.assertEqual(language_to_sr_locale("English"), "en-US")
        self.assertEqual(language_to_sr_locale("Hindi"), "hi-IN")
        self.assertEqual(language_to_sr_locale("Hinglish"), "en-IN")

    def test_stt_status_is_honest(self) -> None:
        engine = SpeechToTextEngine()
        status = engine.get_status()
        self.assertIn("active_engine", status)
        self.assertIn("faster_whisper_installed", status)
        self.assertIn("speech_recognition_installed", status)

    def test_tts_clean_and_configure_clamping(self) -> None:
        self.assertEqual(clean_speech_text("**Hello** `world` #1"), "Hello world 1")
        tts = TextToSpeechEngine()
        status = tts.configure(rate=999, volume=5.0, voice_name="Samantha")
        self.assertEqual(status["rate"], 320)
        self.assertEqual(status["volume"], 1.0)
        self.assertEqual(status["voice_name"], "Samantha")

    def test_controller_wake_word_and_stop_interrupt(self) -> None:
        received = []
        stopped = []
        ctrl = VoiceController()
        ctrl.set_callback(received.append)
        ctrl.set_stop_callback(lambda: stopped.append(True))

        # Without wake word in continuous mode -> ignored
        self.assertIsNone(ctrl.handle_transcribed_text("random background talk", require_wake_word=True))
        self.assertEqual(received, [])

        # With wake word -> dispatches command without wake phrase
        out = ctrl.handle_transcribed_text("Hey SOUNDARYA, open Chrome", require_wake_word=True)
        self.assertEqual(out, "open Chrome")
        self.assertEqual(received, ["open Chrome"])

        # Voice STOP -> interrupts and triggers emergency stop
        res = ctrl.handle_transcribed_text("SOUNDARYA STOP", require_wake_word=True)
        self.assertEqual(res, "STOP")
        self.assertTrue(security_engine.is_stopped())
        self.assertEqual(stopped, [True])

    def test_controller_status_shape(self) -> None:
        ctrl = VoiceController()
        status = ctrl.get_status()
        for key in ("muted", "listening", "continuous_mode", "language", "wake_word", "stt", "tts"):
            self.assertIn(key, status)

    def test_indian_female_soft_voice_selection(self) -> None:
        sample_mac = (
            "Rishi               en_IN    # Hi my name is Rishi\n"
            "Lekha               hi_IN    # Hi my name is Lekha\n"
            "Samantha            en_US    # Hi my name is Samantha\n"
        )
        # Must pick Indian female Lekha and skip male Rishi
        self.assertEqual(select_best_macos_female_voice(sample_mac), "Lekha")

        sample_with_veena = "Veena               en_IN    # Hi my name is Veena\n" + sample_mac
        self.assertEqual(select_best_macos_female_voice(sample_with_veena), "Veena")

        win_script = _build_windows_sapi_script(-1, 88)
        self.assertIn("Microsoft Neerja", win_script)
        self.assertIn("Microsoft Heera", win_script)
        self.assertIn("Microsoft Swara", win_script)
        self.assertIn("[Console]::In.ReadToEnd()", win_script)

        tts = TextToSpeechEngine()
        status = tts.get_status()
        self.assertEqual(status["voice_profile"], "indian_female_soft")
        self.assertEqual(status["preferred_locale"], "en-IN")
        self.assertEqual(status["rate"], 165)
        self.assertEqual(status["volume"], 0.88)


if __name__ == "__main__":
    unittest.main()
