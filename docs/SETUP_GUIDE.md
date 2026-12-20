# T — Hardware & Device Setup Guide

This guide covers both the **Zero-Termux PWA Mode (Recommended)** and the full **Termux Python Server Mode** for running **T** on your **Samsung Galaxy Tab A** + **Zebronics ZEB-COUNTY 6** speaker, connected over **Tailscale** to your **Windows/Linux/macOS Laptop** and **Primary Phone**.

---

## 0. Zero-Termux PWA Mode (Recommended — Fastest Setup)

No Termux, no Git commands on the tablet, and no SSH setup required.

1. **Enable GitHub Pages** (one time, on your browser):
   - Open your GitHub repo (`Settings > Pages`).
   - Under **Build and deployment -> Source**, select **GitHub Actions**.
   - Wait ~1 minute for the **Deploy T PWA to GitHub Pages** workflow to turn green.
2. **Install T on Your Galaxy Tab A**:
   - Open `https://<your-username>.github.io/T/` in **Chrome** on the Tab A.
   - Tap the Chrome menu (`⋮`) -> **Add to Home screen** / **Install app**.
   - Launch **T** from your home screen, tap **Allow** for Microphone, then tap the **⚙** gear icon in the top-right corner.
   - Paste your **Gemini API Key** (and/or **Groq API Key** for fallback + Whisper STT), pick a female voice, or paste a settings JSON block into **Import JSON**, then tap **Save Settings**.
3. **Always-On Screen & Speaker Behavior**:
   - The PWA automatically uses the **Screen Wake Lock API** to keep the Tab A awake like a smart display.
   - **Bluetooth speaker keep-alive** emits an ultra-quiet 20 Hz pulse every 4 minutes to keep the **Zebronics ZEB-COUNTY 6** awake (completely inaudible on built-in Tab A speakers when disconnected).
   - If the Zebronics speaker is off, T automatically speaks through the tablet's built-in speakers.
4. **Optional Laptop Control (Zero SSH)**:
   - On your Windows laptop, run:
     ```powershell
     .\scripts\start_laptop_agent.ps1 -Token "choose-a-secret-token"
     tailscale serve --bg http://127.0.0.1:8765
     ```
   - Paste the `https://<your-laptop>.<tailnet>.ts.net` URL and the same token into **T Settings -> Laptop Agent URL / Token**.
   - When your laptop is asleep or shut down, T still works standalone on the Tab A and calmly reports that the laptop is offline.

---

## 1. Termux Mode — Galaxy Tab A (Optional Advanced Setup)

1. **Install F-Droid Termux** (do **not** use the outdated Play Store version):
   - Install **Termux** and **Termux:Boot** from F-Droid.
2. **Protect Battery & Prevent Killing**:
   - `Settings > Battery > Battery protection` -> **Maximum** (caps charge at 80% so 24/7 power won't swell the battery).
   - `Settings > Apps > Termux > Battery` -> **Unrestricted**.
   - `Settings > Device care > Battery > Background usage limits > Never sleeping apps` -> add **Termux** and **Fully Kiosk Browser**.
   - `Settings > Lock screen > Screen lock type` -> **None** or **Swipe**.
   - `Developer options > Stay awake` -> **ON** (or let Fully Kiosk Browser dim to a minimal clock).
3. **Disable Android 12+ PhantomProcessKiller** (from your laptop via USB ADB once):
   ```powershell
   .\scripts\adb_tab_a_optimize.ps1
   ```
4. **Clone & Run T inside Termux**:
   ```bash
   git clone <YOUR_GITHUB_REPO_URL> ~/T
   cd ~/T
   bash scripts/setup_termux.sh
   nano config.yaml   # Add your Gemini/Groq keys and Tailscale IPs
   tmux new -s t-hub
   .venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000
   ```
5. **Open Smart Display UI**:
   - Open **Fully Kiosk Browser** (or Chrome fullscreen) to `http://localhost:8000`.
   - Allow Microphone permission once so `"Hey T"` works hands-free.

---

## 2. Zebronics ZEB-COUNTY 6 Speaker

- The ZEB-COUNTY 6 is Bluetooth 5.3 only (no AUX port) with a built-in mic and multicolor LEDs.
- **Force Tablet Mic**: On Tab A, open `Settings > Connected devices > Bluetooth > ZEB-COUNTY 6` and toggle **Calls / Input audio OFF** (leave **Media audio ON**). This ensures the tablet's mic hears you across the room while the speaker plays T's female voice (`en-IN-NeerjaNeural`).
- **Turn Off LEDs**: Short-press the Power/LED button once after powering on to reduce heat when plugged into a 5V Type-C charger 24/7.
- **Auto Keep-Alive**: `core/voice.py` automatically plays an inaudible 1Hz WAV pulse every 4 minutes via `termux-media-player` so the speaker never enters Bluetooth sleep.

---

## 3. Tailscale Mesh Network (Zero Port Forwarding)

Install **Tailscale** on all three devices logged into the same account:
1. Galaxy Tab A (Android)
2. Primary Phone (Android)
3. Laptop (Windows/Linux/macOS)

Put your Phone's `100.x.y.z` IP and Laptop's `100.x.y.z` IP into `config.yaml`. Commands work whether you are on home Wi-Fi or 5G away from home.

---

## 4. Windows Laptop Setup (No Background AI Daemon Needed)

Run PowerShell as Administrator on your laptop:
```powershell
.\scripts\setup_laptop_windows.ps1 -TabPublicKey "ssh-ed25519 AAAA... from Termux"
```
Test from Termux on your Tab A:
```bash
ssh <laptop_user>@<laptop_tailscale_ip> "echo ok"
```
When your laptop is asleep or shut down, T checks port 22 within 2 seconds and calmly informs you instead of hanging.

---

## 5. Primary Phone Setup (Tasker Dynamic Contacts + WhatsApp / SMS / Instagram / Calls)

Because T is 100% general-purpose with zero hardcoded contacts, Tasker resolves names live against your phone's Contacts and apps:

1. Install **Tasker** (and **AutoInput** for tapping Send in WhatsApp / Instagram) on your primary phone.
2. Create a Profile: **Event > Net > HTTP Request**:
   - Port: `1821`
   - Method: `POST`
   - Path: `/command`
3. In the linked Task:
   - *(Optional security)* If `phone_auth_token` is set in `config.yaml`, verify `%http_request_headers` contains `Bearer <token>`.
   - Parse `%http_request_body` JSON (`%action`, `%platform`, `%recipient`, `%message`).
   - **Resolve Number** (for `call`, `sms`, `whatsapp`):
     - If `%recipient` matches `^\+?[0-9\s\-]{7,15}$`, use it directly.
     - Otherwise query Android Contacts (Tasker `Test Phone` / `AutoContacts Query` / SQLite `content://com.android.contacts/data/phones`) for `%recipient`. If not found, return HTTP Response `404` `"No contact found for %recipient"`.
   - **Execute**:
     - `action == "call"` -> `Phone > Call` (`%resolved_number`, Auto Dial ON).
     - `platform == "sms"` -> `Phone > Send SMS` (`%resolved_number`, `%message`).
     - `platform == "whatsapp"` -> `Net > Browse URL` `https://wa.me/%clean_number?text=%url_encoded_message`, wait 1.5s, AutoInput click **Send**.
     - `platform == "instagram"` -> `App > Launch App > Instagram`, AutoInput tap Direct/Search, type `%recipient`, select top match, paste `%message`, tap **Send**.
   - Return `Net > HTTP Response` (`200`, `"Done"`).

---

## 6. Choosing T's Female Voice

Default in `config.yaml` is `en-IN-NeerjaNeural` (female Indian English). Swap `voice.tts_voice` to any of:
- `en-IN-NeerjaNeural` — crisp, clear Indian English (default)
- `en-IN-NeerjaExpressiveNeural` — warmer Indian English
- `en-GB-SoniaNeural` — calm British English
- `en-US-AriaNeural` — smooth American English
- `en-US-AvaNeural` — warm American English
