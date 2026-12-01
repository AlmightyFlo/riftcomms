import { Compass, FlagBanner, Timer } from "@phosphor-icons/react";
import type { GameStateSnapshot } from "../types";

interface MapControlBarProps {
  state: GameStateSnapshot;
}

export function MapControlBar({ state }: MapControlBarProps) {
  if (!state.connected) return null;

  const teamGoldDiff = state.ally_team_item_gold - state.enemy_team_item_gold;

  return (
    <section className="grid grid-cols-1 gap-3 rounded-xl border border-zinc-800/90 bg-[#10141c] p-4 sm:grid-cols-3">
      {/* Turret Structure Map */}
      <div className="rounded-lg border border-zinc-800/80 bg-[#0c1017] p-3">
        <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
          <FlagBanner size={14} className="text-cyan-400" />
          Tower Map (T1 / T2)
        </div>
        <div className="space-y-1.5 font-mono-tabular text-xs">
          {(["TOP", "MID", "BOT"] as const).map((lane) => {
            const st = state.lanes[lane];
            return (
              <div key={lane} className="flex items-center justify-between">
                <span className="w-8 text-[11px] text-zinc-400">{lane}</span>
                <div className="flex items-center gap-3 text-[11px]">
                  <span className="flex items-center gap-1 text-emerald-400">
                    ALLY
                    <span
                      title="Ally Outer T1"
                      className={`h-2 w-2 rounded-full ${st?.ally_outer_alive ? "bg-emerald-400" : "bg-zinc-700"}`}
                    />
                    <span
                      title="Ally Inner T2"
                      className={`h-2 w-2 rounded-full ${st?.ally_inner_alive ? "bg-emerald-400" : "bg-zinc-700"}`}
                    />
                  </span>
                  <span className="flex items-center gap-1 text-rose-400">
                    ENEMY
                    <span
                      title="Enemy Outer T1"
                      className={`h-2 w-2 rounded-full ${st?.enemy_outer_alive ? "bg-rose-400" : "bg-zinc-700"}`}
                    />
                    <span
                      title="Enemy Inner T2"
                      className={`h-2 w-2 rounded-full ${st?.enemy_inner_alive ? "bg-rose-400" : "bg-zinc-700"}`}
                    />
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Strong Side / Weak Side & Gold Lead */}
      <div className="rounded-lg border border-zinc-800/80 bg-[#0c1017] p-3">
        <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
          <Compass size={14} className="text-cyan-400" />
          Map Strength
        </div>
        <div className="space-y-1.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">Strong Side</span>
            <span className="font-mono-tabular font-semibold text-emerald-300">
              {state.strong_side}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">Weak Side</span>
            <span className="font-mono-tabular font-semibold text-rose-300">
              {state.weak_side}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">Item Gold Diff</span>
            <span
              className={`font-mono-tabular font-semibold ${
                teamGoldDiff >= 0 ? "text-cyan-300" : "text-amber-300"
              }`}
            >
              {teamGoldDiff >= 0 ? `+${teamGoldDiff}g` : `${teamGoldDiff}g`}
            </span>
          </div>
        </div>
      </div>

      {/* Wave Clock & Role Profile */}
      <div className="rounded-lg border border-zinc-800/80 bg-[#0c1017] p-3">
        <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
          <Timer size={14} className="text-cyan-400" />
          Wave &amp; Role Profile
        </div>
        <div className="space-y-1.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">Next Wave</span>
            <span className="font-mono-tabular font-semibold text-zinc-200">
              {state.wave_clock.next_wave_in_sec}s{" "}
              {state.wave_clock.is_next_wave_cannon && (
                <span className="ml-1 rounded bg-amber-400/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                  CANNON
                </span>
              )}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-zinc-500">Teleport</span>
            <span
              className={`font-mono-tabular font-semibold ${
                state.active_has_tp ? "text-cyan-300" : "text-zinc-500"
              }`}
            >
              {state.active_has_tp ? "EQUIPPED" : "NONE"}
            </span>
          </div>
          <div className="truncate text-[11px] text-zinc-400" title={state.active_archetype}>
            {state.active_archetype || "Flex Macro"}
          </div>
        </div>
      </div>
    </section>
  );
}
