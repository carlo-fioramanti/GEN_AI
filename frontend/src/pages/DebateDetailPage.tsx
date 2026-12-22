import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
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
import { VerificationResultCard } from "../components/chat/VerificationResultCard";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { DebateRoundAccordion } from "../components/debate/DebateRoundAccordion";
import { AppShell } from "../components/layout/AppShell";
import type { AgentRuntimeState } from "../hooks/useConversationStream";
import type { DebateDetailResponse, HealthResponse } from "../types/api";
import {
  formatDifficultyLabel,
  formatLatency,
  formatRunStatus,
  formatStrategyLabel,
  formatTokens,
} from "../utils/format";

interface DebateDetailPageProps {
  health: HealthResponse | null;
}

export const DebateDetailPage: React.FC<DebateDetailPageProps> = ({ health }) => {
  const { runId } = useParams<{ runId: string }>();
  const navigate = useNavigate();

  const [detail, setDetail] = useState<DebateDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [patchOpen, setPatchOpen] = useState(false);

  const loadDebate = useCallback(async () => {
    if (!runId) return;
    setError(null);
    try {
      const data = await api.getRunDebate(runId);
      setDetail(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossibile caricare il dibattito.");
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    setLoading(true);
    void loadDebate();
  }, [loadDebate]);

  // Aggiornamenti live via SSE finché la run è attiva
  useEffect(() => {
    if (!detail) return;
    if (["completed", "failed", "cancelled"].includes(detail.run.status)) return;

    const unsub = subscribeConversationSSE(detail.run.conversation_id, 0, {
      onEvent: (evt) => {
        if (evt.run_id !== detail.run.id) return;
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
  }, [detail?.run.id, detail?.run.conversation_id, detail?.run.status, loadDebate]);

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

  return (
    <AppShell
      health={health}
      title="Dibattito tra agenti"
      titleIcon={<MessageCircle className="h-6 w-6" />}
      headerBadges={
        detail && (
          <StatusBadge
            tone={isDirect ? "neutral" : runStatus.tone}
            icon={<Zap className="h-3.5 w-3.5" />}
          >
            {isDirect
              ? "Nessun dibattito"
              : detail.run.status === "completed"
              ? "Dibattito completato"
              : detail.run.status === "cancelled"
              ? "Interrotto"
              : detail.run.status === "failed"
              ? "Errore"
              : "Dibattito attivo"}
          </StatusBadge>
        )
      }
      headerActions={
        detail && (
          <div className="flex items-center gap-2">
            <Link
              to={`/replay/${detail.run.id}`}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#E4DFF8] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#5535CC] hover:bg-[#F5F1FF] transition"
            >
              <PlayCircle className="h-4 w-4" />
              Replay
            </Link>
            <button
              type="button"
              onClick={() => navigate(`/chat/${detail.run.conversation_id}`)}
              className="inline-flex items-center gap-1.5 rounded-xl bg-[#EFEAFF] px-3 py-1.5 text-[12.5px] font-semibold text-[#5837D4] hover:bg-[#E4DCFF] transition"
            >
              <ArrowLeft className="h-4 w-4" />
              Torna alla chat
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
            {/* Colonna centrale — fedele a mockup 02_dibattito_agenti.webp */}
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

              {/* Se la run è stata diretta (nessun dibattito), dichiaralo onestamente */}
              {isDirect && (
                <div className="rounded-2xl border border-[#E6E1F8] bg-[#FAF9FF] p-4 text-[13.5px] text-[#4C476D]">
                  <strong>Modalità diretta:</strong> questa run è stata gestita direttamente da{" "}
                  <strong>Agente Code</strong> senza coinvolgere revisori né Agente Judge.
                </div>
              )}

              {/* Round espandibili persistiti */}
              {detail.rounds.map((round) => (
                <DebateRoundAccordion
                  key={round.round_index}
                  round={round}
                  totalRounds={totalRounds}
                  defaultOpen
                />
              ))}

              {/* Verifica tecnica isolata (se eseguita o fallback unavailable) */}
              {detail.verification && (
                <VerificationResultCard
                  status={detail.verification.status}
                  command={detail.verification.command}
                  reason={detail.verification.reason}
                  output={detail.verification.output}
                />
              )}

              {/* Card Decisione del giudice (separata dalla risposta finale) */}
              {detail.judge_decision && (
                <JudgeVerdictCard
                  verdict={detail.judge_decision.verdict}
                  summary={detail.judge_decision.summary}
                  issues={detail.judge_decision.issues}
                  suggestedAction={detail.judge_decision.suggested_action}
                />
              )}

              {/* Card Risposta finale */}
              {detail.final_response && (
                <FinalAnswerCard
                  text={detail.final_response}
                  strategy={detail.route_strategy}
                  debateExecuted={!isDirect}
                  hasPatch={Boolean(detail.patch?.diff)}
                  onOpenPatch={() => setPatchOpen(true)}
                />
              )}

              {detail.run.status === "failed" && detail.run.error && (
                <ErrorNotice title="Run terminata con errore" message={detail.run.error} />
              )}
            </div>

            {/* Colonna destra: Stato del dibattito + Agenti partecipanti (fedele a Mockup 2, SENZA confidenza fittizia!) */}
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
                      <span>Strategia</span>
                    </dt>
                    <dd>
                      <StatusBadge tone={stratMeta.tone}>{stratMeta.shortLabel}</StatusBadge>
                    </dd>
                  </div>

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
        loading={false}
        open={patchOpen}
        onClose={() => setPatchOpen(false)}
      />
    </AppShell>
  );
};
