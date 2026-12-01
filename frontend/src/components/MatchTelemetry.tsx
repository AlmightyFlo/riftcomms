import { Coins, Crosshair, Heart, UsersThree } from "@phosphor-icons/react";
import type { GameStateSnapshot } from "../types";

interface MatchTelemetryProps {
  state: GameStateSnapshot;
}

export function MatchTelemetry({ state }: MatchTelemetryProps) {
  const goldPct = Math.min(100, Math.round((state.current_gold / 1450) * 100));
  const shouldReset = state.current_gold >= 1300;

  const allies = state.players.filter((p) => p.team === state.active_team);
  const enemies = state.players.filter((p) => p.team !== state.active_team);

  return (
    <section className="flex flex-col gap-4">
      {/* Active Player Card */}
      <div className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Crosshair size={16} className="text-cyan-400" />
            <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
              Your Telemetry
            </h2>
          </div>
          {state.connected && (
            <span className="rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 font-mono-tabular text-[11px] text-zinc-300">
              {state.active_position || "FLEX"} • LVL {state.active_level}
            </span>
          )}
        </div>

        {!state.connected ? (
          <p className="text-xs text-zinc-500">
            Waiting for active summoner data from Riot Live Client API.
          </p>
        ) : (
          <div className="space-y-3">
            <div className="flex items-baseline justify-between">
              <div>
                <div className="text-base font-semibold text-zinc-100">
                  {state.active_champion || "Champion"}
                </div>
                <div className="text-xs text-zinc-500">{state.active_player_name}</div>
              </div>
              <div className="flex items-center gap-1.5 font-mono-tabular text-xs text-emerald-300">
                <Heart size={14} weight="fill" />
                {state.current_hp_pct}% HP
              </div>
            </div>

            {/* Unspent Gold Breakpoint Bar */}
            <div className="rounded-lg border border-zinc-800/80 bg-[#0c1017] p-3">
              <div className="mb-1.5 flex items-center justify-between text-xs">
                <span className="flex items-center gap-1.5 text-zinc-400">
                  <Coins size={14} className="text-amber-400" />
                  Unspent Gold
                </span>
                <span
                  className={`font-mono-tabular font-semibold ${
                    shouldReset ? "text-amber-300" : "text-zinc-200"
                  }`}
                >
                  {state.current_gold.toLocaleString()}g
                  {shouldReset && " • RESET WINDOW"}
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                <div
                  className={`h-full rounded-full transition-all duration-300 ${
                    shouldReset ? "bg-amber-400" : "bg-cyan-400"
                  }`}
                  style={{ width: `${goldPct}%` }}
                />
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Team Roster & Death Timers */}
      {state.connected && state.players.length > 0 && (
        <div className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
          <div className="mb-3 flex items-center gap-2">
            <UsersThree size={16} className="text-cyan-400" />
            <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
              Roster &amp; Respawn Watch
            </h2>
          </div>

          <div className="grid grid-cols-1 gap-3">
            <div>
              <div className="mb-1.5 font-mono-tabular text-[10px] font-semibold tracking-wider text-rose-400 uppercase">
                Enemy Team
              </div>
              <div className="space-y-1">
                {enemies.map((p) => (
                  <div
                    key={p.riot_id + p.champion}
                    className={`flex items-center justify-between rounded-md border px-2.5 py-1.5 text-xs ${
                      p.is_dead
                        ? "border-rose-500/40 bg-rose-500/10"
                        : "border-zinc-800/70 bg-[#0c1017]"
                    }`}
                  >
                    <div className="flex items-center gap-2 truncate">
                      <span className="w-7 font-mono-tabular text-[10px] text-zinc-500">
                        {p.position.slice(0, 3) || "---"}
                      </span>
                      <span className="font-medium text-zinc-200">{p.champion}</span>
                    </div>
                    <div className="flex items-center gap-2.5 font-mono-tabular text-[11px]">
                      <span className="text-zinc-400">
                        {p.kills}/{p.deaths}/{p.assists}
                      </span>
                      {p.is_dead ? (
                        <span className="rounded bg-rose-500/20 px-1.5 py-0.5 font-semibold text-rose-300">
                          {Math.ceil(p.respawn_timer)}s
                        </span>
                      ) : (
                        <span className="text-zinc-500">{p.cs} cs</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <div className="mb-1.5 font-mono-tabular text-[10px] font-semibold tracking-wider text-emerald-400 uppercase">
                Ally Team
              </div>
              <div className="space-y-1">
                {allies.map((p) => (
                  <div
                    key={p.riot_id + p.champion}
                    className={`flex items-center justify-between rounded-md border px-2.5 py-1.5 text-xs ${
                      p.champion === state.active_champion
                        ? "border-cyan-400/35 bg-cyan-400/10"
                        : "border-zinc-800/70 bg-[#0c1017]"
                    }`}
                  >
                    <div className="flex items-center gap-2 truncate">
                      <span className="w-7 font-mono-tabular text-[10px] text-zinc-500">
                        {p.position.slice(0, 3) || "---"}
                      </span>
                      <span className="font-medium text-zinc-200">{p.champion}</span>
                    </div>
                    <div className="flex items-center gap-2.5 font-mono-tabular text-[11px]">
                      <span className="text-zinc-400">
                        {p.kills}/{p.deaths}/{p.assists}
                      </span>
                      {p.is_dead ? (
                        <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-zinc-300">
                          {Math.ceil(p.respawn_timer)}s
                        </span>
                      ) : (
                        <span className="text-zinc-500">{p.cs} cs</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
