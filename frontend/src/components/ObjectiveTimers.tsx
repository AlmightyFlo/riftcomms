import { ClockCountdown, Flame, Shield, Skull, Sword } from "@phosphor-icons/react";
import type { ObjectiveTimer } from "../types";
import { formatClock } from "../types";

interface ObjectiveTimersProps {
  objectives: ObjectiveTimer[];
  connected: boolean;
}

function getIcon(key: string) {
  switch (key) {
    case "dragon":
      return <Flame size={16} weight="duotone" />;
    case "baron":
      return <Skull size={16} weight="duotone" />;
    case "herald":
    case "grubs":
      return <Sword size={16} weight="duotone" />;
    default:
      return <Shield size={16} weight="duotone" />;
  }
}

export function ObjectiveTimers({ objectives, connected }: ObjectiveTimersProps) {
  return (
    <section className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <ClockCountdown size={16} className="text-cyan-400" />
          <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
            Objective Timers
          </h2>
        </div>
        <span className="font-mono-tabular text-[11px] text-zinc-500">
          {connected ? "AUTO-SYNCED" : "STANDBY"}
        </span>
      </div>

      {!connected || objectives.length === 0 ? (
        <div className="rounded-lg border border-dashed border-zinc-800 bg-zinc-950/60 px-4 py-6 text-center text-xs text-zinc-500">
          Timers activate automatically when a League match or Simulator starts.
        </div>
      ) : (
        <div className="space-y-2">
          {objectives.map((obj) => {
            const isUp = obj.status === "up";
            const isSoon = obj.status === "spawning_soon";
            const isExpired = obj.status === "expired";

            return (
              <div
                key={obj.key}
                className={`flex items-center justify-between rounded-lg border px-3 py-2.5 transition ${
                  isSoon
                    ? "border-amber-400/50 bg-amber-400/10"
                    : isUp
                      ? "border-emerald-400/40 bg-emerald-400/10"
                      : isExpired
                        ? "border-zinc-800/60 bg-zinc-950/40 opacity-50"
                        : "border-zinc-800/80 bg-[#0c1017]"
                }`}
              >
                <div className="flex items-center gap-2.5">
                  <span
                    className={
                      isSoon
                        ? "text-amber-300"
                        : isUp
                          ? "text-emerald-300"
                          : "text-zinc-400"
                    }
                  >
                    {getIcon(obj.key)}
                  </span>
                  <div>
                    <div className="text-sm font-medium text-zinc-100">{obj.name}</div>
                    <div className="text-[11px] text-zinc-400">{obj.detail}</div>
                  </div>
                </div>

                <div className="text-right">
                  {isUp ? (
                    <span className="rounded bg-emerald-400/20 px-2 py-0.5 font-mono-tabular text-xs font-semibold text-emerald-300">
                      LIVE
                    </span>
                  ) : isExpired ? (
                    <span className="font-mono-tabular text-xs text-zinc-500">DONE</span>
                  ) : (
                    <span
                      className={`font-mono-tabular text-sm font-semibold ${
                        isSoon ? "text-amber-300" : "text-zinc-200"
                      }`}
                    >
                      {formatClock(obj.seconds_remaining)}
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
