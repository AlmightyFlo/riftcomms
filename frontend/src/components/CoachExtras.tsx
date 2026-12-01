import { Binoculars, Coins, Lightning, Tree } from "@phosphor-icons/react";
import type { GameStateSnapshot } from "../types";

const RECALL_STYLE: Record<string, string> = {
  STAY: "border-zinc-700 bg-zinc-800/60 text-zinc-200",
  RECALL_AFTER_WAVE: "border-violet-400/50 bg-violet-400/15 text-violet-200",
  RECALL_NOW: "border-rose-400/50 bg-rose-400/15 text-rose-200",
  OVERSTAYING: "border-rose-400/60 bg-rose-500/20 text-rose-100",
};

const SPELL_SHORT: Record<string, string> = {
  Flash: "F",
  Teleport: "TP",
  "Unleashed Teleport": "TP",
  Ignite: "IGN",
  Exhaust: "EXH",
  Heal: "H",
  Barrier: "B",
  Cleanse: "CLN",
  Ghost: "G",
};

const POS_SHORT: Record<string, string> = { TOP: "TOP", JUNGLE: "JGL", MIDDLE: "MID", BOTTOM: "ADC", UTILITY: "SUP" };

interface Props {
  state: GameStateSnapshot;
  onMarkSpell: (champion: string, spell: string) => void;
}

export function CoachExtras({ state, onMarkSpell }: Props) {
  const c = state.coach;
  if (!state.connected || !c.enabled) return null;
  const r = c.recall;

  const byChamp = new Map<string, typeof c.spells>();
  for (const sp of c.spells) {
    const arr = byChamp.get(sp.champion) ?? [];
    arr.push(sp);
    byChamp.set(sp.champion, arr);
  }

  return (
    <section className="grid grid-cols-1 gap-3 md:grid-cols-2">
      {/* Enemy summoner spells (manual marks) */}
      <div className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-3 md:col-span-2">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
            <Lightning size={14} /> Enemy summoners
          </div>
          <span className="text-[10px] text-zinc-500">Click when you see it used (or say "mid flash"). Click again to clear.</span>
        </div>
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-5">
          {[...byChamp.entries()].map(([champ, spells]) => (
            <div key={champ} className="rounded-md border border-zinc-800 bg-[#0c1017] px-2 py-1.5">
              <div className="mb-1 truncate text-[11px] text-zinc-300">
                <span className="font-mono-tabular text-zinc-500">{POS_SHORT[spells[0].position] ?? ""} </span>
                {champ}
              </div>
              <div className="flex gap-1">
                {spells.map((sp) => (
                  <button
                    key={sp.spell}
                    type="button"
                    onClick={() => onMarkSpell(champ, sp.spell)}
                    title={sp.up ? `Mark ${sp.spell} used` : `${sp.spell} back in ${sp.seconds_left}s (click to clear)`}
                    className={`min-w-[2.6rem] rounded px-1.5 py-1 font-mono-tabular text-[11px] font-semibold transition ${
                      sp.up
                        ? "border border-emerald-400/30 bg-emerald-400/10 text-emerald-200 hover:bg-emerald-400/20"
                        : "border border-rose-400/50 bg-rose-500/20 text-rose-100"
                    }`}
                  >
                    {sp.up ? SPELL_SHORT[sp.spell] ?? sp.spell : `${sp.seconds_left}s`}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Recall coach */}
      <div className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-3">
        <div className="mb-2 flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
            <Coins size={14} /> Recall timing
          </div>
          <span className={`rounded border px-2 py-0.5 font-mono-tabular text-[10px] font-bold ${RECALL_STYLE[r.verdict]}`}>
            {r.verdict.replace(/_/g, " ")}
          </span>
        </div>
        <p className="text-sm font-medium text-zinc-100">{r.headline}</p>
        {r.target_item && (
          <div className="mt-1.5">
            <div className="flex justify-between text-[11px] text-zinc-400">
              <span>Next item: {r.target_item}</span>
              <span className="font-mono-tabular">
                {r.gold}/{r.remaining_cost}g
              </span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded bg-zinc-800">
              <div
                className="h-full rounded bg-violet-400"
                style={{ width: `${Math.min(100, (r.gold / Math.max(1, r.remaining_cost)) * 100)}%` }}
              />
            </div>
          </div>
        )}
        <ul className="mt-1.5 space-y-0.5 text-[11px] text-zinc-400">
          {r.reasons.map((x, i) => (
            <li key={i}>• {x}</li>
          ))}
        </ul>
      </div>

      {/* Vision */}
      <div className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-3">
        <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
          <Binoculars size={14} /> Vision
        </div>
        {c.vision.length === 0 ? (
          <p className="text-[12px] text-zinc-500">Nothing to ward right now.</p>
        ) : (
          <ul className="space-y-1">
            {c.vision.map((v) => (
              <li
                key={v.key}
                className={`rounded px-2 py-1 text-[12px] ${
                  v.priority === "high"
                    ? "bg-amber-400/15 text-amber-100"
                    : v.priority === "medium"
                      ? "bg-zinc-800/70 text-zinc-200"
                      : "text-zinc-400"
                }`}
              >
                {v.text}
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Jungle coach */}
      {c.jungle && (
        <div className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-3 md:col-span-2">
          <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-zinc-400 uppercase">
            <Tree size={14} /> Jungle coach
          </div>
          <div className="grid gap-2 sm:grid-cols-3">
            {c.jungle.gank_targets.map((g) => (
              <div
                key={g.lane}
                className={`rounded-md border p-2 ${
                  g.verdict === "GANK"
                    ? "border-emerald-400/50 bg-emerald-400/10"
                    : g.verdict === "AVOID"
                      ? "border-zinc-800 bg-zinc-900/60 opacity-70"
                      : "border-zinc-700 bg-[#0c1017]"
                }`}
              >
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-zinc-100">{g.lane}</span>
                  <span className="font-mono-tabular text-zinc-300">
                    {g.verdict} {g.score}
                  </span>
                </div>
                <ul className="mt-1 space-y-0.5 text-[11px] text-zinc-400">
                  {g.reasons.map((x, i) => (
                    <li key={i}>• {x}</li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div className="mt-2 space-y-1 text-[12px] text-zinc-300">
            {c.jungle.counter_jungle && <p>⚔ {c.jungle.counter_jungle}</p>}
            {c.jungle.objective_plan && <p>🐉 {c.jungle.objective_plan}</p>}
            {c.jungle.path_hint && <p className="text-zinc-500">{c.jungle.path_hint}</p>}
          </div>
        </div>
      )}
    </section>
  );
}
