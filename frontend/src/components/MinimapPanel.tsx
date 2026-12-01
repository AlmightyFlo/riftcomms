import { useEffect, useRef, useState } from "react";
import { ArrowsOutSimple, Eye, EyeSlash, MagicWand, Monitor, ShieldCheck } from "@phosphor-icons/react";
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

// League HUD minimap scale presets (true 1:1 square on 16:9; slider adapts to any aspect ratio)
const SCALE_PRESETS = [
  { label: "75%", scale: 0.75 },
  { label: "100%", scale: 1.0 },
  { label: "125%", scale: 1.25 },
  { label: "150%", scale: 1.5 },
  { label: "200%", scale: 2.0 },
];

export function MinimapPanel({
  markers = [],
  previewB64,
  minimapStatus,
  config,
  onUpdateConfig,
}: MinimapPanelProps) {
  const [monitors, setMonitors] = useState<MonitorInfo[]>([]);
  const [autoFitNote, setAutoFitNote] = useState<string>("");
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

  const activeMon = monitors.find((m) => m.index === monIndex) ?? monitors[0];
  const aspect = activeMon && activeMon.height > 0 ? activeMon.width / activeMon.height : 16 / 9;

  const curLeft = config?.minimap_region_left ?? 0.83;
  const curTop = config?.minimap_region_top ?? 0.698;
  const curBottom = config?.minimap_region_bottom ?? 0.994;
  const isLeftCorner = curLeft < 0.2;
  const syncedHeightPct = Math.round(Math.max(0.16, Math.min(0.48, curBottom - curTop)) * 1000) / 10;

  const [draftHeightPct, setDraftHeightPct] = useState<number>(syncedHeightPct);
  const draggingRef = useRef(false);
  const debounceRef = useRef<number | null>(null);

  useEffect(() => {
    if (!draggingRef.current) {
      setDraftHeightPct(syncedHeightPct);
    }
  }, [syncedHeightPct]);

  useEffect(() => {
    return () => {
      if (debounceRef.current) window.clearTimeout(debounceRef.current);
    };
  }, []);

  const applySquareHeight = (heightFrac: number, flippedLeft = isLeftCorner) => {
    const h = Math.max(0.15, Math.min(0.5, heightFrac));
    const w = h / Math.max(1, aspect);
    const marginY = 0.006;
    const marginX = 0.004;
    const bottom = Number((1 - marginY).toFixed(4));
    const top = Number(Math.max(0, bottom - h).toFixed(4));
    const left = flippedLeft ? marginX : Number(Math.max(0, 1 - marginX - w).toFixed(4));
    const right = flippedLeft ? Number(Math.min(1, marginX + w).toFixed(4)) : Number((1 - marginX).toFixed(4));
    onUpdateConfig({
      minimap_region_left: left,
      minimap_region_top: top,
      minimap_region_right: right,
      minimap_region_bottom: bottom,
    });
  };

  const handleSliderChange = (pct: number) => {
    draggingRef.current = true;
    setDraftHeightPct(pct);
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      applySquareHeight(pct / 100);
    }, 160);
  };

  const handleSliderCommit = (pct: number) => {
    draggingRef.current = false;
    if (debounceRef.current) {
      window.clearTimeout(debounceRef.current);
      debounceRef.current = null;
    }
    applySquareHeight(pct / 100);
  };

  const applyLeagueScale = (scale: number) => {
    const hFrac = Math.max(0.16, Math.min(0.48, 0.185 + 0.11 * scale));
    applySquareHeight(hFrac);
    setAutoFitNote("");
  };

  const handleAutoFit = async () => {
    try {
      const res = await fetch("/api/minimap/auto-fit", { method: "POST" });
      if (res.ok) {
        const data = await res.json();
        setAutoFitNote(
          data.found_config
            ? `Synced from LoL config: ${Math.round(data.minimap_scale * 100)}% scale (${data.flipped_left ? "bottom-left" : "bottom-right"})`
            : "Applied 100% square fit (PersistedSettings.json not found — fine-tune with slider below)"
        );
      }
    } catch {
      setAutoFitNote("Auto-fit failed");
    }
  };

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

      <div className="grid grid-cols-1 items-start gap-4 sm:grid-cols-[204px_1fr]">
        {/* Preview Box */}
        <div className="relative flex aspect-square w-full max-w-[204px] items-center justify-center overflow-hidden rounded-lg border border-zinc-800 bg-[#090b0f]">
          {enabled && previewB64 ? (
            <>
              <img
                src={`data:image/jpeg;base64,${previewB64}`}
                alt="Live minimap capture"
                className="h-full w-full object-contain"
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
          {/* Capture Source & Auto-Fit */}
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

            <button
              type="button"
              onClick={() => void handleAutoFit()}
              className="inline-flex items-center gap-1.5 rounded-md border border-cyan-400/35 bg-cyan-400/10 px-2.5 py-1 text-[11px] font-medium text-cyan-200 hover:bg-cyan-400/20"
            >
              <MagicWand size={13} />
              Auto-Fit from LoL Config
            </button>
          </div>

          {/* Scale Presets + Live Square Size Slider */}
          <div className="space-y-2 rounded-lg border border-zinc-800/80 bg-[#0c1017] p-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1">
                <span className="mr-1 text-[11px] text-zinc-500">LoL Scale:</span>
                {SCALE_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => applyLeagueScale(p.scale)}
                    className="rounded border border-zinc-800 bg-[#090b0f] px-2 py-0.5 font-mono-tabular text-[11px] text-zinc-300 hover:border-cyan-400/40 hover:text-cyan-200"
                  >
                    {p.label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                onClick={() => applySquareHeight(curBottom - curTop, !isLeftCorner)}
                className="rounded border border-zinc-800 bg-[#090b0f] px-2 py-0.5 text-[11px] text-zinc-300 hover:border-cyan-400/40"
              >
                Corner: {isLeftCorner ? "Bottom-Left" : "Bottom-Right"}
              </button>
            </div>

            <div className="flex items-center gap-3">
              <span className="flex shrink-0 items-center gap-1 text-[11px] text-zinc-400">
                <ArrowsOutSimple size={13} className="text-cyan-400" />
                Crop Size: <strong className="font-mono-tabular text-zinc-200">{draftHeightPct}%</strong>
              </span>
              <input
                type="range"
                min={16}
                max={48}
                step={0.5}
                value={draftHeightPct}
                onChange={(e) => handleSliderChange(Number(e.target.value))}
                onPointerUp={(e) => handleSliderCommit(Number((e.target as HTMLInputElement).value))}
                onKeyUp={(e) => handleSliderCommit(Number((e.target as HTMLInputElement).value))}
                className="w-full accent-cyan-400"
              />
            </div>

            {autoFitNote && (
              <div className="text-[11px] text-cyan-300">{autoFitNote}</div>
            )}
          </div>

          {/* Live Capture Status */}
          {enabled && minimapStatus && (
            <div className="rounded-md border border-zinc-800 bg-[#0c1017] px-3 py-1.5 font-mono-tabular text-[11px] text-zinc-300">
              Status: {minimapStatus}
            </div>
          )}

          <p className="leading-relaxed text-zinc-300">
            <strong className="text-cyan-300">Jungle tracking:</strong> with capture on, RiftComms looks for red enemy
            icons on your minimap every tick. Drag <strong className="text-zinc-100">Crop Size</strong> (or click{" "}
            <strong className="text-zinc-100">Auto-Fit</strong>) until all 4 borders of your minimap sit cleanly inside
            the square so marker rings align.
          </p>

          <div className="flex items-start gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 text-[11px] text-emerald-300/90">
            <ShieldCheck size={15} className="mt-0.5 shrink-0" />
            <span>
              Vanguard-safe: uses official Riot localhost API + standard Windows window/display capture only. Set League
              Video → Window Mode to <strong>Borderless</strong>.
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
