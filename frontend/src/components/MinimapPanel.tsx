import { Eye, EyeSlash, ShieldCheck } from "@phosphor-icons/react";
import type { PublicConfig, RuntimeConfigPatch } from "../types";

interface MinimapPanelProps {
  previewB64: string | null;
  config: PublicConfig | null;
  onUpdateConfig: (patch: RuntimeConfigPatch) => void;
}

export function MinimapPanel({
  previewB64,
  config,
  onUpdateConfig,
}: MinimapPanelProps) {
  const enabled = config?.minimap_capture_enabled ?? false;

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
            Minimap Vision (Optional)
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

      <div className="grid grid-cols-1 items-center gap-4 sm:grid-cols-[150px_1fr]">
        <div className="flex aspect-square w-full max-w-[150px] items-center justify-center overflow-hidden rounded-lg border border-zinc-800 bg-[#090b0f]">
          {enabled && previewB64 ? (
            <img
              src={`data:image/jpeg;base64,${previewB64}`}
              alt="Live minimap capture"
              className="h-full w-full object-cover"
            />
          ) : (
            <span className="px-3 text-center text-[11px] text-zinc-500">
              {enabled ? "Capturing monitor crop..." : "Capture disabled"}
            </span>
          )}
        </div>

        <div className="space-y-2 text-xs text-zinc-400">
          <p className="leading-relaxed">
            When enabled, RiftComms crops only the bottom-right minimap region via standard Windows
            display capture and attaches it to Gemini 3.8 Flash prompts so callouts reflect real side-lane
            wave states and visible rotations.
          </p>
          <div className="flex items-start gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 text-[11px] text-emerald-300/90">
            <ShieldCheck size={15} className="mt-0.5 shrink-0" />
            <span>
              Vanguard-safe architecture: uses official Riot localhost API + OS display capture only. Zero
              memory reading, zero DirectX hooks, zero automation.
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
