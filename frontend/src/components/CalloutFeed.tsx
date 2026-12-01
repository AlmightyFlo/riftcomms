import {
  Eye,
  Lightning,
  MegaphoneSimple,
  SpeakerHigh,
  Waveform,
} from "@phosphor-icons/react";
import type { CalloutMessage, CalloutPriority } from "../types";
import { formatClock } from "../types";

interface CalloutFeedProps {
  callouts: CalloutMessage[];
  onReplay: (callout: CalloutMessage) => void;
}

const PRIORITY_STYLES: Record<
  CalloutPriority,
  { badge: string; border: string; glow: string }
> = {
  urgent: {
    badge: "bg-rose-500/20 text-rose-300 border-rose-500/40",
    border: "border-rose-500/50",
    glow: "bg-rose-500/[0.07]",
  },
  macro: {
    badge: "bg-cyan-400/15 text-cyan-300 border-cyan-400/35",
    border: "border-cyan-400/40",
    glow: "bg-cyan-400/[0.06]",
  },
  tempo: {
    badge: "bg-amber-400/15 text-amber-300 border-amber-400/35",
    border: "border-amber-400/40",
    glow: "bg-amber-400/[0.06]",
  },
  qa: {
    badge: "bg-emerald-400/15 text-emerald-300 border-emerald-400/35",
    border: "border-emerald-400/40",
    glow: "bg-emerald-400/[0.06]",
  },
};

export function CalloutFeed({ callouts, onReplay }: CalloutFeedProps) {
  const latest = callouts[0];
  const history = callouts.slice(1);

  return (
    <section className="flex flex-col gap-4">
      {/* Glanceable Hero Active Callout */}
      <div
        className={`rounded-xl border p-5 transition-colors ${
          latest
            ? `${PRIORITY_STYLES[latest.priority].border} ${PRIORITY_STYLES[latest.priority].glow}`
            : "border-zinc-800/90 bg-[#10141c]"
        }`}
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <MegaphoneSimple size={17} className="text-cyan-400" weight="duotone" />
            <span className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
              Active Comms Callout
            </span>
            {latest && (
              <span
                className={`rounded border px-2 py-0.5 font-mono-tabular text-[10px] font-semibold uppercase ${PRIORITY_STYLES[latest.priority].badge}`}
              >
                {latest.category_label}
              </span>
            )}
          </div>

          {latest && (
            <div className="flex items-center gap-2 font-mono-tabular text-[11px] text-zinc-400">
              <span>{formatClock(latest.game_time)}</span>
              <span>•</span>
              <span>{latest.provider}</span>
              <span>•</span>
              <span>{latest.latency_ms}ms</span>
              {latest.used_minimap && (
                <span className="inline-flex items-center gap-1 rounded bg-cyan-400/15 px-1.5 py-0.5 text-cyan-300">
                  <Eye size={12} /> Vision
                </span>
              )}
              <button
                type="button"
                onClick={() => onReplay(latest)}
                title="Replay audio callout"
                className="ml-1 rounded border border-zinc-700 bg-zinc-900 p-1 text-zinc-300 hover:border-cyan-400/50 hover:text-cyan-200"
              >
                <SpeakerHigh size={13} />
              </button>
            </div>
          )}
        </div>

        {latest ? (
          <div>
            <p className="text-xl leading-snug font-semibold tracking-tight text-zinc-50 sm:text-2xl">
              {latest.text}
            </p>
            {latest.reason && (
              <p className="mt-2 rounded-md border border-zinc-800/80 bg-[#090b0f]/70 px-3 py-2 text-xs leading-relaxed text-zinc-300">
                <span className="mr-1.5 font-mono-tabular text-[10px] font-semibold tracking-wider text-cyan-400 uppercase">
                  WHY
                </span>
                {latest.reason}
              </p>
            )}
          </div>
        ) : (
          <div className="flex flex-col items-start gap-2 py-3">
            <p className="text-lg font-medium text-zinc-300">
              Comms standing by for high-value macro windows.
            </p>
            <p className="max-w-xl text-xs leading-relaxed text-zinc-500">
              Switch to <strong className="text-zinc-300">Simulator</strong> in the top bar to test live
              objective timers and shotcalling immediately, or launch a League match / replay to connect to
              Riot&apos;s local Live Client API.
            </p>
          </div>
        )}
      </div>

      {/* Scrollable Comms Timeline */}
      <div className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
        <div className="mb-3 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Waveform size={16} className="text-cyan-400" />
            <h2 className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
              Comms Log
            </h2>
          </div>
          <span className="font-mono-tabular text-[11px] text-zinc-500">
            {callouts.length} CALLS
          </span>
        </div>

        {history.length === 0 ? (
          <div className="rounded-lg border border-dashed border-zinc-800/80 px-4 py-6 text-center text-xs text-zinc-500">
            Previous callouts will appear here as the match progresses.
          </div>
        ) : (
          <div className="max-h-[320px] space-y-2 overflow-y-auto pr-1">
            {history.map((item) => (
              <div
                key={item.id}
                className="group flex items-start justify-between gap-3 rounded-lg border border-zinc-800/80 bg-[#0c1017] px-3.5 py-2.5 transition hover:border-zinc-700"
              >
                <div className="min-w-0 flex-1">
                  <div className="mb-1 flex flex-wrap items-center gap-2">
                    <span className="font-mono-tabular text-[11px] font-medium text-zinc-400">
                      {formatClock(item.game_time)}
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 font-mono-tabular text-[10px] font-semibold uppercase ${PRIORITY_STYLES[item.priority].badge}`}
                    >
                      {item.category_label}
                    </span>
                    {item.used_minimap && (
                      <span className="inline-flex items-center gap-1 text-[10px] text-cyan-400">
                        <Lightning size={11} /> Minimap
                      </span>
                    )}
                  </div>
                  <p className="text-sm font-medium text-zinc-100">{item.text}</p>
                  {item.reason && (
                    <p className="mt-0.5 text-[11px] leading-relaxed text-zinc-400">
                      {item.reason}
                    </p>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => onReplay(item)}
                  title="Replay"
                  className="mt-1 shrink-0 rounded border border-zinc-800 bg-zinc-900 p-1.5 text-zinc-400 opacity-70 transition hover:border-cyan-400/50 hover:text-cyan-200 group-hover:opacity-100"
                >
                  <SpeakerHigh size={13} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
