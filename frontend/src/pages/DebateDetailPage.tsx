import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  BarChart2,
  Check,
  Clock,
  Code2,
  Coins,
  FileDiff,
  Layers,
  MessageCircle,
  PlayCircle,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { api, subscribeConversationSSE } from "../api/client";
import { AgentParticipantsCard } from "../components/chat/AgentParticipantsCard";
import { FinalAnswerCard } from "../components/chat/FinalAnswerCard";
import { JudgeVerdictCard } from "../components/chat/JudgeVerdictCard";
import { PatchDiffPanel } from "../components/chat/PatchDiffPanel";
import { RoleAvatar } from "../components/chat/RoleAvatar";
import { VerificationResultCard } from "../components/chat/VerificationResultCard";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { SafeMarkdown } from "../components/common/SafeMarkdown";
import { StatusBadge } from "../components/common/StatusBadge";
import { DebateRoundAccordion } from "../components/debate/DebateRoundAccordion";
import { AppShell } from "../components/layout/AppShell";
import type { AgentRuntimeState } from "../hooks/useConversationStream";
import type { DebateDetailResponse, HealthResponse } from "../types/api";
import {
  formatDifficultyLabel,
  formatLatency,
  formatOriginBadge,
  formatRunStatus,
  formatStrategyLabel,
  formatTime,
  formatTokens,
} from "../utils/format";

interface DebateDetailPageProps {
  health: HealthResponse | null;
}

export const DebateDetailPage: React.FC<DebateDetailPageProps> = ({ health }) => {
  const { runId } = useParams<{ runId: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const fromExpId = searchParams.get("experimentId");

  const [detail, setDetail] = useState<DebateDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [patchOpen, setPatchOpen] = useState(false);
  const [refining, setRefining] = useState(false);
  const lastSeqRef = useRef<number>(0);

  const loadDebate = useCallback(async () => {
    if (!runId) return;
    setError(null);
    try {
      const data = await api.getRunDebate(runId);
      if (typeof data.last_event_seq === "number" && data.last_event_seq > lastSeqRef.current) {
        lastSeqRef.current = data.last_event_seq;
      }
      setDetail(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossibile caricare il dibattito.");
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    lastSeqRef.current = 0;
    setLoading(true);
    void loadDebate();
  }, [loadDebate]);

  const activeRunId = detail?.run.id ?? null;
  const activeConversationId = detail?.run.conversation_id ?? null;
  const isRunTerminal = Boolean(
    detail && ["completed", "failed", "cancelled"].includes(detail.run.status)
  );

  // Aggiornamenti live via SSE solo per run di chat ancora attive, partendo dall'ultimo seq già caricato
  useEffect(() => {
    if (!activeRunId || !activeConversationId || isRunTerminal) return;

    const unsub = subscribeConversationSSE(activeConversationId, lastSeqRef.current, {
      onEvent: (evt) => {
        if (evt.seq > lastSeqRef.current) {
          lastSeqRef.current = evt.seq;
        }
        if (evt.run_id !== activeRunId) return;
        if (
          [
            "debate_round_started",
            "debate_round_completed",
            "agent_message_completed",
            "verification_result",
            "judge_decision",
            "final_response",
            "run_finished",
            "run_failed",
            "run_cancelled",
          ].includes(evt.type)
        ) {
          void loadDebate();
        }
      },
    });
    return () => unsub();
  }, [activeRunId, activeConversationId, isRunTerminal, loadDebate]);

  // Polling isolato per run di esperimento attive (senza conversation_id)
  useEffect(() => {
    if (!activeRunId || activeConversationId || isRunTerminal) return;
    const id = window.setInterval(() => {
      void loadDebate();
    }, 1000);
    return () => window.clearInterval(id);
  }, [activeRunId, activeConversationId, isRunTerminal, loadDebate]);

  const handleRequestRefinement = async () => {
    if (!detail) return;
    setError(null);
    setRefining(true);
    try {
      await api.refineRun(detail.run.id);
      // Poll leggero fino al completamento della revisione v2 (funziona sia per Chat sia per Esperimenti)
      for (let i = 0; i < 60; i++) {
        await new Promise((r) => setTimeout(r, 300));
        const fresh = await api.getRunDebate(detail.run.id);
        setDetail(fresh);
        if (["completed", "failed", "cancelled"].includes(fresh.run.status)) {
          break;
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossibile avviare la revisione v2.");
    } finally {
      setRefining(false);
    }
  };

  const runStatus = formatRunStatus(detail?.run.status);
  const stratMeta = formatStrategyLabel(detail?.route_strategy);
  const diffMeta = formatDifficultyLabel(detail?.issue_difficulty);

  const participantStates: Record<string, AgentRuntimeState> = {};
  const participantIds: string[] = [];
  if (detail) {
    for (const p of detail.participants) {
      participantIds.push(p.id);
      participantStates[p.id] = {
        status: p.status === "running" ? "running" : "completed",
      };
    }
  }

  const totalRounds = Math.max(detail?.run.total_rounds || 0, detail?.rounds.length || 0);
  const isDirect = detail?.route_strategy === "direct";
  const isSimulated = detail?.route_strategy === "simulate_judge";
  const effectiveOrigin =
    detail?.origin ||
    detail?.run.origin ||
    (detail?.run.experiment_id || !detail?.run.conversation_id ? "experiment" : "chat");
  const isFromExperiment = effectiveOrigin === "experiment";
  const originBadge = formatOriginBadge(effectiveOrigin);

  return (
    <AppShell
      health={health}
      title="Dibattito tra agenti"
      subtitle={detail?.context_label}
      titleIcon={<MessageCircle className="h-6 w-6" />}
      headerBadges={
        detail && (
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={originBadge.tone}>{originBadge.label}</StatusBadge>
            <StatusBadge
              tone={isDirect ? "neutral" : runStatus.tone}
              icon={<Zap className="h-3.5 w-3.5" />}
            >
              {isDirect
                ? "Nessun dibattito"
                : isSimulated
                ? "Simulazione conseguenze (E)"
                : detail.run.status === "completed"
                ? "Dibattito completato"
                : detail.run.status === "cancelled"
                ? "Interrotto"
                : detail.run.status === "failed"
                ? "Errore"
                : "Dibattito attivo"}
            </StatusBadge>
          </div>
        )
      }
      headerActions={
        detail && (
          <div className="flex items-center gap-2">
            <Link
              to={`/replay/${detail.run.id}${
                isFromExperiment && (fromExpId || detail.run.experiment_id)
                  ? `?from=experiments&experimentId=${fromExpId || detail.run.experiment_id}`
                  : ""
              }`}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4DFF8] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#5535CC] hover:bg-[#F5F1FF] transition"
            >
              <PlayCircle className="h-4 w-4" />
              Replay
            </Link>
            <button
              type="button"
              onClick={() => {
                if (isFromExperiment) {
                  const targetExp = fromExpId || detail.run.experiment_id;
                  navigate(targetExp ? `/experiments/${targetExp}` : "/experiments");
                } else {
                  navigate(detail.run.conversation_id ? `/chat/${detail.run.conversation_id}` : "/chat");
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#EFEAFF] px-3 py-1.5 text-[12.5px] font-semibold text-[#5837D4] hover:bg-[#E4DCFF] transition"
            >
              <ArrowLeft className="h-4 w-4" />
              {isFromExperiment ? "Torna a Esperimenti" : "Torna alla chat"}
            </button>
          </div>
        )
      }
    >
      <div className="mx-auto max-w-[1440px] p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} onRetry={() => void loadDebate()} className="mb-5" />}

        {loading && !detail && (
          <div className="grid gap-6 xl:grid-cols-[1fr_308px]">
            <div className="space-y-4">
              <div className="h-20 animate-pulse rounded-2xl bg-white border border-[#ECE8F8]" />
              <div className="h-56 animate-pulse rounded-2xl bg-white border border-[#ECE8F8]" />
            </div>
            <div className="h-64 animate-pulse rounded-2xl bg-white border border-[#ECE8F8]" />
          </div>
        )}

        {detail && (
          <div className="grid gap-6 xl:grid-cols-[1fr_308px] items-start">
            <div className="min-w-0 space-y-5">
              {/* Card Task */}
              <section className="flex flex-wrap items-start justify-between gap-3 rounded-2xl border border-[#E7E2FA] bg-white p-4 sm:p-5 shadow-card">
                <div className="flex items-start gap-3.5 min-w-0 flex-1">
                  <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-[#F0ECFF] text-[#6D4BE8]">
                    <Code2 className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-[16px] font-bold text-[#171630]">Task</h2>
                      {detail.project_name && (
                        <StatusBadge tone="purple">{detail.project_name}</StatusBadge>
                      )}
                      {detail.issue_difficulty && (
                        <StatusBadge tone={diffMeta.tone}>
                          Difficoltà: {diffMeta.label}
                        </StatusBadge>
                      )}
                      {detail.run.predicted_correctness !== null && (
                        <StatusBadge tone={detail.run.predicted_correctness ? "green" : "red"}>
                          {detail.run.predicted_correctness ? "PASS" : "FAIL"} ·{" "}
                          {detail.run.evaluation_method === "unit_tests"
                            ? "Test unitari (Pass@1)"
                            : "Corrispondenza lessicale"}
                        </StatusBadge>
                      )}
                    </div>
                    <p className="mt-1 text-[14.5px] leading-relaxed text-[#2F2B4F]">
                      {detail.run.task_prompt}
                    </p>
                    {detail.route_reason && (
                      <p className="mt-2 text-[12.5px] text-[#6F6A91]">
                        <strong>Router:</strong> {detail.route_reason}
                      </p>
                    )}
                  </div>
                </div>

                {detail.patch && detail.patch.diff && (
                  <button
                    type="button"
                    onClick={() => setPatchOpen(true)}
                    className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-[#DCD2FD] bg-[#F5F1FF] px-3 py-1.5 text-[12.5px] font-semibold text-[#5837D4] hover:bg-[#EAE3FF] transition"
                  >
                    <FileDiff className="h-4 w-4" />
                    Apri diff ({detail.patch.files.length} file)
                  </button>
                )}
              </section>

              {isDirect && (
                <div className="rounded-2xl border border-[#E6E1F8] bg-[#FAF9FF] p-4 text-[13.5px] text-[#4C476D]">
                  <strong>Modalità diretta:</strong> questa run è stata gestita direttamente da{" "}
                  <strong>Agente Code</strong> senza coinvolgere revisori né Agente Judge.
                </div>
              )}

              {/* BLOCCO 1 — Proposta iniziale (Agente Code) */}
              {detail.initial_proposal && (
                <section
                  data-testid="initial-proposal-block"
                  aria-label="Proposta iniziale di Agente Code"
                  className="overflow-hidden rounded-2xl border border-[#E2DCFB] bg-white shadow-card"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EFEBFB] bg-[#F7F4FF] px-4 py-2.5">
                    <div className="flex items-center gap-2">
                      <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[#6D4BE8] text-[11px] font-bold text-white">
                        1
                      </span>
                      <h3 className="text-[14px] font-bold text-[#1A1836]">
                        Proposta iniziale · {detail.initial_proposal.display_name}
                      </h3>
                    </div>
                    <span className="text-[12px] text-[#7D789F]">
                      {formatTime(detail.initial_proposal.timestamp)}
                    </span>
                  </div>
                  <div className="flex items-start gap-3.5 p-4">
                    <RoleAvatar actor="coding_agent" size="md" />
                    <div className="min-w-0 flex-1">
                      <SafeMarkdown content={detail.initial_proposal.text} />
                    </div>
                  </div>
                </section>
              )}

              {/* BLOCCO 2E — Simulazione conseguenze senza dibattito (Condizione E) */}
              {detail.simulation && (
                <section
                  data-testid="simulation-block"
                  className="rounded-2xl border border-[#D4D8FE] bg-[#F6F7FF] p-4 shadow-card space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="text-[14px] font-bold text-[#272262]">
                      Simulazione delle conseguenze (Condizione E — senza dibattito né esecuzione)
                    </h3>
                    <StatusBadge tone="purple">Rischio: {detail.simulation.risk_assessment}</StatusBadge>
                  </div>
                  <p className="text-[13.5px] text-[#2F2B4F]">{detail.simulation.public_message}</p>
                  {detail.simulation.potential_failures.length > 0 && (
                    <ul className="list-disc pl-5 text-[12.5px] text-[#4C476D] space-y-1">
                      {detail.simulation.potential_failures.map((f, idx) => (
                        <li key={idx}>{f}</li>
                      ))}
                    </ul>
                  )}
                </section>
              )}

              {/* BLOCCO 2 — Round 1..N (solo Agente Research ↔ Agente Critic) */}
              {detail.rounds.length > 0 && (
                <div data-testid="reviewer-rounds-block" className="space-y-4">
                  <div className="flex items-center gap-2 px-1">
                    <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[#6D4BE8] text-[11px] font-bold text-white">
                      2
                    </span>
                    <h3 className="text-[13.5px] font-bold uppercase tracking-wider text-[#5B5580]">
                      Dibattito tra revisori (Agente Research ↔ Agente Critic)
                    </h3>
                  </div>
                  {detail.rounds.map((round) => (
                    <DebateRoundAccordion
                      key={round.round_index}
                      round={round}
                      totalRounds={totalRounds}
                      defaultOpen
                    />
                  ))}
                </div>
              )}

              {/* BLOCCO 3 — Verifica tecnica */}
              {detail.verification && (
                <div data-testid="verification-block" className="space-y-2">
                  <div className="flex items-center gap-2 px-1">
                    <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[#6D4BE8] text-[11px] font-bold text-white">
                      3
                    </span>
                    <h3 className="text-[13.5px] font-bold uppercase tracking-wider text-[#5B5580]">
                      Verifica tecnica isolata
                    </h3>
                  </div>
                  <VerificationResultCard
                    status={detail.verification.status}
                    command={detail.verification.command}
                    reason={detail.verification.reason}
                    output={detail.verification.output}
                  />
                </div>
              )}

              {/* BLOCCO 4 — Verdetto (Agente Judge) + Risposta finale */}
              {(detail.judge_decision || detail.final_response) && (
                <div data-testid="verdict-final-block" className="space-y-4">
                  <div className="flex items-center gap-2 px-1">
                    <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-[#6D4BE8] text-[11px] font-bold text-white">
                      {detail.verification ? "4" : isDirect ? "2" : "3"}
                    </span>
                    <h3 className="text-[13.5px] font-bold uppercase tracking-wider text-[#5B5580]">
                      {detail.judge_decision
                        ? "Verdetto Agente Judge & Risposta finale"
                        : "Risposta finale"}
                    </h3>
                  </div>
                  {detail.judge_decision && (
                    <JudgeVerdictCard
                      verdict={detail.judge_decision.verdict}
                      summary={detail.judge_decision.summary}
                      issues={detail.judge_decision.issues}
                      suggestedAction={detail.judge_decision.suggested_action}
                      onRequestRefinement={
                        detail.run.status === "completed"
                          ? () => void handleRequestRefinement()
                          : undefined
                      }
                      refining={refining}
                      hasRefinement={Boolean(detail.refinement_proposal || (detail.patches && detail.patches.length > 1))}
                    />
                  )}
                  {detail.refinement_proposal && (
                    <section
                      data-testid="refinement-proposal-block"
                      aria-label="Revisione v2 di Agente Code"
                      className="overflow-hidden rounded-2xl border border-[#C9E7D5] bg-white shadow-card"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6F5EC] bg-[#F2FBF6] px-4 py-2.5">
                        <div className="flex items-center gap-2">
                          <StatusBadge tone="green">Revisione v2</StatusBadge>
                          <h4 className="text-[14px] font-bold text-[#1A1836]">
                            Correzione post-Judge · {detail.refinement_proposal.display_name}
                          </h4>
                        </div>
                        <span className="text-[12px] text-[#7D789F]">
                          {formatTime(detail.refinement_proposal.timestamp)}
                        </span>
                      </div>
                      <div className="flex items-start gap-3.5 p-4">
                        <RoleAvatar actor="coding_agent" size="md" />
                        <div className="min-w-0 flex-1">
                          <SafeMarkdown content={detail.refinement_proposal.text} />
                        </div>
                      </div>
                    </section>
                  )}
                  {detail.final_response && (
                    <FinalAnswerCard
                      text={detail.final_response}
                      strategy={detail.route_strategy}
                      debateExecuted={!isDirect}
                      hasPatch={Boolean(detail.patch?.diff)}
                      onOpenPatch={() => setPatchOpen(true)}
                    />
                  )}
                </div>
              )}

              {detail.run.status === "failed" && detail.run.error && (
                <ErrorNotice title="Run terminata con errore" message={detail.run.error} />
              )}
            </div>

            <aside className="space-y-4">
              <section
                aria-label="Stato del dibattito"
                className="rounded-2xl border border-[#E9E4FA] bg-white p-4 shadow-card"
              >
                <div className="flex items-center gap-2.5 border-b border-[#F2EFFB] pb-3">
                  <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#F2EEFF] text-[#6D4BE8]">
                    <BarChart2 className="h-4 w-4" />
                  </div>
                  <h2 className="text-[15.5px] font-bold text-[#171630]">Stato del dibattito</h2>
                </div>

                <dl className="mt-3.5 space-y-3 text-[13.5px]">
                  <div className="flex items-center justify-between gap-2">
                    <dt className="flex items-center gap-2 text-[#5B577B]">
                      <Layers className="h-4 w-4 text-[#7D77A3]" />
                      <span>Round</span>
                    </dt>
                    <dd>
                      <StatusBadge tone="purple">
                        {detail.rounds.length} / {totalRounds}
                      </StatusBadge>
                    </dd>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <dt className="flex items-center gap-2 text-[#5B577B]">
                      <Coins className="h-4 w-4 text-[#7D77A3]" />
                      <span>Token</span>
                    </dt>
                    <dd className="font-semibold text-[#171630] tabular-nums text-[13px]">
                      {formatTokens(detail.run.total_tokens, detail.run.measurement_source)}
                    </dd>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <dt className="flex items-center gap-2 text-[#5B577B]">
                      <Clock className="h-4 w-4 text-[#7D77A3]" />
                      <span>Durata</span>
                    </dt>
                    <dd className="font-semibold text-[#171630] tabular-nums text-[13px]">
                      {formatLatency(detail.run.latency_ms)}
                    </dd>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <dt className="flex items-center gap-2 text-[#5B577B]">
                      <ShieldCheck className="h-4 w-4 text-[#7D77A3]" />
                      <span>Eseguito</span>
                    </dt>
                    <dd>
                      <StatusBadge tone={stratMeta.tone}>{stratMeta.shortLabel}</StatusBadge>
                    </dd>
                  </div>

                  {detail.fallback_reason && (
                    <div className="flex items-center justify-between gap-2">
                      <dt className="text-[#9A5B13] text-[12.5px]">Fallback</dt>
                      <dd>
                        <StatusBadge tone="amber">Verifica non disp.</StatusBadge>
                      </dd>
                    </div>
                  )}

                  <div className="flex items-center justify-between gap-2 pt-2 border-t border-[#F3F0FC]">
                    <dt className="text-[#5B577B]">Stato</dt>
                    <dd>
                      <StatusBadge
                        tone={runStatus.tone}
                        icon={
                          detail.run.status === "completed" ? (
                            <Check className="h-3.5 w-3.5" />
                          ) : undefined
                        }
                      >
                        {runStatus.label}
                      </StatusBadge>
                    </dd>
                  </div>
                </dl>
              </section>

              <AgentParticipantsCard
                agentStates={participantStates}
                title="Agenti partecipanti"
                onlyIds={participantIds.length > 0 ? participantIds : ["coding_agent"]}
              />
            </aside>
          </div>
        )}
      </div>

      <PatchDiffPanel
        patch={detail?.patch || null}
        patches={detail?.patches || []}
        loading={false}
        open={patchOpen}
        onClose={() => setPatchOpen(false)}
      />
    </AppShell>
  );
};
