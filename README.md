# T — Personal AI Smart Hub

**T** is a unified, lightweight, general-purpose personal AI hub built to run 24/7 on a **Samsung Galaxy Tab A** (Termux + Kiosk Browser + **Zebronics ZEB-COUNTY 6** Bluetooth speaker) while dynamically controlling your **laptop** (over Tailscale SSH) and **primary phone** (over Tailscale + Tasker) whenever they are awake or online.

---

## Master Architecture (Combined Best-of-All Repositories)

| Module in `T` | Adapted From | Role |
|---|---|---|
| `web_ui/` | [`SAGAR-TAMANG/ultron-by-sagar-builds`](https://github.com/SAGAR-TAMANG/ultron-by-sagar-builds) | Holographic multi-ring orb UI rebuilt on lightweight 2D HTML5 Canvas + Web Audio reactivity (no Three.js/MediaPipe GPU overheat on Tab A). |
| `core/plugin_loader.py` & `plugins/` | [`ProjectJarvisTech/ULTRON-main`](https://github.com/ProjectJarvisTech/ULTRON-main) | Drop-in plugin auto-discovery with signature validation and isolation. |
| `core/brain.py` & `core/scheduler.py` | [`open-jarvis/openjarvis`](https://github.com/open-jarvis/openjarvis) | Multi-provider LLM tool-calling router (Gemini primary + Groq/OpenAI-compatible fallback) and lightweight async reminder scheduler. |
| `core/memory.py` | [`modelscope/ultron`](https://github.com/modelscope/ultron) | SQLite tiered memory: working chat history, long-term searchable facts, local reminders, and offline remote-task queue. |
| `skills/laptop_bridge.py` | [`AbuZar-Ansarii/Ultron`](https://github.com/AbuZar-Ansarii/Ultron) | General-purpose desktop actions (shell, open app/file/URL, find file, read file, compose email, system status) executed cleanly over Tailscale SSH. |
| *(Skipped)* | `open-tool/ultron` | Android Espresso/Compose UI test framework — not an AI assistant. |

---

## Key Features

- **100% General-Purpose**: Zero hardcoded contacts, zero hardcoded email credentials, zero hardcoded app lists or file paths.
- **Resilient When Phone or Laptop Are Offline**: Fast 2-second reachability checks; T runs standalone on the Tab A for music, Q&A, weather, timers, reminders, and memory, and calmly informs you (or queues tasks) when remote devices are asleep.
- **Female Voice Out of the Box**: Uses `edge-tts` (`en-IN-NeerjaNeural` by default, configurable in `config.yaml`).
- **Zebronics ZEB-COUNTY 6 Keep-Alive**: Plays an inaudible 1Hz pulse every 4 minutes on Termux so Bluetooth auto-shutoff never clips T's first word.
- **Hands-Free `"Hey T"` + Touch + Text**: Continuous Web Speech API wake-word listener (pauses automatically while T speaks), tap-to-talk Groq Whisper STT fallback, and text command bar.

---

## Quick Start

### Option A: Zero-Termux PWA Mode on Galaxy Tab A (Recommended)
Run **T** directly inside Chrome on your tablet with **no Termux, no Git, and no SSH required**:
1. Enable **GitHub Pages** on your repo: **Settings -> Pages -> Source: GitHub Actions** (auto-deployed from `.github/workflows/pages.yml`).
2. On your Galaxy Tab A in **Chrome**, open `https://<your-username>.github.io/T/` and tap **Install / Add to Home screen**.
3. Tap the **⚙** gear icon inside **T**, paste your Gemini/Groq API key (or import JSON), tap **Save**, allow Microphone, and say **"Hey T"**.
4. *(Optional Laptop Control)* Run `.\scripts\start_laptop_agent.ps1` + `tailscale serve --bg http://127.0.0.1:8765` on your laptop and paste the `https://...ts.net` URL into **T Settings -> Laptop Agent URL**.
5. *(Local Preview)* When `main.py` is running locally, the PWA is also mounted at `http://localhost:8000/pwa/`.

### Option B: Python Server Mode (Local Laptop or Termux)

### 1. Create Virtual Environment & Install Dependencies
```bash
python -m venv .venv
# Windows:
.venv\Scripts\pip install -r requirements.txt
# Linux / macOS / Termux:
.venv/bin/pip install -r requirements.txt
```

### 2. Configure `config.yaml`
```bash
cp config.example.yaml config.yaml
```
Edit `config.yaml` with your `gemini_api_key` (and optionally `groq_api_key`, `phone_tailscale_ip`, `laptop_tailscale_ip`, `laptop_user`). You can also pass `GEMINI_API_KEY` via environment variables.

### 3. Run T
```bash
# Windows:
.venv\Scripts\uvicorn main:app --host 0.0.0.0 --port 8000
# Linux / macOS / Termux:
.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000
```
Open `http://localhost:8000` in your browser.

---

## Endpoints

- `GET /` — Smart Display holographic orb UI
- `GET /api/health` — Health check & active voice
- `GET /api/status` — Live reachability of Tab A, Phone, Laptop + loaded plugins + pending queue count
- `POST /api/chat` — JSON `{"text": "..."}` -> `{"reply": "...", "audio": "<base64 mp3>"}`
- `POST /api/stt` — Multipart audio file -> Groq Whisper transcription
- `GET /api/memories` — Stored facts, recent turns, and reminders
- `GET /api/tasks` — Queued tasks for offline devices
- `WS /ws` — Real-time Smart Display state stream (`thinking` -> `speaking` / `reminder`)

---

## Adding Custom Plugins

Copy `plugins/_template.py` to `plugins/my_skill.py`, set `PLUGIN_META = {"name": "...", "description": "..."}` and define a typed `run(...)` function (or `TOOLS = [...]`). T discovers it automatically on startup.

See [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) for complete Tab A, Zebronics ZEB-COUNTY 6, Tasker, Tailscale, and Windows OpenSSH setup steps.
