import { useState } from "react";
import { WarningCircle } from "@phosphor-icons/react";
import { CalloutFeed } from "./components/CalloutFeed";
import { CoachExtras } from "./components/CoachExtras";
import { CoachPanel } from "./components/CoachPanel";
import { PrepPanel } from "./components/PrepPanel";
import { MapControlBar } from "./components/MapControlBar";
import { MatchTelemetry } from "./components/MatchTelemetry";
import { MinimapPanel } from "./components/MinimapPanel";
import { ObjectiveTimers } from "./components/ObjectiveTimers";
import { SettingsDrawer } from "./components/SettingsDrawer";
import { TopBar } from "./components/TopBar";
import { VoiceCommsBar } from "./components/VoiceCommsBar";
import { useCoachSocket } from "./hooks/useCoachSocket";

export default function App() {
  const {
    wsConnected,
    state,
    config,
    callouts,
    muted,
    setMuted,
    asking,
    updateConfig,
    askCoach,
    triggerMacroCheck,
    resetSimulator,
    jumpSimulator,
    replayCallout,
    markSpell,
  } = useCoachSocket();

  const [settingsOpen, setSettingsOpen] = useState(false);

  const showNoKeyBanner = config && !config.has_gemini_key;
  const showApiErrorBanner = state.ai_status === "api_error" && state.last_ai_error;

  return (
    <div className="min-h-[100dvh] bg-[#090b0f] text-zinc-100">
      <TopBar
        wsConnected={wsConnected}
        state={state}
        config={config}
        muted={muted}
        onToggleMute={() => setMuted((m) => !m)}
        onSwitchSource={(source) => void updateConfig({ data_source: source })}
        onOpenSettings={() => setSettingsOpen(true)}
        onJumpSim={(t) => void jumpSimulator(t)}
        onResetSim={() => void resetSimulator(245)}
      />

      {/* Explicit AI Status / Diagnostic Banner */}
      {(showNoKeyBanner || showApiErrorBanner) && (
        <div className="mx-auto max-w-[1440px] px-4 pt-4 sm:px-6">
          <div
            className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-2.5 text-xs ${
              showApiErrorBanner
                ? "border-rose-500/40 bg-rose-500/10 text-rose-200"
                : "border-amber-400/35 bg-amber-400/10 text-amber-200"
            }`}
          >
            <div className="flex items-center gap-2">
              <WarningCircle size={16} className="shrink-0" />
              <span>
                {showApiErrorBanner ? (
                  <>
                    <strong>Gemini API error (using offline fallback):</strong> {state.last_ai_error}
                  </>
                ) : (
                  <>
                    <strong>Running in Offline Fallback Mode</strong> (no Gemini API key set). Paste your
                    Google AI Studio key in Settings for real-time AI &amp; Minimap Vision coaching.
                  </>
                )}
              </span>
            </div>
            <button
              type="button"
              onClick={() => setSettingsOpen(true)}
              className="rounded-md border border-current/30 bg-black/25 px-3 py-1 font-semibold hover:bg-black/40"
            >
              Configure Gemini Key
            </button>
          </div>
        </div>
      )}

      <main className="mx-auto grid max-w-[1440px] grid-cols-1 gap-5 px-4 py-5 sm:px-6 lg:grid-cols-12">
        {/* Left Column: Timers & Telemetry */}
        <div className="flex flex-col gap-5 lg:col-span-4">
          <ObjectiveTimers objectives={state.objectives} connected={state.connected} />
          <MatchTelemetry state={state} />
        </div>

        {/* Right Column: Map Control, Comms Feed, Voice Q&A, Minimap Vision */}
        <div className="flex flex-col gap-5 lg:col-span-8">
          <PrepPanel prep={state.prep} plan={state.game_plan} />
          <CoachPanel state={state} />
          <CoachExtras state={state} onMarkSpell={(c, sp) => void markSpell(c, sp)} />
          <MapControlBar state={state} />
          <CalloutFeed callouts={callouts} onReplay={replayCallout} />
          <VoiceCommsBar
            connected={state.connected}
            asking={asking}
            onAsk={(q) => void askCoach(q)}
            onMacroCheck={() => void triggerMacroCheck()}
          />
          <MinimapPanel
            markers={state.coach.minimap_markers}
            previewB64={state.minimap_preview_b64}
            minimapStatus={state.minimap_status}
            config={config}
            onUpdateConfig={(patch) => void updateConfig(patch)}
          />
        </div>
      </main>

      <SettingsDrawer
        open={settingsOpen}
        config={config}
        onClose={() => setSettingsOpen(false)}
        onSave={updateConfig}
      />
    </div>
  );
}
