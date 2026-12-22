import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ExternalLink,
  FlaskConical,
  Play,
  PlayCircle,
  RefreshCw,
  Square,
} from "lucide-react";
import { api } from "../api/client";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import type {
  DatasetOut,
  ExperimentDetailOut,
  ExperimentOut,
  ExperimentStrategy,
  HealthResponse,
} from "../types/api";
import {
  formatCost,
  formatDateTime,
  formatLatency,
  formatRunStatus,
  formatStrategyLabel,
} from "../utils/format";

interface ExperimentsPageProps {
  health: HealthResponse | null;
}

export const ExperimentsPage: React.FC<ExperimentsPageProps> = ({ health }) => {
  const [datasets, setDatasets] = useState<DatasetOut[]>([]);
  const [experiments, setExperiments] = useState<ExperimentOut[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<ExperimentDetailOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Form creazione batch
  const [name, setName] = useState("Confronto strategie");
  const [datasetId, setDatasetId] = useState("");
  const [strategy, setStrategy] = useState<ExperimentStrategy>("adaptive");
  const [maxItems, setMaxItems] = useState(5);
  const [launching, setLaunching] = useState(false);

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [ds, exps] = await Promise.all([api.listDatasets(), api.listExperiments()]);
      setDatasets(ds);
      setExperiments(exps);
      if (!datasetId && ds.length > 0) {
        setDatasetId(ds[0].id);
      }
      if (selectedDetail) {
        const fresh = await api.getExperiment(selectedDetail.experiment.id);
        setSelectedDetail(fresh);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore caricamento esperimenti.");
    } finally {
      setLoading(false);
    }
  }, [datasetId, selectedDetail?.experiment.id]);

  useEffect(() => {
    void loadData();
  }, []);

  // Poll leggero finché ci sono esperimenti in esecuzione
  useEffect(() => {
    const anyActive = experiments.some((e) => e.status === "queued" || e.status === "running");
    if (!anyActive) return;
    const id = window.setInterval(() => void loadData(), 1500);
    return () => window.clearInterval(id);
  }, [experiments, loadData]);

  const handleLaunch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!datasetId || !name.trim()) return;
    setLaunching(true);
    setError(null);
    try {
      const created = await api.createExperiment({
        name: name.trim(),
        dataset_id: datasetId,
        strategy,
        max_items: maxItems,
      });
      await loadData();
      const det = await api.getExperiment(created.id);
      setSelectedDetail(det);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossibile avviare l'esperimento.");
    } finally {
      setLaunching(false);
    }
  };

  const handleStop = async (expId: string) => {
    try {
      await api.cancelExperiment(expId);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossibile fermare l'esperimento.");
    }
  };

  const handleSelectExperiment = async (expId: string) => {
    try {
      const det = await api.getExperiment(expId);
      setSelectedDetail(det);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossibile caricare il dettaglio.");
    }
  };

  return (
    <AppShell
      health={health}
      title="Esperimenti"
      subtitle="Esegui batch controllati su dataset importati e confronta le strategie del router."
      titleIcon={<FlaskConical className="h-6 w-6" />}
      headerActions={
        <button
          type="button"
          onClick={() => void loadData()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-[#E5E0F8] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#5535CC] hover:bg-[#F5F1FF]"
        >
          <RefreshCw className="h-4 w-4" />
          Aggiorna
        </button>
      }
    >
      <div className="mx-auto max-w-[1400px] space-y-6 p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} onRetry={() => void loadData()} />}

        {/* Form lancio batch controllato */}
        <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
          <h2 className="text-[16px] font-bold text-[#171630]">Nuovo batch di esperimento</h2>
          <p className="mt-0.5 text-[13px] text-[#6E698F]">
            Ogni task viene eseguito con budget limitato e persistito come run consultabile in
            Dibattito, Replay e Dashboard Metriche.
          </p>

          {datasets.length === 0 ? (
            <div className="mt-4 rounded-2xl border border-dashed border-[#DFD8FA] bg-[#FAF9FF] p-5 flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-[14px] font-semibold text-[#232042]">
                  Nessun dataset disponibile
                </p>
                <p className="text-[12.5px] text-[#6E698F]">
                  Importa prima un dataset JSON/JSONL oppure carica il Dataset Demo nella sezione
                  Dataset.
                </p>
              </div>
              <Link
                to="/datasets"
                className="rounded-xl bg-[#6D4BE8] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#5938D4] transition"
              >
                Vai a Dataset →
              </Link>
            </div>
          ) : (
            <form
              onSubmit={(e) => void handleLaunch(e)}
              className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5 items-end"
            >
              <label className="block">
                <span className="text-[12px] font-semibold text-[#565178]">Nome esperimento</span>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                />
              </label>

              <label className="block">
                <span className="text-[12px] font-semibold text-[#565178]">Dataset</span>
                <select
                  value={datasetId}
                  onChange={(e) => setDatasetId(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                >
                  {datasets.map((ds) => (
                    <option key={ds.id} value={ds.id}>
                      {ds.name} ({ds.item_count} task)
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="text-[12px] font-semibold text-[#565178]">Strategia</span>
                <select
                  value={strategy}
                  onChange={(e) => setStrategy(e.target.value as ExperimentStrategy)}
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                >
                  <option value="adaptive">Adaptiva (Auto)</option>
                  <option value="direct">Singolo (Mai dibattito)</option>
                  <option value="always">Always (Dibattito + Judge)</option>
                  <option value="verify">Verifica (Dibattito + Test)</option>
                </select>
              </label>

              <label className="block">
                <span className="text-[12px] font-semibold text-[#565178]">Max task (budget)</span>
                <input
                  type="number"
                  min={1}
                  max={25}
                  value={maxItems}
                  onChange={(e) => setMaxItems(Math.max(1, Math.min(25, Number(e.target.value))))}
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                />
              </label>

              <button
                type="submit"
                disabled={launching}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2.5 text-[13.5px] font-semibold text-white shadow-[0_4px_12px_rgba(109,75,232,0.28)] hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50 transition"
              >
                <Play className="h-4 w-4" />
                {launching ? "Avvio..." : "Avvia batch"}
              </button>
            </form>
          )}
        </section>

        {/* Lista esperimenti */}
        <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
          <h2 className="text-[16px] font-bold text-[#171630]">
            Esperimenti salvati ({experiments.length})
          </h2>

          {loading ? (
            <div className="mt-4 h-24 animate-pulse rounded-xl bg-[#F6F4FF]" />
          ) : experiments.length === 0 ? (
            <p className="mt-3 text-[13.5px] text-[#78739A]">
              Nessun esperimento registrato finora.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-[13.5px]">
                <thead>
                  <tr className="border-b border-[#EFEBFB] text-[12px] font-semibold text-[#7A759C]">
                    <th className="py-2.5 pr-3">Nome</th>
                    <th className="py-2.5 pr-3">Dataset</th>
                    <th className="py-2.5 pr-3">Strategia</th>
                    <th className="py-2.5 pr-3">Avanzamento</th>
                    <th className="py-2.5 pr-3">Accuratezza</th>
                    <th className="py-2.5 pr-3">Latenza media</th>
                    <th className="py-2.5 pr-3">Costo</th>
                    <th className="py-2.5 pr-3">Stato</th>
                    <th className="py-2.5">Azioni</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F4F1FC]">
                  {experiments.map((exp) => {
                    const st = formatRunStatus(exp.status);
                    const strat = formatStrategyLabel(exp.strategy);
                    const active = exp.status === "queued" || exp.status === "running";
                    return (
                      <tr
                        key={exp.id}
                        className={`hover:bg-[#FAF9FF] ${
                          selectedDetail?.experiment.id === exp.id ? "bg-[#F5F1FF]/60" : ""
                        }`}
                      >
                        <td className="py-3 pr-3 font-semibold text-[#1A1835]">{exp.name}</td>
                        <td className="py-3 pr-3 text-[#4C476D]">{exp.dataset_name || "—"}</td>
                        <td className="py-3 pr-3">
                          <StatusBadge tone={strat.tone}>{strat.shortLabel}</StatusBadge>
                        </td>
                        <td className="py-3 pr-3 tabular-nums text-[#3E3A60]">
                          {exp.completed_items} / {exp.total_items}
                        </td>
                        <td className="py-3 pr-3 font-semibold tabular-nums">
                          {exp.accuracy !== null
                            ? `${exp.accuracy.toFixed(1).replace(".", ",")}%`
                            : "N/D"}
                        </td>
                        <td className="py-3 pr-3 tabular-nums text-[#555078]">
                          {formatLatency(exp.avg_latency_ms)}
                        </td>
                        <td className="py-3 pr-3 tabular-nums text-[#555078]">
                          {formatCost(exp.total_cost_usd, exp.cost_source)}
                        </td>
                        <td className="py-3 pr-3">
                          <StatusBadge tone={st.tone} dot pulse={active}>
                            {st.label}
                          </StatusBadge>
                        </td>
                        <td className="py-3">
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => void handleSelectExperiment(exp.id)}
                              className="rounded-lg border border-[#E2DCFA] bg-white px-2.5 py-1 text-[12px] font-semibold text-[#5837D4] hover:bg-[#F3EEFF]"
                            >
                              Dettaglio
                            </button>
                            {active && (
                              <button
                                type="button"
                                onClick={() => void handleStop(exp.id)}
                                className="inline-flex items-center gap-1 rounded-lg bg-[#FEECEC] px-2.5 py-1 text-[12px] font-semibold text-[#C62828] hover:bg-[#FADADA]"
                              >
                                <Square className="h-3 w-3 fill-current" />
                                Ferma
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Dettaglio run dell'esperimento selezionato */}
        {selectedDetail && (
          <section className="rounded-2xl border border-[#DFD8FA] bg-white p-5 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[#F2EFFB]">
              <div>
                <h3 className="text-[16px] font-bold text-[#171630]">
                  Run dell&apos;esperimento: {selectedDetail.experiment.name}
                </h3>
                <p className="text-[12.5px] text-[#6E698F]">
                  Creato il {formatDateTime(selectedDetail.experiment.created_at)} · Provider:{" "}
                  {selectedDetail.experiment.provider}
                </p>
              </div>
              <StatusBadge tone={formatRunStatus(selectedDetail.experiment.status).tone}>
                {formatRunStatus(selectedDetail.experiment.status).label}
              </StatusBadge>
            </div>

            <div className="mt-4 space-y-2.5">
              {selectedDetail.runs.map((run) => {
                const st = formatRunStatus(run.status);
                const strat = formatStrategyLabel(run.selected_strategy);
                return (
                  <div
                    key={run.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] px-4 py-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13.5px] font-semibold text-[#1B1836]">
                        {run.task_prompt}
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-[#6D688F]">
                        <StatusBadge tone={strat.tone}>{strat.shortLabel}</StatusBadge>
                        <StatusBadge tone={st.tone}>{st.label}</StatusBadge>
                        {run.predicted_correctness !== null && (
                          <StatusBadge tone={run.predicted_correctness ? "green" : "amber"}>
                            {run.predicted_correctness ? "Conforme a GT" : "Non conforme a GT"}
                          </StatusBadge>
                        )}
                        <span>{formatLatency(run.latency_ms)}</span>
                      </div>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <Link
                        to={`/debates/${run.id}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#DCD2FD] bg-white px-2.5 py-1.5 text-[12px] font-semibold text-[#5837D4] hover:bg-[#F3EEFF]"
                      >
                        Dibattito
                        <ExternalLink className="h-3.5 w-3.5" />
                      </Link>
                      <Link
                        to={`/replay/${run.id}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#E4DFF8] bg-white px-2.5 py-1.5 text-[12px] font-semibold text-[#4B466E] hover:bg-[#F5F2FF]"
                      >
                        <PlayCircle className="h-3.5 w-3.5" />
                        Replay
                      </Link>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
};
