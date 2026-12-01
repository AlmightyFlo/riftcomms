import { useState, type FormEvent } from "react";
import {
  Lightning,
  Microphone,
  MicrophoneSlash,
  PaperPlaneRight,
} from "@phosphor-icons/react";
import { useVoiceInput } from "../hooks/useVoiceInput";

interface VoiceCommsBarProps {
  connected: boolean;
  asking: boolean;
  onAsk: (question: string) => void;
  onMacroCheck: () => void;
}

const QUICK_PROMPTS = [
  "Should I reset now?",
  "Swap mid or stay side?",
  "Force Dragon or trade cross-map?",
  "What is my next 60s rotation?",
];

export function VoiceCommsBar({
  connected,
  asking,
  onAsk,
  onMacroCheck,
}: VoiceCommsBarProps) {
  const [input, setInput] = useState("");

  const { isSupported, listening, interim, startListening, stopListening } =
    useVoiceInput((transcript) => {
      onAsk(transcript);
    });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!input.trim() || asking) return;
    onAsk(input);
    setInput("");
  };

  return (
    <section className="rounded-xl border border-zinc-800/90 bg-[#10141c] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-semibold tracking-wider text-zinc-300 uppercase">
          Ask Shotcaller (Voice / Quick Comms)
        </span>
        <button
          type="button"
          disabled={!connected || asking}
          onClick={onMacroCheck}
          className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/35 bg-cyan-400/10 px-3 py-1 text-xs font-medium text-cyan-200 transition hover:bg-cyan-400/20 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <Lightning size={14} weight="fill" />
          Read Macro Now
        </button>
      </div>

      {/* Quick Tactical Chips */}
      <div className="mb-3 flex flex-wrap gap-1.5">
        {QUICK_PROMPTS.map((q) => (
          <button
            key={q}
            type="button"
            disabled={asking}
            onClick={() => onAsk(q)}
            className="rounded-md border border-zinc-800 bg-[#0c1017] px-2.5 py-1 text-xs text-zinc-300 transition hover:border-cyan-400/40 hover:text-cyan-200 disabled:opacity-40"
          >
            {q}
          </button>
        ))}
      </div>

      {/* Input & Push-to-Talk */}
      <form onSubmit={handleSubmit} className="flex items-center gap-2">
        {isSupported && (
          <button
            type="button"
            onClick={listening ? stopListening : startListening}
            title={listening ? "Stop listening" : "Speak macro question"}
            className={`flex h-10 shrink-0 items-center gap-1.5 rounded-lg border px-3 text-xs font-medium transition ${
              listening
                ? "border-rose-500/60 bg-rose-500/20 text-rose-200"
                : "border-zinc-700 bg-zinc-900 text-zinc-200 hover:border-cyan-400/40 hover:text-cyan-200"
            }`}
          >
            {listening ? <MicrophoneSlash size={16} /> : <Microphone size={16} />}
            <span className="hidden sm:inline">{listening ? "Listening..." : "Talk"}</span>
          </button>
        )}

        <input
          type="text"
          value={listening && interim ? interim : input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask mid-game: e.g. Should I TP bot or take top tier 2?"
          className="h-10 flex-1 rounded-lg border border-zinc-800 bg-[#0a0d13] px-3 text-sm text-zinc-100 placeholder-zinc-500 outline-none transition focus:border-cyan-400/50"
        />

        <button
          type="submit"
          disabled={asking || !input.trim()}
          className="flex h-10 shrink-0 items-center gap-1.5 rounded-lg bg-cyan-400 px-4 text-xs font-semibold text-zinc-950 transition hover:bg-cyan-300 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <PaperPlaneRight size={15} weight="fill" />
          <span>{asking ? "Thinking..." : "Ask"}</span>
        </button>
      </form>
    </section>
  );
}
