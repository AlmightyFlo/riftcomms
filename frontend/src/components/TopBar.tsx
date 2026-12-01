import {
  Broadcast,
  GearSix,
  Play,
  Radio,
  SlidersHorizontal,
  SpeakerHigh,
  SpeakerSlash,
} from "@phosphor-icons/react";
import type { DataSourceMode, GameStateSnapshot, PublicConfig } from "../types";
import { formatClock } from "../types";

interface TopBarProps {
  wsConnected: boolean;
  state: GameStateSnapshot;
  config: PublicConfig | null;
  muted: boolean;
  onToggleMute: () => void;
  onSwitchSource: (source: DataSourceMode) => void;
  onOpenSettings: () => void;
  onJumpSim: (timeSec: number) => void;
  onResetSim: () => void;
}

export function TopBar({
  wsConnected,
  state,
  config,
  muted,
  onToggleMute,
  onSwitchSource,
  onOpenSettings,
  onJumpSim,
  onResetSim,
}: TopBarProps) {
  const isSim = (config?.data_source ?? state.source) === "simulator";

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-800/80 bg-[#090b0f]/90 backdrop-blur-md">
      <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
        {/* Brand & Status */}
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-400/30 bg-cyan-400/10 text-cyan-300">
              <Broadcast size={20} weight="duotone" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold tracking-wider text-zinc-100 uppercase">
                  RiftComms
                </span>
                <span className="rounded border border-zinc-800 bg-zinc-900 px-1.5 py-0.5 font-mono-tabular text-[10px] text-zinc-400">
                  {config?.has_gemini_key ? config.gemini_model : "OFFLINE ENGINE"}
                </span>
              </div>
              <p className="text-xs text-zinc-500">
                Real-Time AI Macro Shotcaller
              </p>
            </div>
          </div>

          <div className="hidden h-6 w-px bg-zinc-800 sm:block" />

          {/* Connection Badge */}
          <div className="flex items-center gap-2 rounded-full border border-zinc-800 bg-zinc-900/90 px-3 py-1 text-xs">
            <span
              className={`h-2 w-2 rounded-full ${
                !wsConnected
                  ? "bg-rose-500"
                  : state.connected
                    ? isSim
                      ? "bg-amber-400"
                      : "bg-emerald-400"
                    : "bg-zinc-500"
              }`}
            />
            <span className="font-medium text-zinc-200">
              {!wsConnected
                ? "Backend Offline"
                : state.connected
                  ? isSim
                    ? "Match Simulator"
                    : "Live League Match"
                  : "Waiting for Active Match"}
            </span>
          </div>
        </div>

        {/* Center Match Scoreboard */}
        {state.connected && (
          <div className="flex items-center gap-4 rounded-lg border border-zinc-800/90 bg-[#10141c] px-4 py-1.5">
            <div className="font-mono-tabular text-lg font-semibold tracking-tight text-cyan-300">
              {formatClock(state.game_time)}
            </div>
            <div className="h-4 w-px bg-zinc-800" />
            <div className="flex items-center gap-3 font-mono-tabular text-xs">
              <span className="text-zinc-400">
                KILLS{" "}
                <strong className="text-emerald-400">{state.ally_kills}</strong>
                <span className="mx-1 text-zinc-600">/</span>
                <strong className="text-rose-400">{state.enemy_kills}</strong>
              </span>
              <span className="hidden text-zinc-400 md:inline">
                TOWERS{" "}
                <strong className="text-zinc-100">{state.ally_towers_taken}</strong>
                <span className="mx-1 text-zinc-600">-</span>
                <strong className="text-zinc-400">{state.enemy_towers_taken}</strong>
              </span>
              <span className="hidden text-zinc-400 md:inline">
                DRAGS{" "}
                <strong className="text-cyan-300">{state.ally_dragons}</strong>
                <span className="mx-1 text-zinc-600">-</span>
                <strong className="text-zinc-400">{state.enemy_dragons}</strong>
              </span>
            </div>
          </div>
        )}

        {/* Controls */}
        <div className="flex items-center gap-2">
          {/* Source Toggle */}
          <div className="flex rounded-lg border border-zinc-800 bg-zinc-950 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => onSwitchSource("live")}
              className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition ${
                !isSim
                  ? "bg-zinc-800 text-zinc-100"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <Radio size={14} />
              Live API
            </button>
            <button
              type="button"
              onClick={() => onSwitchSource("simulator")}
              className={`flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition ${
                isSim
                  ? "bg-cyan-500/20 text-cyan-200"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <Play size={14} weight="fill" />
              Simulator
            </button>
          </div>

          <button
            type="button"
            onClick={onToggleMute}
            title={muted ? "Unmute Voice Comms" : "Mute Voice Comms"}
            className={`flex h-8 w-8 items-center justify-center rounded-lg border transition ${
              muted
                ? "border-rose-500/40 bg-rose-500/10 text-rose-300"
                : "border-zinc-800 bg-zinc-900 text-zinc-200 hover:border-zinc-700"
            }`}
          >
            {muted ? <SpeakerSlash size={16} /> : <SpeakerHigh size={16} />}
          </button>

          <button
            type="button"
            onClick={onOpenSettings}
            className="flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-medium text-zinc-200 transition hover:border-cyan-400/40 hover:text-cyan-200"
          >
            <GearSix size={15} />
            <span className="hidden sm:inline">Settings</span>
          </button>
        </div>
      </div>

      {/* Simulator Time Jump Strip */}
      {isSim && (
        <div className="border-t border-zinc-800/70 bg-[#0d1118]">
          <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-2 px-4 py-1.5 text-xs sm:px-6">
            <div className="flex items-center gap-2 text-zinc-400">
              <SlidersHorizontal size={14} className="text-cyan-400" />
              <span>Simulator Mode ({config?.simulator_speed ?? 6}x speed):</span>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => onJumpSim(250)}
                className="rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 text-zinc-300 hover:border-cyan-400/40 hover:text-cyan-200"
              >
                04:10 Early Drag
              </button>
              <button
                type="button"
                onClick={() => onJumpSim(730)}
                className="rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 text-zinc-300 hover:border-cyan-400/40 hover:text-cyan-200"
              >
                12:10 First Tower
              </button>
              <button
                type="button"
                onClick={() => onJumpSim(800)}
                className="rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 text-zinc-300 hover:border-cyan-400/40 hover:text-cyan-200"
              >
                13:20 Plates &amp; Pick
              </button>
              <button
                type="button"
                onClick={() => onJumpSim(1145)}
                className="rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 text-zinc-300 hover:border-cyan-400/40 hover:text-cyan-200"
              >
                19:05 Baron Prep
              </button>
              <button
                type="button"
                onClick={onResetSim}
                className="rounded border border-zinc-700 bg-zinc-800 px-2 py-0.5 font-medium text-zinc-200 hover:bg-zinc-700"
              >
                Reset
              </button>
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
