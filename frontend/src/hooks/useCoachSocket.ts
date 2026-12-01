import { useCallback, useEffect, useRef, useState } from "react";
import type {
  CalloutMessage,
  GameStateSnapshot,
  PublicConfig,
  RuntimeConfigPatch,
} from "../types";

const DEFAULT_STATE: GameStateSnapshot = {
  connected: false,
  source: "live",
  game_mode: "CLASSIC",
  game_time: 0,
  active_player_name: "",
  active_champion: "",
  active_team: "ORDER",
  active_position: "",
  active_archetype: "",
  active_level: 1,
  active_is_dead: false,
  active_respawn_timer: 0,
  active_has_tp: false,
  current_gold: 0,
  current_hp_pct: 100,
  current_resource_pct: 100,
  ally_kills: 0,
  enemy_kills: 0,
  ally_team_item_gold: 0,
  enemy_team_item_gold: 0,
  ally_towers_taken: 0,
  enemy_towers_taken: 0,
  ally_dragons: 0,
  enemy_dragons: 0,
  ally_grubs: 0,
  enemy_grubs: 0,
  strong_side: "EVEN",
  weak_side: "EVEN",
  lanes: {},
  matchups: [],
  wave_clock: {
    next_wave_in_sec: 0,
    is_next_wave_cannon: false,
    wave_number: 0,
    phase: "early_laning",
  },
  recent_events: [],
  players: [],
  objectives: [],
  minimap_preview_b64: null,
  minimap_status: "",
  ai_status: "offline_no_key",
  last_ai_error: null,
  coach: {
    enabled: true,
    ranked_safe: false,
    my_lane: "",
    danger_level: "low",
    danger_score: 0,
    danger_reasons: [],
    wave: { action: "NONE", headline: "", reasons: [], lane: "" },
    jungler: {
      champion: "",
      status: "unknown",
      last_seen_region: "",
      last_seen_label: "",
      last_seen_time: null,
      last_seen_source: "",
      predicted_side: "UNKNOWN",
      seconds_since_farm: null,
      respawn_in: 0,
      level: 1,
      lane_threat: {},
      notes: [],
    },
    danger_windows: [],
    minimap_markers: [],
    minimap_tracking: false,
    recall: {
      verdict: "STAY",
      headline: "",
      reasons: [],
      gold: 0,
      target_item: "",
      remaining_cost: 0,
      best_buy: "",
      best_buy_cost: 0,
      value: 0,
      has_control_ward: false,
    },
    vision: [],
    jungle: null,
    spells: [],
  },
  prep: {
    phase: "none",
    my_champion: "",
    my_role: "",
    allies: [],
    enemies: [],
    lane_opponent: "",
    enemy_jungler: "",
    headline: "",
    lane_plan: [],
    power_spikes: [],
    jungle_threat: [],
    win_condition: "",
    source: "offline",
  },
  game_plan: null,
};

function playCommsChime(urgent: boolean) {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;

    const freqs = urgent ? [880, 1175] : [660];
    freqs.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, now + idx * 0.08);
      gain.gain.setValueAtTime(0.0001, now + idx * 0.08);
      gain.gain.exponentialRampToValueAtTime(0.06, now + idx * 0.08 + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + idx * 0.08 + 0.12);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.08);
      osc.stop(now + idx * 0.08 + 0.13);
    });

    setTimeout(() => {
      void ctx.close();
    }, 350);
  } catch {
    // Ignore autoplay restriction before user interaction
  }
}

export function useCoachSocket() {
  const [wsConnected, setWsConnected] = useState(false);
  const [state, setState] = useState<GameStateSnapshot>(DEFAULT_STATE);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [callouts, setCallouts] = useState<CalloutMessage[]>([]);
  const [muted, setMuted] = useState(false);
  const [asking, setAsking] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const mutedRef = useRef(muted);
  const voiceEnabledRef = useRef(true);
  const audioQueueRef = useRef<CalloutMessage[]>([]);
  const playingRef = useRef(false);

  useEffect(() => {
    mutedRef.current = muted;
  }, [muted]);

  useEffect(() => {
    if (config) {
      voiceEnabledRef.current = config.voice_enabled;
    }
  }, [config]);

  const drainAudioQueue = useCallback(() => {
    if (playingRef.current) return;
    const next = audioQueueRef.current.shift();
    if (!next) return;
    if (mutedRef.current || !voiceEnabledRef.current) {
      audioQueueRef.current = [];
      return;
    }

    playingRef.current = true;
    playCommsChime(next.priority === "urgent");

    const finish = () => {
      playingRef.current = false;
      drainAudioQueue();
    };

    if (next.audio_b64 && next.audio_mime) {
      const audio = new Audio(`data:${next.audio_mime};base64,${next.audio_b64}`);
      audio.onended = finish;
      audio.onerror = () => {
        speakFallback(next.text, finish);
      };
      audio.play().catch(() => {
        speakFallback(next.text, finish);
      });
    } else {
      speakFallback(next.text, finish);
    }
  }, []);

  const speakCallout = useCallback(
    (callout: CalloutMessage) => {
      audioQueueRef.current.push(callout);
      drainAudioQueue();
    },
    [drainAudioQueue]
  );

  useEffect(() => {
    let closed = false;
    let reconnectTimer: number | undefined;

    const connect = () => {
      if (closed) return;
      const proto = window.location.protocol === "https:" ? "wss" : "ws";
      const url = `${proto}://${window.location.host}/ws`;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        setWsConnected(true);
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          if (msg.type === "init") {
            setConfig(msg.payload.config);
            setState(msg.payload.state);
            setCallouts(msg.payload.callouts ?? []);
          } else if (msg.type === "state") {
            setState(msg.payload);
          } else if (msg.type === "config") {
            setConfig(msg.payload);
          } else if (msg.type === "callouts_cleared") {
            setCallouts([]);
          } else if (msg.type === "callout") {
            const incoming: CalloutMessage = msg.payload;
            setCallouts((prev) => [incoming, ...prev].slice(0, 50));
            speakCallout(incoming);
          }
        } catch {
          // Ignore malformed frame
        }
      };

      ws.onclose = () => {
        setWsConnected(false);
        if (!closed) {
          reconnectTimer = window.setTimeout(connect, 1800);
        }
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();
    return () => {
      closed = true;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      wsRef.current?.close();
    };
  }, [speakCallout]);

  const updateConfig = useCallback(async (patch: RuntimeConfigPatch) => {
    const res = await fetch("/api/config", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (res.ok) {
      const updated: PublicConfig = await res.json();
      setConfig(updated);
      return updated;
    }
    return null;
  }, []);

  const askCoach = useCallback(async (question: string) => {
    const trimmed = question.trim();
    if (trimmed.length < 2) return;
    setAsking(true);
    try {
      await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: trimmed }),
      });
    } finally {
      setAsking(false);
    }
  }, []);

  const triggerMacroCheck = useCallback(async () => {
    setAsking(true);
    try {
      await fetch("/api/macro-check", { method: "POST" });
    } finally {
      setAsking(false);
    }
  }, []);

  const resetSimulator = useCallback(async (startTime = 245) => {
    await fetch(`/api/simulator/reset?start_time=${startTime}`, { method: "POST" });
  }, []);

  const jumpSimulator = useCallback(async (gameTime: number) => {
    await fetch(`/api/simulator/jump?game_time=${gameTime}`, { method: "POST" });
  }, []);

  const markSpell = useCallback(async (champion: string, spell: string) => {
    await fetch("/api/spells/mark", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ champion, spell }),
    });
  }, []);

  const replayCallout = useCallback((callout: CalloutMessage) => {
    const prevMuted = mutedRef.current;
    mutedRef.current = false;
    audioQueueRef.current = [callout];
    playingRef.current = false;
    drainAudioQueue();
    setTimeout(() => {
      mutedRef.current = prevMuted;
    }, 100);
  }, [drainAudioQueue]);

  return {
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
  };
}

function speakFallback(text: string, onDone: () => void) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    onDone();
    return;
  }
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 1.12;
    utter.pitch = 1.0;
    utter.onend = onDone;
    utter.onerror = onDone;
    window.speechSynthesis.speak(utter);
  } catch {
    onDone();
  }
}
