# SOUNDARYA — Windows 11 Installation, Packaging & Troubleshooting Guide

Beginner-friendly step-by-step guide to install, run, package, and pair **SOUNDARYA** on a Windows 11 laptop.

---

## 1. One-Click Windows 11 Setup

1. Install **Python 3.12+** from https://www.python.org/downloads/  
   - **Important:** Check **"Add Python to PATH"** during installation.
2. Open the `SOUNDARYA` project folder.
3. Double-click **`scripts\setup_windows.bat`**.
   - Creates `venv\`
   - Installs all desktop dependencies from `requirements-desktop.txt`
   - Copies `.env.example` → `.env`
   - Initializes `data\soundarya.db`
   - Runs the automated test suite

---

## 2. Starting SOUNDARYA

- **Web HUD + Local Device Agent (recommended):** Double-click **`scripts\start_soundarya.bat`**.
  - Local Device Agent listens securely on `http://127.0.0.1:8765`.
  - Web HUD opens at `http://127.0.0.1:8080`.
- **Desktop GUI (PySide6):**
  ```powershell
  venv\Scripts\activate
  python main.py
  ```
- **Terminal / CLI mode:**
  ```powershell
  python main.py --cli
  ```

---

## 3. Optional Upgrades

### A. Hybrid AI (OpenAI + Local Ollama)
Edit `.env`:
- **OpenAI (cloud):**
  ```env
  AI_PROVIDER=openai
  OPENAI_API_KEY=sk-your-key-here
  OPENAI_MODEL=gpt-4o-mini
  ```
  *(Privacy note: personal notes and documents are NEVER uploaded to OpenAI unless explicitly enabled.)*
- **Ollama (local offline LLM):**
  1. Install Ollama from https://ollama.com
  2. Run `ollama pull llama3:8b`
  3. Set in `.env`:
     ```env
     AI_PROVIDER=ollama
     OLLAMA_BASE_URL=http://localhost:11434
     OLLAMA_MODEL=llama3:8b
     ```
- If OpenAI or Ollama fails or is offline, SOUNDARYA automatically falls back to the next available provider.

### B. Local Offline Voice (`faster-whisper` + `Piper`)
```powershell
venv\Scripts\activate
pip install faster-whisper piper-tts PyAudio
```
Optional `.env` settings:
```env
SOUNDARYA_STT_ENGINE=faster-whisper
WHISPER_MODEL_SIZE=base
PIPER_MODEL_PATH=C:\path\to\en_US-lessac-medium.onnx
```

### C. Windows Volume Control (optional)
```powershell
pip install pycaw comtypes
```

---

## 4. Packaging a Windows Executable (`.exe`)

1. Double-click **`scripts\build_windows_exe.bat`**.
2. Output folder: `dist\SOUNDARYA\SOUNDARYA.exe`.
3. To create a single setup installer wizard, wrap `dist\SOUNDARYA\` using **Inno Setup** (https://jrsoftware.org/isinfo.php).

---

## 5. Android Companion App (`SOUNDARYA MOBILE`)

See [`android/README.md`](../android/README.md) for building `app-debug.apk` in Android Studio and pairing securely over **Tailscale HTTPS**.

---

## 6. Troubleshooting

| Problem | Fix |
| :--- | :--- |
| `python is not recognized` | Reinstall Python 3.12+ and check **"Add Python to PATH"**. |
| `PySide6` fails to open | Run `scripts\start_soundarya.bat` to use the Web HUD, or `pip install PySide6`. |
| `pyautogui` missing for typing/clicks | Run `pip install pyautogui` inside `venv`. |
| `"Application not found in registry"` | Open **App Registry → Rescan Apps**, or install the app in Program Files / Start Menu. |
| `"Emergency STOP is active"` | Click **RESUME** in the Web HUD top bar or Settings tab. |
| Mobile app says `"Laptop: Unreachable"` | Confirm `python -m app.agent.agent_server` is running and your HTTPS tunnel (e.g. Tailscale Serve) points to `http://127.0.0.1:8765`. |
| Microphone does not transcribe | Check Windows **Settings → Privacy & Security → Microphone**, or install `PyAudio` + `faster-whisper`. |
| Tests fail with `sqlite3` lock | Close any running SOUNDARYA server/GUI windows and re-run `python -m unittest discover -s tests`. |
