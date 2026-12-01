# RiftComms — Real-Time AI League of Legends Macro Shotcaller

RiftComms is a real-time, audio-first League of Legends macro coach and tactical companion dashboard. It watches live game telemetry via Riot's official local **Live Client Data API** (plus optional OS-level minimap capture), detects high-value macro windows deterministically, and voices crisp, Challenger-style rotation callouts through **Google Gemini 3.8 Flash**.

> **Built-in Match Simulator included:** You can test live objective timers, macro callouts, and voice Q&A immediately without launching League of Legends.

---

## Why Google Gemini 3.8 Flash is the Best AI Provider Here

Real-time League shotcalling has three strict constraints: **low latency (<600 ms)**, **multimodal vision (minimap + JSON telemetry together)**, and **zero local GPU overhead** so your in-game FPS stays untouched.

| Requirement | Why **Gemini 3.8 Flash** (`google-genai`) wins |
| :--- | :--- |
| **Multimodal speed** | Natively reads compact game-state JSON **and** a cropped minimap JPEG in one call with `thinking_level="minimal"` for ultra-low latency. |
| **Cost per match** | Event-triggered calls (~35–50 calls per 35-minute game) cost under \$0.01 per match—and fit inside Google AI Studio's free tier for personal play. |
| **Zero FPS drop** | Runs off-device in the cloud while your GPU stays 100% dedicated to League. |
| **Live model discovery** | Automatically queries `/api/models` with your key (and supports typing any custom model ID) so you can switch models anytime. |
| **Offline resilience** | Includes a zero-latency deterministic macro fallback engine so objective & tempo callouts still work even without an API key. |

Voice callouts use **Microsoft Edge Neural TTS (`edge-tts`)** streamed in memory (free, natural shotcaller voice, no extra API key) with automatic fallback to the browser Web Speech API.

---

## Architecture

```text
┌──────────────────────────────┐     ┌──────────────────────────────┐
│ Riot Live Client Data API    │     │ Optional OS Minimap Crop     │
│ https://127.0.0.1:2999 (1.5s)│     │ mss screen capture (no hook) │
└──────────────┬───────────────┘     └──────────────┬───────────────┘
               │                                    │
               ▼                                    ▼
       ┌────────────────────────────────────────────────────┐
       │            MacroEngine (Deterministic)             │
       │  • Dragon / Elder / Grubs / Herald / Baron / Plates│
       │  • Enemy jungler down & numbers-advantage windows  │
       │  • First-tower lane swaps & unspent gold resets    │
       │  • Anti-spam cooldowns (urgent bypasses cooldown)  │
       └────────────────────────┬───────────────────────────┘
                                │ Only fires on actionable events
                                ▼
       ┌────────────────────────────────────────────────────┐
       │      GeminiShotcaller (Gemini 3.8 Flash Vision)    │
       │  • <= 14-word spoken shotcalls / <= 24-word Q&A    │
       │  • Optional minimap JPEG for real wave/roam reads  │
       └────────────────────────┬───────────────────────────┘
                                │
                                ▼
       ┌────────────────────────────────────────────────────┐
       │   FastAPI + WebSocket + Edge-TTS + React Cockpit   │
       │  • Second-monitor tactical dashboard + Voice Q&A   │
       └────────────────────────────────────────────────────┘
```

---

## Vanguard & Riot Policy Safety

- **Zero memory reading, zero DLL injection, zero DirectX hooks, zero gameplay automation.**
- Data comes exclusively from Riot's official local endpoint (`https://127.0.0.1:2999/liveclientdata/allgamedata`) and optional standard Windows screen capture (`mss`, the same class of OS display API used by OBS and Discord).
- Intended strictly for **personal learning and macro practice** (also works with **League Replays** and **Practice Tool**). Do not distribute or monetize real-time tactical coaching apps in violation of Riot's Developer Policies.

---

## Quick Start (Windows)

### 1. Clone & configure
```powershell
git clone https://github.com/AlmightyFlo/riftcomms.git
cd riftcomms
Copy-Item .env.example .env
```
Add your free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey) to `.env`:
```env
GEMINI_API_KEY=your_api_key_here
```
*(You can also paste the key directly in the in-app **Settings** drawer, or run immediately with the offline macro engine.)*

### 2. One-command launch
```powershell
.\scripts\start.ps1
```
This creates `.venv`, installs Python dependencies, builds the React dashboard, starts FastAPI on `http://127.0.0.1:8765`, and opens the tactical cockpit in your browser.

### Manual setup (optional)
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

cd frontend
npm install
npm run build
cd ..

.\.venv\Scripts\python -m backend.main
```

---

## Testing Without Launching League

1. Open `http://127.0.0.1:8765`.
2. Click **Simulator** in the top bar.
3. Use the preset buttons (**04:10 Early Drag**, **12:10 First Tower**, **13:20 Plates & Pick**, **19:05 Baron Prep**) to watch live objective timers, automatic macro callouts, and voice TTS in action.
4. Click **Talk** (or type a question like *"Should I reset before Dragon?"*) to test live shotcaller Q&A.

---

## Running Automated Tests

```powershell
.\.venv\Scripts\pytest
```

## License

MIT
