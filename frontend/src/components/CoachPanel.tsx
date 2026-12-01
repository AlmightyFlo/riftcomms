import { Crosshair, Eye, ShieldWarning, Timer, Waves } from "@phosphor-icons/react";
import type { CoachState, GameStateSnapshot, WaveAction } from "../types";
import { formatClock } from "../types";

interface CoachPanelProps {
  state: GameStateSnapshot;
}

const ACTION_STYLE: Record<WaveAction, { label: string; cls: string }> = {
  PUSH: { label: "PUSH", cls: "border-emerald-400/50 bg-emerald-400/15 text-emerald-200" },
  SLOW_PUSH: { label: "SLOW PUSH", cls: "border-cyan-400/50 bg-cyan-400/15 text-cyan-200" },
  FREEZE: { label: "FREEZE", cls: "border-sky-300/50 bg-sky-300/15 text-sky-100" },
  CRASH_RECALL: { label: "CRASH & RECALL", cls: "border-violet-400/50 bg-violet-400/15 text-violet-200" },
  ROTATE: { label: "ROTATE", cls: "border-amber-400/50 bg-amber-400/15 text-amber-200" },
  PLAY_SAFE: { label: "PLAY SAFE", cls: "border-orange-400/50 bg-orange-400/15 text-orange-200" },
  HOLD: { label: "HOLD", cls: "border-zinc-600 bg-zinc-800/60 text-zinc-200" },
  NONE: { label: "—", cls: "border-zinc-800 bg-zinc-900 text-zinc-500" },
};

const DANGER_STYLE = {
  low: "text-emerald-300 border-emerald-400/30 bg-emerald-400/10",
  medium: "text-amber-300 border-amber-400/40 bg-amber-400/10",
  high: "text-rose-200 border-rose-500/60 bg-rose-500/20 animate-pulse",
} as const;

const JG_STATUS: Record<CoachState["jungler"]["status"], { label: string; cls: string }> = {
  visible: { label: "ON MINIMAP", cls: "bg-rose-500/25 text-rose-200" },
  missing: { label: "MISSING", cls: "bg-orange-500/25 text-orange-200" },
  farming: { label: "FARMING", cls: "bg-emerald-500/20 text-emerald-200" },
  dead: { label: "DEAD", cls: "bg-zinc-700/60 text-zinc-200" },
  in_base: { label: "IN BASE", cls: "bg-cyan-500/20 text-cyan-200" },
  unknown: { label: "IN FOG", cls: "bg-zinc-800 text-zinc-400" },
};

// Same coordinates as backend/rift_geometry.py (normalized, blue base bottom-left)
const REGION_CENTERS: Record<string, [number, number]> = {
  top_lane: [0.1, 0.1],
  mid_lane: [0.5, 0.5],
  bot_lane: [0.9, 0.9],
  top_river: [0.3, 0.3],
  bot_river: [0.7, 0.7],
  blue_top_jungle: [0.24, 0.52],
  blue_bot_jungle: [0.5, 0.78],
  red_top_jungle: [0.5, 0.22],
  red_bot_jungle: [0.76, 0.48],
  blue_base: [0.07, 0.93],
  red_base: [0.93, 0.07],
};

const LANE_POINTS: Record<string, [number, number]> = {
  TOP: [0.1, 0.1],
  MID: [0.5, 0.5],
  BOT: [0.9, 0.9],
};

function threatColor(v: number) {
  if (v >= 65) return "#f43f5e";
  if (v >= 40) return "#f59e0b";
  return "#34d399";
}

function RiftMap({ state }: { state: GameStateSnapshot }) {
  const c = state.coach;
  const jg = c.jungler;
  const seen = jg.last_seen_region ? REGION_CENTERS[jg.last_seen_region] : undefined;
  const age = jg.last_seen_time !== null ? state.game_time - jg.last_seen_time : null;
  const fade = age === null ? 0 : Math.max(0.25, 1 - age / 60);
  const S = 100;
  return (
    <svg viewBox={`0 0 ${S} ${S}`} className="h-full w-full" role="img" aria-label="Rift threat map">
      <rect x="0" y="0" width={S} height={S} rx="4" fill="#0c1a14" />
      {/* river */}
      <line x1="4" y1="4" x2="96" y2="96" stroke="#1e3a5f" strokeWidth="7" strokeLinecap="round" />
      {/* lanes */}
      <path d="M8 92 L8 8 L92 8" fill="none" stroke="#3f3f46" strokeWidth="3" />
      <path d="M8 92 L92 92 L92 8" fill="none" stroke="#3f3f46" strokeWidth="3" />
      <line x1="8" y1="92" x2="92" y2="8" stroke="#3f3f46" strokeWidth="3" />
      {/* bases */}
      <circle cx="7" cy="93" r="6" fill="#1d4ed8" opacity="0.7" />
      <circle cx="93" cy="7" r="6" fill="#b91c1c" opacity="0.7" />
      {/* lane threat */}
      {Object.entries(LANE_POINTS).map(([lane, [x, y]]) => {
        const v = jg.lane_threat[lane] ?? 0;
        const mine = c.my_lane === lane;
        return (
          <g key={lane}>
            <circle cx={x * S} cy={y * S} r={6 + v / 12} fill={threatColor(v)} opacity={0.18 + v / 250} />
            {mine && <circle cx={x * S} cy={y * S} r="4" fill="none" stroke="#fde047" strokeWidth="1.2" />}
          </g>
        );
      })}
      {/* live minimap detections */}
      {c.minimap_markers.map((m, i) => (
        <circle
          key={i}
          cx={m.x * S}
          cy={m.y * S}
          r="3"
          fill={m.is_jungler ? "#f43f5e" : "none"}
          stroke="#f43f5e"
          strokeWidth="1"
        />
      ))}
      {/* last seen jungler */}
      {seen && jg.status !== "dead" && (
        <g opacity={fade}>
          <circle cx={seen[0] * S} cy={seen[1] * S} r="7" fill="none" stroke="#f43f5e" strokeWidth="1.5" strokeDasharray="2 2" />
          <text x={seen[0] * S} y={seen[1] * S + 2.5} textAnchor="middle" fontSize="7" fill="#fecdd3" fontWeight="700">
            JG
          </text>
        </g>
      )}
    </svg>
  );
}

export function CoachPanel({ state }: CoachPanelProps) {
  const c = state.coach;
  if (!state.connected) {
    return (
      <section className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
        <div className="flex items-center gap-2">
          <Crosshair size={16} className="text-cyan-400" />
          <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">Live Coach</h2>
        </div>
        <p className="mt-3 text-xs text-zinc-500">
          Wave calls, enemy jungler tracking and gank danger start as soon as a match (or the Simulator) is running.
        </p>
      </section>
    );
  }
  if (!c.enabled) {
    return (
      <section className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4 text-xs text-zinc-500">
        Proactive coach is off. Turn it on in Settings.
      </section>
    );
  }

  const action = ACTION_STYLE[c.wave.action] ?? ACTION_STYLE.NONE;
  const jg = c.jungler;
  const jgStatus = JG_STATUS[jg.status];
  const seenAgo = jg.last_seen_time !== null ? Math.max(0, Math.round(state.game_time - jg.last_seen_time)) : null;
  const t = state.game_time;

  return (
    <section className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Crosshair size={16} className="text-cyan-400" />
          <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">Live Coach</h2>
          {c.my_lane && (
            <span className="rounded bg-zinc-800 px-1.5 py-0.5 font-mono-tabular text-[10px] text-zinc-300">
              {c.my_lane}
            </span>
          )}
        </div>
        {c.ranked_safe && (
          <span className="rounded border border-amber-400/40 bg-amber-400/10 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
            RANKED-SAFE: directives muted
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 gap-3 md:grid-cols-[1fr_1fr_150px]">
        {/* Wave call */}
        <div className="flex flex-col gap-2 rounded-lg border border-zinc-800/80 bg-[#0c1017] p-3">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
            <Waves size={14} /> Wave call
          </div>
          <span className={`w-fit rounded-md border px-2.5 py-1 font-mono-tabular text-sm font-bold ${action.cls}`}>
            {action.label}
          </span>
          <p className="text-sm font-medium leading-snug text-zinc-100">{c.wave.headline || "Waiting for the next decision."}</p>
          <ul className="space-y-0.5 text-[11px] leading-snug text-zinc-400">
            {c.wave.reasons.slice(0, 3).map((r, i) => (
              <li key={i}>• {r}</li>
            ))}
          </ul>
        </div>

        {/* Gank danger + jungler */}
        <div className="flex flex-col gap-2 rounded-lg border border-zinc-800/80 bg-[#0c1017] p-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
              <ShieldWarning size={14} /> Gank danger
            </div>
            <span className={`rounded-md border px-2 py-0.5 font-mono-tabular text-xs font-bold uppercase ${DANGER_STYLE[c.danger_level]}`}>
              {c.danger_level} {c.danger_score}%
            </span>
          </div>
          <div className="space-y-1">
            {(["TOP", "MID", "BOT"] as const).map((lane) => {
              const v = jg.lane_threat[lane] ?? 0;
              return (
                <div key={lane} className="flex items-center gap-2 text-[11px]">
                  <span className={`w-8 font-mono-tabular ${c.my_lane === lane ? "text-yellow-300" : "text-zinc-500"}`}>{lane}</span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded bg-zinc-800">
                    <div className="h-full rounded" style={{ width: `${v}%`, backgroundColor: threatColor(v) }} />
                  </div>
                  <span className="w-8 text-right font-mono-tabular text-zinc-400">{v}%</span>
                </div>
              );
            })}
          </div>
          <div className="mt-1 flex items-center gap-2 border-t border-zinc-800 pt-2 text-xs">
            <Eye size={14} className="text-rose-300" />
            <span className="font-semibold text-zinc-100">{jg.champion || "Enemy jungler"}</span>
            <span className={`rounded px-1.5 py-0.5 text-[10px] font-bold ${jgStatus.cls}`}>{jgStatus.label}</span>
          </div>
          <div className="text-[11px] leading-snug text-zinc-400">
            {jg.status === "dead" ? (
              <>Respawns in {jg.respawn_in}s</>
            ) : seenAgo !== null ? (
              <>
                Last seen <span className="text-zinc-200">{jg.last_seen_label}</span> {seenAgo}s ago
                <span className="text-zinc-500"> ({jg.last_seen_source})</span>
              </>
            ) : (
              <>No sighting yet</>
            )}
            {jg.predicted_side !== "UNKNOWN" && jg.status !== "dead" && (
              <> · likely <span className="text-zinc-200">{jg.predicted_side.toLowerCase()} side</span></>
            )}
            {jg.notes.slice(0, 2).map((n, i) => (
              <div key={i} className="text-zinc-500">{n}</div>
            ))}
          </div>
        </div>

        {/* Mini rift map */}
        <div className="mx-auto aspect-square w-full max-w-[150px]">
          <RiftMap state={state} />
        </div>
      </div>

      {/* Danger timeline */}
      {c.danger_windows.length > 0 && (
        <div className="mt-3 rounded-lg border border-zinc-800/80 bg-[#0c1017] p-3">
          <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
            <Timer size={14} /> Gank danger timeline
          </div>
          <div className="space-y-1">
            {c.danger_windows.map((w, i) => {
              const active = w.start <= t && t <= w.end;
              const mine = !c.my_lane || w.lanes.includes(c.my_lane);
              return (
                <div
                  key={i}
                  className={`flex items-center justify-between gap-2 rounded px-2 py-1 text-[11px] ${
                    active && mine
                      ? "bg-rose-500/15 text-rose-100"
                      : active
                        ? "bg-amber-400/10 text-amber-100"
                        : "text-zinc-400"
                  } ${mine ? "" : "opacity-60"}`}
                >
                  <span className="truncate">
                    {w.label}
                    {w.lanes.length > 0 && w.lanes.length < 3 && (
                      <span className="text-zinc-500"> · {w.lanes.join("/")}</span>
                    )}
                  </span>
                  <span className="shrink-0 font-mono-tabular">
                    {active ? `NOW → ${formatClock(w.end)}` : `${formatClock(w.start)} (in ${formatClock(w.start - t)})`}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </section>
  );
}
