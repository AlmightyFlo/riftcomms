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

## Proactive Coach (wave calls, jungle tracking, gank danger)

The coach no longer waits for objectives or kills. Every tick (1.5s) it recomputes a **Live Coach** panel and speaks up the moment something changes that you should act on. Proactive calls skip the LLM entirely, so they are voiced instantly.

| Feature | What it does | Where the info comes from |
| :--- | :--- | :--- |
| **Wave call** | One of `PUSH`, `SLOW PUSH`, `FREEZE`, `CRASH & RECALL`, `ROTATE`, `PLAY SAFE` with a one-line reason. Examples: lane opponent dead or just bought → shove and hit tower; jungler can reach you and you're not ahead → freeze near your tower; 1,300g+ → stack the cannon wave, crash, recall; Dragon/Grubs/Herald in 50–100s → start a slow push for priority. | Lane opponent alive/dead/in base, enemy jungler threat, your HP/gold, gold & level diff, cannon clock, plates, objective timers |
| **Enemy jungler tracker** | Last seen region and how long ago, status (`ON MINIMAP`, `FARMING`, `MISSING`, `IN BASE`, `DEAD`), predicted side. | Kill/assist events (where he just was), epic monsters, his CS (stops rising = not farming = likely ganking), item purchases (= he's in base), respawn timer, and your minimap capture |
| **Minimap jungle tracking** | Finds red enemy champion icons on your captured minimap and recognises the jungler by his portrait (Data Dragon icons). Instantly calls "Viego shown their topside jungle, you're safe to push for ~20s" or "Viego spotted bot river, close to you, careful". | Minimap capture (enable it in the Minimap Vision panel, Borderless window mode) |
| **Gank danger** | Danger level for your lane plus a threat % for every lane, based on travel time from his last-seen spot. Urgent voice warning when it turns HIGH. | All of the above |
| **Gank danger timeline** | Upcoming windows: level-3 gank (2:15–2:50), full-clear gank (3:00–3:55, side predicted from where he started), "Viego can reach mid at 9:58", "back on the map after respawn", "likely near Dragon setup". | Standard clear timings, objective timers, sightings |

### Round 2: prep, recalls, vision, jungling, summoners, smarter AI

| Feature | What it does |
| :--- | :--- |
| **Matchup prep (champ select)** | Reads champ select from the League client's local API (lockfile in your League folder; set it in Settings if League isn't in `C:\Riot Games\League of Legends`). Shows a lane plan, both sides' power spikes and the enemy jungler's likely first clear / gank timing. Refined at game start with exact lane opponents. With a Gemini key the AI writes the matchup-specific plan and team win condition. |
| **Recall timing coach** | Knows your next real item from Data Dragon build paths: "finish Luden's now (1,550g)", "Blasting Wand is affordable", "you've had Luden's money for 45s, crash and back", and blocks recalls that would miss an objective. Drives the `CRASH & RECALL` wave call. |
| **Vision reminders** | "Ward your river now" right before a likely gank window, objective-entrance wards at ~60s, Control Ward reminders, trinket swaps (support quest done → Oracle Lens, jungler mid-game → Oracle Lens), and a shopping reminder while you're dead. |
| **Jungle coach** (role = Jungle) | Gank score per lane from level/gold leads, enemy Flash (your marks), enemy laner dead/just recalled, counter-gank risk from the enemy jungler's position and objectives on that side; plus counter-jungle calls ("he's top side: invade his botside camps"), scuttle at 3:30 and objective setup. The Live Client API doesn't expose enemy HP or minion positions, so those aren't part of the score. |
| **Enemy summoner spells** | Click a chip (or say/type "mid flash", "adc no flash", "syndra tp") when you see a spell used. RiftComms times the cooldown (Lucidity boots included), calls "Syndra Flash down, back at 14:12, look for the all-in", tells junglers who to gank, and calls when it's back up. **Riot explicitly bans enemy cooldown tracking apps.** |
| **AI strategic reads** | Gemini now does judgment work instead of rewording timers: after towers, dragons, barons, heralds, aces and every ~2.5 min it re-plans the game (win condition, next 90 seconds, focus, biggest risk) using all the coach data, and only speaks when the plan is genuinely new. Time-critical calls stay instant and rule-based. |

Settings → **Proactive coach** lets you turn it off, force your role (Auto-detect only works in draft queues), and enable **Ranked-safe mode** (mutes automatic voice calls and wave/danger directives but keeps timers and jungler sightings).

Try it in the Simulator: the scripted Viego starts bot side, stops farming before ganks, kills top at 10:00 and shows up on the "minimap" several times.

## Riot Policy & Vanguard

- **Vanguard:** zero memory reading, zero DLL injection, zero DirectX hooks, zero input automation. Data comes from Riot's official local endpoint (`https://127.0.0.1:2999/liveclientdata/allgamedata`), Riot's public Data Dragon CDN (champion icons) and standard Windows window/screen capture (the same API class OBS and Discord use). None of this is what Vanguard detects as cheating.
- **Riot's third-party app policy is a separate question.** Riot's rules prohibit apps that "dictate player action based on the current game state" and that "draw conclusions for you during gameplay". Live wave calls and gank warnings fall into that category, so using them in ranked is against the policy and carries a risk to your account (Riot can act on "unauthorized services"). Fully within the rules: Practice Tool, replays, and reviewing games afterwards. **Ranked-safe mode** is there if you want to mute the directive parts per game.
- Enemy summoner spell timers (manual marks) are explicitly banned by Riot's policy; they are included at the owner's request. Enemy ultimate cooldowns are not tracked.
- The League client (LCU) is only read for champ select champions, positions and your own spells; no player names are read.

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
