# SOUNDARYA MOBILE (Android Studio — Java)

Companion Android application for securely controlling your Windows 11 laptop through the **SOUNDARYA Local Device Agent**.

## Features Implemented
- Dark futuristic UI matching SOUNDARYA desktop (cyan `#00E5FF`, violet `#9D4EDD`, obsidian `#07090F`).
- Text & Android voice commands (`RecognizerIntent`) sent securely via Bearer token auth.
- Quick actions: **Open VS Code**, **Create Calculator**, **Battery & Status**, **Open Documents**.
- Live laptop connection status & **Emergency STOP** button (`POST /agent/stop`).
- Secure 6-digit pairing flow (`PairActivity`) enforcing **HTTPS only** (`usesCleartextTraffic="false"`, `allowBackup="false"`).

## Build APK in Android Studio
> *Note: Android SDK, Gradle, and JDK 17 are not installed in this macOS build environment, so the APK was not compiled here.*

1. Install **Android Studio** on your Windows 11 laptop.
2. Open the `android/` folder as a project in Android Studio.
3. Let Gradle sync (downloads AndroidX & Material dependencies).
4. Click **Build → Build Bundle(s) / APK(s) → Build APK(s)**.
5. Install `app/build/outputs/apk/debug/app-debug.apk` on your Android phone.

## Safe Pairing & Remote Access
Never expose port `8765` directly to the public internet. Use a private authenticated HTTPS tunnel such as **Tailscale Serve (`tailscale serve https / http://127.0.0.1:8765`)**.

1. On your laptop, start the agent:
   ```powershell
   python -m app.agent.agent_server
   ```
2. On your Android phone, open **PAIR**, enter your HTTPS URL (e.g. `https://your-laptop.ts.net`), and tap **REQUEST 6-DIGIT PAIRING CODE**.
3. On your laptop (loopback only), approve the pairing code:
   ```powershell
   curl -X POST http://127.0.0.1:8765/agent/pair/approve ^
     -H "Content-Type: application/json" ^
     -d "{\"device_id\":\"<DEVICE_ID>\",\"pairing_code\":\"<6_DIGIT_CODE>\"}"
   ```
4. Paste the returned bearer token into **SOUNDARYA MOBILE** and tap **SAVE & VERIFY CONNECTION**.
   *(The laptop stores only the SHA-256 hash of the token in SQLite.)*
