import { useEffect, useState } from "react";
import { Eye, EyeSlash, Monitor, ShieldCheck } from "@phosphor-icons/react";
import type { MinimapMarker, PublicConfig, RuntimeConfigPatch } from "../types";

interface MonitorInfo {
  index: number;
  width: number;
  height: number;
  label: string;
}

interface MinimapPanelProps {
  markers?: MinimapMarker[];
  previewB64: string | null;
  minimapStatus: string;
  config: PublicConfig | null;
  onUpdateConfig: (patch: RuntimeConfigPatch) => void;
}

const SCALE_PRESETS = [
  { label: "100% Scale", left: 0.845, top: 0.735, right: 0.995, bottom: 0.995 },
  { label: "75% Scale", left: 0.875, top: 0.78, right: 0.995, bottom: 0.995 },
  { label: "50% / 4K Small", left: 0.905, top: 0.83, right: 0.995, bottom: 0.995 },
];

export function MinimapPanel({
  markers = [],
  previewB64,
  minimapStatus,
  config,
  onUpdateConfig,
}: MinimapPanelProps) {
  const [monitors, setMonitors] = useState<MonitorInfo[]>([]);
  const enabled = config?.minimap_capture_enabled ?? false;
  const mode = config?.minimap_capture_mode ?? "auto_league";
  const monIndex = config?.minimap_monitor_index ?? 1;

  useEffect(() => {
    fetch("/api/monitors")
      .then((r) => (r.ok ? r.json() : []))
      .then((data) => {
        if (Array.isArray(data)) setMonitors(data);
      })
      .catch(() => {});
  }, []);

  const currentSelectValue = mode === "auto_league" ? "auto_league" : `monitor:${monIndex}`;

  const handleSourceChange = (val: string) => {
    if (val === "auto_league") {
      onUpdateConfig({ minimap_capture_mode: "auto_league" });
    } else if (val.startsWith("monitor:")) {
      const idx = Number(val.split(":")[1]) || 1;
      onUpdateConfig({ minimap_capture_mode: "monitor", minimap_monitor_index: idx });
    }
  };

  return (
    <section className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {enabled ? (
            <Eye size={16} className="text-cyan-400" />
          ) : (
            <EyeSlash size={16} className="text-zinc-500" />
          )}
          <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
            Minimap Vision (Dual-Frame Motion)
          </h2>
        </div>

        <button
          type="button"
          onClick={() => onUpdateConfig({ minimap_capture_enabled: !enabled })}
          className={`rounded-md border px-2.5 py-1 text-xs font-medium transition ${
            enabled
              ? "border-cyan-400/40 bg-cyan-400/15 text-cyan-200"
              : "border-zinc-700 bg-zinc-900 text-zinc-300 hover:border-zinc-600"
          }`}
        >
          {enabled ? "Vision Active" : "Enable Minimap Capture"}
        </button>
      </div>

      <div className="grid grid-cols-1 items-start gap-4 sm:grid-cols-[172px_1fr]">
        {/* Preview Box */}
        <div className="relative flex aspect-square w-full max-w-[172px] items-center justify-center overflow-hidden rounded-lg border border-zinc-800 bg-[#090b0f]">
          {enabled && previewB64 ? (
            <>
              <img
                src={`data:image/jpeg;base64,${previewB64}`}
                alt="Live minimap capture"
                className="h-full w-full object-fill"
              />
              {/* Enemy icons the jungle tracker detected (check alignment here) */}
              {markers.map((m, i) => (
                <span
                  key={i}
                  title={m.champion || m.region}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2 ${
                    m.is_jungler ? "border-yellow-300" : "border-white/70"
                  }`}
                  style={{
                    left: `${m.x * 100}%`,
                    top: `${m.y * 100}%`,
                    width: `${Math.max(8, m.radius * 2 * 100 + 4)}%`,
                    height: `${Math.max(8, m.radius * 2 * 100 + 4)}%`,
                  }}
                />
              ))}
            </>
          ) : (
            <span className="px-3 text-center text-[11px] leading-relaxed text-zinc-500">
              {enabled ? minimapStatus || "Waiting for League window..." : "Capture disabled"}
            </span>
          )}
        </div>

        {/* Controls & Guidance */}
        <div className="space-y-3 text-xs text-zinc-400">
          {/* Capture Source & Scale Presets */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1.5">
              <Monitor size={14} className="text-cyan-400" />
              <select
                value={currentSelectValue}
                onChange={(e) => handleSourceChange(e.target.value)}
                className="rounded-md border border-zinc-800 bg-[#090b0f] px-2.5 py-1 text-xs text-zinc-200 outline-none focus:border-cyan-400/50"
              >
                <option value="auto_league">Auto: League Game Window (Recommended)</option>
                {monitors.map((m) => (
                  <option key={m.index} value={`monitor:${m.index}`}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-wrap items-center gap-1">
              {SCALE_PRESETS.map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() =>
                    onUpdateConfig({
                      minimap_region_left: p.left,
                      minimap_region_top: p.top,
                      minimap_region_right: p.right,
                      minimap_region_bottom: p.bottom,
                    })
                  }
                  className="rounded border border-zinc-800 bg-[#0c1017] px-2 py-1 text-[11px] text-zinc-300 hover:border-cyan-400/40 hover:text-cyan-200"
                >
                  {p.label}
                </button>
              ))}
            </div>
          </div>

          {/* Live Capture Status */}
          {enabled && minimapStatus && (
            <div className="rounded-md border border-zinc-800 bg-[#0c1017] px-3 py-1.5 font-mono-tabular text-[11px] text-zinc-300">
              Status: {minimapStatus}
            </div>
          )}

          <p className="leading-relaxed text-zinc-300">
            <strong className="text-cyan-300">Jungle tracking:</strong> with capture on, RiftComms looks for red enemy
            icons on your minimap every tick. A yellow ring on the preview means it recognised the enemy jungler; a white
            ring is another enemy. If the rings don't sit on the icons, adjust the scale preset.
          </p>

          <p className="leading-relaxed">
            In <strong className="text-zinc-200">Auto: League Game Window</strong> mode, RiftComms locks directly
            onto <code className="text-zinc-300">League of Legends (TM) Client</code> via Win32 window capture—even
            behind your browser on a single monitor—and ignores your desktop when out of game.{" "}
            <strong className="text-amber-300">Set League Video → Window Mode to Borderless</strong> (Windows blocks
            OS capture of Exclusive Fullscreen).
          </p>

          <div className="flex items-start gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 text-[11px] text-emerald-300/90">
            <ShieldCheck size={15} className="mt-0.5 shrink-0" />
            <span>
              Vanguard-safe: uses official Riot localhost API + standard Windows window/display capture only. Zero
              memory reading or DirectX hooks.
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
