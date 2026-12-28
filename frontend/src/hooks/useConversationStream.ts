import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, subscribeConversationSSE } from "../api/client";
import type { ConversationOut, RunEventOut, RunSummaryOut } from "../types/api";

export interface StreamingDraft {
  messageId: string;
  runId: string;
  actor: string;
  displayName: string;
  roundIndex?: number;
  text: string;
  timestamp: string;
}

export interface AgentRuntimeState {
  status: "idle" | "running" | "completed" | "not_involved" | "error";
  lastUpdated?: string;
}

export interface SessionDerivedMetrics {
  difficulty: string | null;
  difficultyReason: string | null;
  strategy: string | null;
  routeReason: string | null;
  tokens: number | null;
  tokensSource: string;
  latencyMs: number | null;
  patchStatus: string | null;
  patchFilesCount: number;
  patchArtifactId: string | null;
  latestRunId: string | null;
  activeRunId: string | null;
  activeActor: string | null;
  isRunning: boolean;
  provider: string;
  isDemo: boolean;
  agentStates: Record<string, AgentRuntimeState>;
}

const TERMINAL_RUN_STATUSES = new Set(["completed", "failed", "cancelled"]);

export function useConversationStream(conversationId: string | null) {
  const [conversation, setConversation] = useState<ConversationOut | null>(null);
  const [events, setEvents] = useState<RunEventOut[]>([]);
  const [streamingDrafts, setStreamingDrafts] = useState<Record<string, StreamingDraft>>({});
  const [runs, setRuns] = useState<RunSummaryOut[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [connectionState, setConnectionState] = useState<"connected" | "reconnecting" | "idle">(
    "idle"
  );
  const [liveElapsedMs, setLiveElapsedMs] = useState<number | null>(null);

  const lastSeqRef = useRef<number>(0);
  const seenIdsRef = useRef<Set<string>>(new Set());
  const activeConvIdRef = useRef<string | null>(conversationId);
  const refreshSeqRef = useRef<number>(0);

  useEffect(() => {
    activeConvIdRef.current = conversationId;
  }, [conversationId]);

  const appendEventDedup = useCallback((evt: RunEventOut) => {
    // Isolamento rigoroso per ID conversazione: ignora eventi estranei o privi di conversation_id
    if (!evt.conversation_id || evt.conversation_id !== activeConvIdRef.current) return;
    if (seenIdsRef.current.has(evt.id)) return;
    seenIdsRef.current.add(evt.id);

    // I delta SSE vivono solo in memoria (seq == 0): aggiorna i draft live senza inquinare `events`
    if (evt.type === "agent_message_delta") {
      const msgId = evt.message_id || String(evt.payload.message_id || "");
      if (!msgId) return;
      const delta = String(evt.payload.delta || "");
      setStreamingDrafts((prev) => {
        const existing = prev[msgId];
        if (!existing) {
          return {
            ...prev,
            [msgId]: {
              messageId: msgId,
              runId: evt.run_id,
              actor: evt.actor,
              displayName: String(evt.payload.display_name || evt.actor),
              roundIndex:
                typeof evt.payload.round_index === "number" ? evt.payload.round_index : undefined,
              text: delta,
              timestamp: evt.timestamp,
            },
          };
        }
        return {
          ...prev,
          [msgId]: { ...existing, text: existing.text + delta },
        };
      });
      return;
    }

    // Rimuove eventuali draft completati o chiusi
    if ((evt.type === "agent_message_completed" || evt.type === "final_response") && evt.message_id) {
      const completedId = evt.message_id;
      setStreamingDrafts((prev) => {
        if (!(completedId in prev)) return prev;
        const next = { ...prev };
        delete next[completedId];
        return next;
      });
    } else if (evt.type === "run_failed" || evt.type === "run_cancelled" || evt.type === "run_finished") {
      setStreamingDrafts((prev) => {
        let changed = false;
        const next: Record<string, StreamingDraft> = {};
        for (const [k, v] of Object.entries(prev)) {
          if (v.runId === evt.run_id) {
            changed = true;
          } else {
            next[k] = v;
          }
        }
        return changed ? next : prev;
      });
    }

    if (evt.seq > lastSeqRef.current) {
      lastSeqRef.current = evt.seq;
    }
    setEvents((prev) => {
      if (prev.some((e) => e.id === evt.id || (evt.seq > 0 && e.seq === evt.seq))) {
        return prev;
      }
      const next = [...prev, evt];
      next.sort((a, b) => a.seq - b.seq);
      return next;
    });
  }, []);

  const refreshTimeline = useCallback(async (convId: string) => {
    const reqToken = ++refreshSeqRef.current;
    setLoading(true);
    setError(null);
    try {
      const snap = await api.getTimeline(convId, 0);
      // Previene overwrite da risposte tardive dopo cambio conversazione/pagina
      if (activeConvIdRef.current !== convId || refreshSeqRef.current !== reqToken) {
        return 0;
      }
      setConversation(snap.conversation);
      setRuns(snap.runs);
      const sorted = [...snap.events]
        .filter((e) => e.type !== "agent_message_delta" && e.conversation_id === convId)
        .sort((a, b) => a.seq - b.seq);
      seenIdsRef.current = new Set(sorted.map((e) => e.id));
      lastSeqRef.current = snap.last_seq;
      setEvents(sorted);
      setStreamingDrafts({});
      return snap.last_seq;
    } catch (err) {
      if (activeConvIdRef.current === convId && refreshSeqRef.current === reqToken) {
        setError(err instanceof Error ? err.message : "Errore nel caricamento della conversazione.");
      }
      return 0;
    } finally {
      if (activeConvIdRef.current === convId && refreshSeqRef.current === reqToken) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (!conversationId) {
      setConversation(null);
      setEvents([]);
      setStreamingDrafts({});
      setRuns([]);
      setConnectionState("idle");
      lastSeqRef.current = 0;
      seenIdsRef.current = new Set();
      return;
    }

    let cancelled = false;
    let unsubscribe: (() => void) | null = null;

    (async () => {
      const afterSeq = await refreshTimeline(conversationId);
      if (cancelled) return;

      unsubscribe = subscribeConversationSSE(conversationId, afterSeq, {
        onOpen: () => setConnectionState("connected"),
        onError: () => setConnectionState("reconnecting"),
        onEvent: (evt) => {
          appendEventDedup(evt);
          if (
            evt.type === "run_finished" ||
            evt.type === "run_failed" ||
            evt.type === "run_cancelled" ||
            evt.type === "route_selected"
          ) {
            api
              .getTimeline(conversationId, lastSeqRef.current)
              .then((snap) => {
                if (!cancelled) {
                  setConversation(snap.conversation);
                  setRuns(snap.runs);
                }
              })
              .catch(() => {});
          }
        },
      });
    })();

    return () => {
      cancelled = true;
      unsubscribe?.();
    };
  }, [conversationId, refreshTimeline, appendEventDedup]);

  // Deriva lo stato sessione e agenti esclusivamente dagli eventi reali dell'ultima run
  const session = useMemo<SessionDerivedMetrics>(() => {
    const latestRunFromEvents = events.length > 0 ? events[events.length - 1].run_id : null;
    const latestRun =
      runs.find((r) => r.id === latestRunFromEvents) || runs[runs.length - 1] || null;
    const targetRunId = latestRunFromEvents || latestRun?.id || null;

    const runEvents = targetRunId ? events.filter((e) => e.run_id === targetRunId) : [];

    let difficulty: string | null = null;
    let difficultyReason: string | null = null;
    let strategy: string | null = latestRun?.selected_strategy || null;
    let routeReason: string | null = null;
    let tokens: number | null = latestRun?.total_tokens ?? null;
    let tokensSource = latestRun?.measurement_source || "mock";
    let latencyMs: number | null = latestRun?.latency_ms ?? null;
    let patchStatus: string | null = null;
    let patchFilesCount = 0;
    let patchArtifactId: string | null = null;
    let activeActor: string | null = null;
    let terminalSeen = false;
    let isDemo = latestRun?.provider === "mock";
    let provider = latestRun?.provider || "mock";

    const agentStates: Record<string, AgentRuntimeState> = {
      coding_agent: { status: "idle" },
      reviewer_a: { status: "idle" },
      reviewer_b: { status: "idle" },
      judge: { status: "idle" },
    };

    for (const evt of runEvents) {
      if (evt.is_demo) isDemo = true;
      if (evt.type === "run_started") {
        provider = String(evt.payload.provider || provider);
      } else if (evt.type === "difficulty_estimated") {
        difficulty = String(evt.payload.difficulty || "");
        difficultyReason = String(evt.payload.reason || "");
      } else if (evt.type === "patch_proposed") {
        patchArtifactId = String(evt.payload.artifact_id || "");
        patchFilesCount = Number(evt.payload.files_changed || 0);
        patchStatus = "proposed";
      } else if (evt.type === "patch_analyzed") {
        patchStatus = String(evt.payload.status || "");
        if (typeof evt.payload.files_changed === "number") {
          patchFilesCount = evt.payload.files_changed;
        }
      } else if (evt.type === "route_selected") {
        strategy = String(evt.payload.strategy || "");
        routeReason = String(evt.payload.reason || "");
        if (strategy === "direct") {
          agentStates.reviewer_a = { status: "not_involved" };
          agentStates.reviewer_b = { status: "not_involved" };
          agentStates.judge = { status: "not_involved" };
        }
      } else if (evt.type === "agent_started") {
        activeActor = evt.actor;
        if (evt.actor in agentStates) {
          agentStates[evt.actor] = { status: "running", lastUpdated: evt.timestamp };
        }
      } else if (evt.type === "agent_message_completed" || evt.type === "reviewer_message") {
        if (evt.actor in agentStates) {
          agentStates[evt.actor] = { status: "completed", lastUpdated: evt.timestamp };
        }
        if (activeActor === evt.actor) {
          activeActor = null;
        }
      } else if (evt.type === "judge_decision") {
        agentStates.judge = { status: "completed", lastUpdated: evt.timestamp };
      } else if (evt.type === "run_finished") {
        terminalSeen = true;
        activeActor = null;
        if (typeof evt.payload.latency_ms === "number") latencyMs = evt.payload.latency_ms;
        const inp = Number(evt.payload.input_tokens || 0);
        const out = Number(evt.payload.output_tokens || 0);
        if (inp + out > 0) tokens = inp + out;
        if (evt.payload.measurement_source) {
          tokensSource = String(evt.payload.measurement_source);
        }
      } else if (evt.type === "run_failed") {
        terminalSeen = true;
        activeActor = null;
        for (const k of Object.keys(agentStates)) {
          if (agentStates[k].status === "running") {
            agentStates[k] = { status: "error", lastUpdated: evt.timestamp };
          }
        }
      } else if (evt.type === "run_cancelled") {
        terminalSeen = true;
        activeActor = null;
      }
    }

    const isRunning =
      Boolean(targetRunId) &&
      !terminalSeen &&
      (!latestRun || !TERMINAL_RUN_STATUSES.has(latestRun.status)) &&
      runEvents.length > 0;

    return {
      difficulty,
      difficultyReason,
      strategy,
      routeReason,
      tokens,
      tokensSource,
      latencyMs: isRunning && liveElapsedMs !== null ? liveElapsedMs : latencyMs,
      patchStatus,
      patchFilesCount,
      patchArtifactId,
      latestRunId: targetRunId,
      activeRunId: isRunning ? targetRunId : null,
      activeActor,
      isRunning,
      provider,
      isDemo,
      agentStates,
    };
  }, [events, runs, liveElapsedMs]);

  // Cronometro reale mentre una run è attiva
  useEffect(() => {
    if (!session.isRunning || !session.activeRunId) {
      setLiveElapsedMs(null);
      return;
    }
    const startEvt = events.find(
      (e) => e.run_id === session.activeRunId && (e.type === "run_started" || e.type === "user_message")
    );
    const startMs = startEvt ? new Date(startEvt.timestamp).getTime() : Date.now();
    const tick = () => setLiveElapsedMs(Math.max(0, Date.now() - startMs));
    tick();
    const id = window.setInterval(tick, 250);
    return () => window.clearInterval(id);
  }, [session.isRunning, session.activeRunId, events]);

  return {
    conversation,
    setConversation,
    events,
    runs,
    streamingDrafts,
    session,
    loading,
    error,
    connectionState,
    refreshTimeline,
    appendEventDedup,
  };
}
