import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ExternalLink,
  Pause,
  Play,
  PlayCircle,
  RotateCcw,
  SkipBack,
  SkipForward,
} from "lucide-react";
import { api } from "../api/client";
import { MessageList } from "../components/chat/MessageList";
import { PatchDiffPanel } from "../components/chat/PatchDiffPanel";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import type {
  HealthResponse,
  PatchArtifactOut,
  ReplayResponse,
  RunSummaryOut,
} from "../types/api";
import { formatDateTime, formatRunStatus, formatStrategyLabel, formatTime } from "../utils/format";

interface ReplayPageProps {
  health: HealthResponse | null;
}

export const ReplayPage: React.FC<ReplayPageProps> = ({ health }) => {
  const { runId: routeRunId } = useParams<{ runId?: string }>();
  const navigate = useNavigate();

  const [runs, setRuns] = useState<RunSummaryOut[]>([]);
  const [replay, setReplay] = useState<ReplayResponse | null>(null);
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [patchOpen, setPatchOpen] = useState(false);
  const [patchData, setPatchData] = useState<PatchArtifactOut | null>(null);

  const loadRunReplay = useCallback(async (rid: string) => {
    setError(null);
    setPlaying(false);
    try {
      const data = await api.getRunReplay(rid);
      // Filtra i micro-delta nella vista step per rendere il replay scorrevole e comprensibile
      const significant = data.events.filter((e) => e.type !== "agent_message_delta");
      setReplay({ ...data, events: significant, total_events: significant.length });
      setStep(significant.length);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore caricamento replay.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const list = await api.listRuns(40);
        setRuns(list);
        const target = routeRunId || list[0]?.id;
        if (target) {
          await loadRunReplay(target);
        } else {
          setLoading(false);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Errore caricamento elenco run.");
        setLoading(false);
      }
    })();
  }, [routeRunId, loadRunReplay]);

  useEffect(() => {
    if (!playing || !replay) return;
    if (step >= replay.events.length) {
      setPlaying(false);
      return;
    }
    const delayMs = Math.max(180, Math.round(900 / speed));
    const id = window.setTimeout(() => {
      setStep((prev) => Math.min(replay.events.length, prev + 1));
    }, delayMs);
    return () => window.clearTimeout(id);
  }, [playing, step, speed, replay]);

  const visibleEvents = replay ? replay.events.slice(0, step) : [];
  const currentEvent = visibleEvents[visibleEvents.length - 1] || null;

  const handleOpenPatch = async (rid: string) => {
    setPatchOpen(true);
    try {
      const p = await api.getRunPatch(rid);
      setPatchData(p);
    } catch {
      setPatchData(null);
    }
  };

  return (
    <AppShell
      health={health}
      title="Replay storico"
      subtitle="Riproduci passo dopo passo gli eventi persistiti senza rieseguire chiamate ai modelli LLM."
      titleIcon={<PlayCircle className="h-6 w-6" />}
    >
      <div className="mx-auto max-w-[1400px] space-y-5 p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} />}

        {/* Selettore run + controlli player */}
        <section className="rounded-2xl border border-[#EAE5FA] bg-white p-4 sm:p-5 shadow-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex flex-wrap items-center gap-2 text-[13px]">
              <span className="font-semibold text-[#4A456B]">Seleziona run:</span>
              <select
                aria-label="Seleziona run per replay"
                value={replay?.run.id || ""}
                onChange={(e) => {
                  const nextId = e.target.value;
                  if (nextId) navigate(`/replay/${nextId}`);
                }}
                className="rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-1.5 font-medium text-[#171630] max-w-[380px] focus:border-[#6D4BE8] focus:outline-none"
              >
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {formatDateTime(r.started_at)} · {r.task_prompt.slice(0, 52)} (
                    {formatStrategyLabel(r.selected_strategy).shortLabel})
                  </option>
                ))}
              </select>
            </label>

            {replay && (
              <div className="flex items-center gap-2">
                <StatusBadge tone={formatRunStatus(replay.run.status).tone}>
                  {formatRunStatus(replay.run.status).label}
                </StatusBadge>
                <Link
                  to={`/debates/${replay.run.id}`}
                  className="inline-flex items-center gap-1 rounded-xl border border-[#DCD2FD] bg-[#F5F1FF] px-3 py-1.5 text-[12px] font-semibold text-[#5837D4] hover:bg-[#EAE3FF]"
                >
                  Apri dibattito
                  <ExternalLink className="h-3.5 w-3.5" />
                </Link>
              </div>
            )}
          </div>

          {replay && (
            <div className="flex flex-wrap items-center gap-3 border-t border-[#F2EFFB] pt-3.5">
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => {
                    setPlaying(false);
                    setStep(1);
                  }}
                  className="rounded-xl border border-[#E5E0F8] p-2 text-[#4D4870] hover:bg-[#F5F2FF]"
                  title="Riparti dall'inizio"
                  aria-label="Riparti dall'inizio"
                >
                  <RotateCcw className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPlaying(false);
                    setStep((s) => Math.max(0, s - 1));
                  }}
                  className="rounded-xl border border-[#E5E0F8] p-2 text-[#4D4870] hover:bg-[#F5F2FF]"
                  title="Evento precedente"
                  aria-label="Evento precedente"
                >
                  <SkipBack className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (step >= replay.events.length) setStep(0);
                    setPlaying((p) => !p);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#6D4BE8] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#5938D4] transition"
                >
                  {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                  {playing ? "Pausa" : "Play"}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setPlaying(false);
                    setStep((s) => Math.min(replay.events.length, s + 1));
                  }}
                  className="rounded-xl border border-[#E5E0F8] p-2 text-[#4D4870] hover:bg-[#F5F2FF]"
                  title="Evento successivo"
                  aria-label="Evento successivo"
                >
                  <SkipForward className="h-4 w-4" />
                </button>
              </div>

              <div className="flex flex-1 items-center gap-3 min-w-[200px]">
                <input
                  type="range"
                  min={0}
                  max={replay.events.length}
                  value={step}
                  onChange={(e) => {
                    setPlaying(false);
                    setStep(Number(e.target.value));
                  }}
                  aria-label="Posizione timeline replay"
                  className="flex-1 accent-[#6D4BE8]"
                />
                <span className="shrink-0 font-mono text-[12px] font-semibold text-[#4B466E]">
                  {step} / {replay.events.length}
                </span>
              </div>

              <div className="inline-flex rounded-xl border border-[#E5E0F8] bg-[#FAF9FF] p-0.5 text-[12px]">
                {[0.5, 1, 2, 4].map((v) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => setSpeed(v)}
                    className={`rounded-lg px-2 py-1 font-semibold ${
                      speed === v ? "bg-[#6D4BE8] text-white" : "text-[#5C577F]"
                    }`}
                  >
                    {v}x
                  </button>
                ))}
              </div>
            </div>
          )}
        </section>

        {loading ? (
          <div className="h-48 animate-pulse rounded-2xl bg-white border border-[#ECE8F8]" />
        ) : !replay ? (
          <div className="rounded-2xl border border-dashed border-[#E4DFF8] bg-white p-8 text-center">
            <p className="text-[15px] font-semibold text-[#1E1B3A]">
              Nessuna run salvata da riprodurre
            </p>
            <p className="mt-1 text-[13px] text-[#757098]">
              Invia almeno un messaggio nella Chat multi-agente o esegui un esperimento per attivare
              il Replay storico.
            </p>
            <Link
              to="/chat"
              className="mt-4 inline-flex rounded-xl bg-[#6D4BE8] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#5938D4]"
            >
              Vai alla Chat
            </Link>
          </div>
        ) : (
          <div className="grid gap-6 xl:grid-cols-[1fr_320px] items-start">
            <div className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
              <MessageList
                events={visibleEvents}
                streamingDrafts={{}}
                activeActor={null}
                isRunning={false}
                onOpenPatch={(rid) => void handleOpenPatch(rid)}
              />
            </div>

            <aside className="rounded-2xl border border-[#EAE5FA] bg-white p-4 shadow-card space-y-3">
              <h2 className="text-[15px] font-bold text-[#171630]">Evento corrente</h2>
              {currentEvent ? (
                <div className="space-y-2 text-[12.5px]">
                  <div className="flex items-center justify-between">
                    <span className="font-mono rounded bg-[#EFEAFF] px-2 py-0.5 text-[#5837D4] font-semibold">
                      {currentEvent.type}
                    </span>
                    <span className="font-mono text-[#7C779E]">
                      seq #{currentEvent.seq} · {formatTime(currentEvent.timestamp)}
                    </span>
                  </div>
                  <div className="text-[#4B466E]">
                    Attore: <strong>{currentEvent.actor}</strong>
                  </div>
                  <pre className="max-h-72 overflow-auto rounded-xl bg-[#18152C] p-3 font-mono text-[11px] text-[#DDD8F7]">
                    {JSON.stringify(currentEvent.payload, null, 2)}
                  </pre>
                </div>
              ) : (
                <p className="text-[13px] text-[#78739A]">
                  Premi Play o sposta lo slider per ispezionare gli eventi della run.
                </p>
              )}
            </aside>
          </div>
        )}
      </div>

      <PatchDiffPanel
        patch={patchData}
        loading={false}
        open={patchOpen}
        onClose={() => setPatchOpen(false)}
      />
    </AppShell>
  );
};
