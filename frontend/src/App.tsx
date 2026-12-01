import { useState } from "react";
import { CalloutFeed } from "./components/CalloutFeed";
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
  } = useCoachSocket();

  const [settingsOpen, setSettingsOpen] = useState(false);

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

      <main className="mx-auto grid max-w-[1440px] grid-cols-1 gap-5 px-4 py-5 sm:px-6 lg:grid-cols-12">
        {/* Left Column: Timers & Telemetry */}
        <div className="flex flex-col gap-5 lg:col-span-4">
          <ObjectiveTimers objectives={state.objectives} connected={state.connected} />
          <MatchTelemetry state={state} />
        </div>

        {/* Right Column: Comms Feed, Voice Q&A, Minimap Vision */}
        <div className="flex flex-col gap-5 lg:col-span-8">
          <CalloutFeed callouts={callouts} onReplay={replayCallout} />
          <VoiceCommsBar
            connected={state.connected}
            asking={asking}
            onAsk={(q) => void askCoach(q)}
            onMacroCheck={() => void triggerMacroCheck()}
          />
          <MinimapPanel
            previewB64={state.minimap_preview_b64}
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
