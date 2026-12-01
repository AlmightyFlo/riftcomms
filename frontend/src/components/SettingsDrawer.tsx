import { useEffect, useState, type FormEvent } from "react";
import { Check, Key, X } from "@phosphor-icons/react";
import type { PlayerStyle, PublicConfig, RoleOverride, RuntimeConfigPatch } from "../types";

interface SettingsDrawerProps {
  open: boolean;
  config: PublicConfig | null;
  onClose: () => void;
  onSave: (patch: RuntimeConfigPatch) => Promise<PublicConfig | null>;
}

const DEFAULT_GEMINI_MODELS = [
  { id: "gemini-3.8-flash", label: "Gemini 3.8 Flash (Recommended — fastest frontier multimodal)" },
  { id: "gemini-3.5-flash-lite", label: "Gemini 3.5 Flash-Lite (Ultra-low cost & throughput)" },
  { id: "gemini-3.6-flash", label: "Gemini 3.6 Flash (Balanced multimodal)" },
  { id: "gemini-3.1-pro-preview", label: "Gemini 3.1 Pro Preview (Deepest macro reasoning)" },
];

const TTS_VOICES = [
  { id: "en-US-GuyNeural", label: "Guy (US Male — Shotcaller)" },
  { id: "en-US-AriaNeural", label: "Aria (US Female — Crisp)" },
  { id: "en-GB-RyanNeural", label: "Ryan (UK Male — Analyst)" },
  { id: "en-US-ChristopherNeural", label: "Christopher (US Male — Calm)" },
];

export function SettingsDrawer({ open, config, onClose, onSave }: SettingsDrawerProps) {
  const [apiKey, setApiKey] = useState("");
  const [model, setModel] = useState("gemini-3.8-flash");
  const [availableModels, setAvailableModels] = useState(DEFAULT_GEMINI_MODELS);
  const [cooldown, setCooldown] = useState(18);
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [ttsVoice, setTtsVoice] = useState("en-US-GuyNeural");
  const [style, setStyle] = useState<PlayerStyle>("balanced");
  const [proactive, setProactive] = useState(true);
  const [rankedSafe, setRankedSafe] = useState(false);
  const [role, setRole] = useState<RoleOverride>("AUTO");
  const [leaguePath, setLeaguePath] = useState("");
  const [gamePlan, setGamePlan] = useState(true);
  const [simSpeed, setSimSpeed] = useState(6);
  const [left, setLeft] = useState(0.845);
  const [top, setTop] = useState(0.735);
  const [right, setRight] = useState(0.995);
  const [bottom, setBottom] = useState(0.995);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<{ ok: boolean; msg: string } | null>(null);

  useEffect(() => {
    if (!open) return;
    fetch("/api/models")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (Array.isArray(data) && data.length > 0) {
          setAvailableModels(data);
        }
      })
      .catch(() => {});
  }, [open, config?.has_gemini_key]);

  useEffect(() => {
    if (!open || !config) return;
    setModel(config.gemini_model);
    setCooldown(config.callout_cooldown_seconds);
    setVoiceEnabled(config.voice_enabled);
    setTtsVoice(config.tts_voice);
    setStyle(config.player_style);
    setProactive(config.proactive_enabled);
    setRankedSafe(config.ranked_safe_mode);
    setRole(config.role_override);
    setLeaguePath(config.league_install_path);
    setGamePlan(config.ai_game_plan_enabled);
    setSimSpeed(config.simulator_speed);
    setLeft(config.minimap_region_left);
    setTop(config.minimap_region_top);
    setRight(config.minimap_region_right);
    setBottom(config.minimap_region_bottom);
    // Hydrate only when opening the drawer so live WS config broadcasts never wipe edits
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  if (!open) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    try {
      const patch: RuntimeConfigPatch = {
        gemini_model: model,
        callout_cooldown_seconds: cooldown,
        voice_enabled: voiceEnabled,
        tts_voice: ttsVoice,
        player_style: style,
        proactive_enabled: proactive,
        ranked_safe_mode: rankedSafe,
        role_override: role,
        league_install_path: leaguePath,
        ai_game_plan_enabled: gamePlan,
        simulator_speed: simSpeed,
        minimap_region_left: left,
        minimap_region_top: top,
        minimap_region_right: right,
        minimap_region_bottom: bottom,
      };
      if (apiKey.trim()) {
        patch.gemini_api_key = apiKey.trim();
      }
      await onSave(patch);
      setApiKey("");
      setTestResult(null);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  const handleTestAI = async () => {
    setTesting(true);
    setTestResult(null);
    try {
      // Persist any typed key/model before probing
      const patch: RuntimeConfigPatch = { gemini_model: model };
      if (apiKey.trim()) {
        patch.gemini_api_key = apiKey.trim();
      }
      await onSave(patch);
      setApiKey("");
      const res = await fetch("/api/test-ai", { method: "POST" });
      const data = await res.json();
      if (data.ok) {
        setTestResult({
          ok: true,
          msg: `Connected to ${data.model} in ${data.latency_ms}ms`,
        });
      } else {
        setTestResult({
          ok: false,
          msg: data.error || "Connection test failed",
        });
      }
    } catch (err) {
      setTestResult({ ok: false, msg: String(err) });
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/70 backdrop-blur-xs">
      <div className="flex h-full w-full max-w-md flex-col border-l border-zinc-800 bg-[#0d1118]">
        <div className="flex items-center justify-between border-b border-zinc-800 px-5 py-4">
          <div>
            <h2 className="text-sm font-semibold text-zinc-100">Shotcaller Settings</h2>
            <p className="text-xs text-zinc-500">AI provider, voice comms, and minimap calibration</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-zinc-800 bg-zinc-900 p-1.5 text-zinc-400 hover:text-zinc-100"
          >
            <X size={16} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="flex-1 space-y-5 overflow-y-auto p-5 text-xs">
          {/* Gemini API Key */}
          <div className="space-y-1.5">
            <label className="flex items-center justify-between font-medium text-zinc-200">
              <span className="flex items-center gap-1.5">
                <Key size={14} className="text-cyan-400" />
                Google Gemini API Key
              </span>
              <span
                className={`rounded px-1.5 py-0.5 font-mono-tabular text-[10px] ${
                  config?.has_gemini_key
                    ? "bg-emerald-500/15 text-emerald-300"
                    : "bg-amber-500/15 text-amber-300"
                }`}
              >
                {config?.has_gemini_key ? "CONFIGURED" : "OFFLINE FALLBACK"}
              </span>
            </label>
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={
                config?.has_gemini_key
                  ? "Key set (paste new key to replace)"
                  : "Paste AIza... key from Google AI Studio"
              }
              className="w-full rounded-lg border border-zinc-800 bg-[#090b0f] px-3 py-2 text-zinc-100 placeholder-zinc-500 outline-none focus:border-cyan-400/50"
            />
            <p className="text-[11px] text-zinc-500">
              Kept in local backend memory (or set <code className="text-zinc-300">GEMINI_API_KEY</code> in{" "}
              <code className="text-zinc-300">.env</code>). Without a key, RiftComms uses its built-in
              deterministic macro engine.
            </p>
          </div>

          {/* Model Selector (supports live fetched list or custom model ID) */}
          <div className="space-y-1.5">
            <label className="block font-medium text-zinc-200">Gemini Model</label>
            <input
              list="gemini-model-options"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="gemini-3.8-flash"
              className="w-full rounded-lg border border-zinc-800 bg-[#090b0f] px-3 py-2 font-mono-tabular text-zinc-100 outline-none focus:border-cyan-400/50"
            />
            <datalist id="gemini-model-options">
              {availableModels.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </datalist>
            <p className="text-[11px] text-zinc-500">
              Pick from live models or type any Gemini model ID (auto-refreshes when an API key is active).
            </p>
            <div className="pt-1">
              <button
                type="button"
                disabled={testing}
                onClick={() => void handleTestAI()}
                className="rounded-md border border-cyan-400/40 bg-cyan-400/10 px-3 py-1.5 text-[11px] font-medium text-cyan-200 transition hover:bg-cyan-400/20 disabled:opacity-50"
              >
                {testing ? "Testing Gemini Connection..." : "Test Gemini Key & Model"}
              </button>
              {testResult && (
                <p
                  className={`mt-2 rounded-md border px-2.5 py-1.5 text-[11px] ${
                    testResult.ok
                      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                      : "border-rose-500/40 bg-rose-500/10 text-rose-300"
                  }`}
                >
                  {testResult.msg}
                </p>
              )}
            </div>
          </div>

          {/* Proactive coaching */}
          <div className="space-y-2 rounded-lg border border-zinc-800/80 bg-[#090b0f] p-3">
            <label className="flex items-center justify-between font-medium text-zinc-200">
              <span>Proactive coach (wave calls, jungler tracking, gank alerts)</span>
              <input
                type="checkbox"
                checked={proactive}
                onChange={(e) => setProactive(e.target.checked)}
                className="h-4 w-4 accent-cyan-400"
              />
            </label>
            <label className="flex items-center justify-between gap-3 text-zinc-300">
              <span>My role</span>
              <select
                value={role}
                onChange={(e) => setRole(e.target.value as RoleOverride)}
                className="rounded-md border border-zinc-800 bg-[#10141c] px-2.5 py-1.5 text-zinc-200 outline-none"
              >
                <option value="AUTO">Auto-detect</option>
                <option value="TOP">Top</option>
                <option value="JUNGLE">Jungle</option>
                <option value="MIDDLE">Mid</option>
                <option value="BOTTOM">ADC</option>
                <option value="UTILITY">Support</option>
              </select>
            </label>
            <label className="flex items-center justify-between gap-3 text-zinc-300">
              <span>
                AI strategic reads
                <span className="block text-[11px] text-zinc-500">
                  Gemini re-plans the game after towers, dragons, barons and every ~2.5 min (needs a key).
                </span>
              </span>
              <input
                type="checkbox"
                checked={gamePlan}
                onChange={(e) => setGamePlan(e.target.checked)}
                className="h-4 w-4 shrink-0 accent-cyan-400"
              />
            </label>
            <label className="block space-y-1 text-zinc-300">
              <span>League install folder (for champ select prep)</span>
              <input
                type="text"
                value={leaguePath}
                onChange={(e) => setLeaguePath(e.target.value)}
                className="w-full rounded-md border border-zinc-800 bg-[#10141c] px-2.5 py-1.5 font-mono-tabular text-[11px] text-zinc-200 outline-none"
              />
            </label>
            <label className="flex items-center justify-between gap-3 text-zinc-300">
              <span>
                Ranked-safe mode
                <span className="block text-[11px] text-zinc-500">
                  Mutes automatic voice calls and wave/danger directives. Timers and jungler sightings stay.
                </span>
              </span>
              <input
                type="checkbox"
                checked={rankedSafe}
                onChange={(e) => setRankedSafe(e.target.checked)}
                className="h-4 w-4 shrink-0 accent-amber-400"
              />
            </label>
          </div>

          {/* Playstyle */}
          <div className="space-y-1.5">
            <label className="block font-medium text-zinc-200">Macro Playstyle Bias</label>
            <div className="grid grid-cols-3 gap-2">
              {(["aggressive", "balanced", "scaling"] as PlayerStyle[]).map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStyle(s)}
                  className={`rounded-lg border py-2 font-medium capitalize transition ${
                    style === s
                      ? "border-cyan-400/50 bg-cyan-400/15 text-cyan-200"
                      : "border-zinc-800 bg-[#090b0f] text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
          </div>

          {/* Cooldown & Sim Speed */}
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label className="block font-medium text-zinc-200">
                Callout Cooldown: <span className="font-mono-tabular text-cyan-300">{cooldown}s</span>
              </label>
              <input
                type="range"
                min={5}
                max={60}
                value={cooldown}
                onChange={(e) => setCooldown(Number(e.target.value))}
                className="w-full accent-cyan-400"
              />
            </div>
            <div className="space-y-1.5">
              <label className="block font-medium text-zinc-200">
                Simulator Speed: <span className="font-mono-tabular text-cyan-300">{simSpeed}x</span>
              </label>
              <input
                type="range"
                min={1}
                max={20}
                value={simSpeed}
                onChange={(e) => setSimSpeed(Number(e.target.value))}
                className="w-full accent-cyan-400"
              />
            </div>
          </div>

          {/* Voice Settings */}
          <div className="space-y-2 rounded-lg border border-zinc-800/80 bg-[#090b0f] p-3">
            <label className="flex items-center justify-between font-medium text-zinc-200">
              <span>Spoken Voice Callouts</span>
              <input
                type="checkbox"
                checked={voiceEnabled}
                onChange={(e) => setVoiceEnabled(e.target.checked)}
                className="h-4 w-4 accent-cyan-400"
              />
            </label>
            <select
              value={ttsVoice}
              onChange={(e) => setTtsVoice(e.target.value)}
              className="w-full rounded-md border border-zinc-800 bg-[#10141c] px-2.5 py-1.5 text-zinc-200 outline-none"
            >
              {TTS_VOICES.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.label}
                </option>
              ))}
            </select>
          </div>

          {/* Minimap Region Calibration */}
          <div className="space-y-2 rounded-lg border border-zinc-800/80 bg-[#090b0f] p-3">
            <div className="font-medium text-zinc-200">Minimap Crop Box (Normalized 0–1)</div>
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1 text-zinc-400">
                <span>Left</span>
                <input
                  type="number"
                  step="any"
                  min="0"
                  max="0.95"
                  value={left}
                  onChange={(e) => setLeft(Number(e.target.value))}
                  className="w-full rounded border border-zinc-800 bg-[#10141c] px-2 py-1 font-mono-tabular text-zinc-100"
                />
              </label>
              <label className="space-y-1 text-zinc-400">
                <span>Top</span>
                <input
                  type="number"
                  step="any"
                  min="0"
                  max="0.95"
                  value={top}
                  onChange={(e) => setTop(Number(e.target.value))}
                  className="w-full rounded border border-zinc-800 bg-[#10141c] px-2 py-1 font-mono-tabular text-zinc-100"
                />
              </label>
              <label className="space-y-1 text-zinc-400">
                <span>Right</span>
                <input
                  type="number"
                  step="any"
                  min="0.05"
                  max="1"
                  value={right}
                  onChange={(e) => setRight(Number(e.target.value))}
                  className="w-full rounded border border-zinc-800 bg-[#10141c] px-2 py-1 font-mono-tabular text-zinc-100"
                />
              </label>
              <label className="space-y-1 text-zinc-400">
                <span>Bottom</span>
                <input
                  type="number"
                  step="any"
                  min="0.05"
                  max="1"
                  value={bottom}
                  onChange={(e) => setBottom(Number(e.target.value))}
                  className="w-full rounded border border-zinc-800 bg-[#10141c] px-2 py-1 font-mono-tabular text-zinc-100"
                />
              </label>
            </div>
          </div>

          <button
            type="submit"
            disabled={saving}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-400 py-2.5 text-xs font-semibold text-zinc-950 transition hover:bg-cyan-300 disabled:opacity-50"
          >
            <Check size={15} weight="bold" />
            {saving ? "Saving..." : "Apply Settings"}
          </button>
        </form>
      </div>
    </div>
  );
}
