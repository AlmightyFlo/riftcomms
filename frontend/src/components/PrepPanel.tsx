import { Brain, Sword } from "@phosphor-icons/react";
import type { GamePlan, MatchupPrep } from "../types";
import { formatClock } from "../types";

function List({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <div className="mb-1 text-[10px] font-semibold tracking-wider text-zinc-500 uppercase">{title}</div>
      <ul className="space-y-0.5 text-[12px] leading-snug text-zinc-300">
        {items.map((t, i) => (
          <li key={i}>• {t}</li>
        ))}
      </ul>
    </div>
  );
}

export function PrepPanel({ prep, plan }: { prep: MatchupPrep; plan: GamePlan | null }) {
  if (prep.phase === "none" && !plan) return null;
  return (
    <section className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
      {plan && (
        <div className="mb-3 rounded-lg border border-cyan-400/30 bg-cyan-400/5 p-3">
          <div className="mb-1 flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-cyan-300 uppercase">
              <Brain size={14} /> Strategic read
            </div>
            <span className="font-mono-tabular text-[10px] text-zinc-500">
              {formatClock(plan.game_time)} · {plan.source.startsWith("gemini") ? "AI" : "rules"} · {plan.trigger}
            </span>
          </div>
          <p className="text-sm font-medium text-zinc-100">{plan.next_90s}</p>
          <div className="mt-1.5 grid gap-1 text-[12px] text-zinc-400 sm:grid-cols-3">
            <div>
              <span className="text-zinc-500">Win con: </span>
              {plan.win_condition}
            </div>
            <div>
              <span className="text-zinc-500">Focus: </span>
              {plan.focus}
            </div>
            <div>
              <span className="text-zinc-500">Risk: </span>
              {plan.risk}
            </div>
          </div>
        </div>
      )}

      {prep.phase !== "none" && (
        <>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sword size={16} className="text-cyan-400" />
              <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
                Matchup prep {prep.phase === "champ_select" ? "(champ select)" : ""}
              </h2>
            </div>
            <span className="font-mono-tabular text-[10px] text-zinc-500">
              {prep.source.startsWith("gemini") ? "AI plan" : "rule-based"}
            </span>
          </div>
          <p className="mb-2 text-sm font-semibold text-zinc-100">{prep.headline}</p>
          <div className="grid gap-3 md:grid-cols-3">
            <List title="Lane plan" items={prep.lane_plan} />
            <List title="Power spikes" items={prep.power_spikes} />
            <List title="Enemy jungler" items={prep.jungle_threat} />
          </div>
          {prep.win_condition && (
            <p className="mt-2 text-[12px] text-zinc-400">
              <span className="text-zinc-500">Win condition: </span>
              {prep.win_condition}
            </p>
          )}
        </>
      )}
    </section>
  );
}
