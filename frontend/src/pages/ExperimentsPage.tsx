import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ExternalLink,
  FlaskConical,
  GitCompare,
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
  ExperimentComparisonOut,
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

const ALL_STRATEGIES: Array<{ id: ExperimentStrategy; label: string; hint: string }> = [
  { id: "direct", label: "Singolo", hint: "Solo Agente Code (nessun dibattito)" },
  { id: "always", label: "Always", hint: "Dibattito Research↔Critic + Judge su tutti i task" },
  { id: "adaptive", label: "Adaptiva", hint: "Router deterministico automatico per difficoltà" },
  { id: "verify", label: "Verifica", hint: "Dibattito + verifica sandbox (o fallback trasparente)" },
];

function evalLabel(method: string): { label: string; tone: "green" | "amber" | "purple" | "neutral" } {
  if (method === "unit_tests") return { label: "Pass@1 (Test)", tone: "green" };
  if (method === "keyword_heuristic") return { label: "Euristico", tone: "amber" };
  if (method === "mixed") return { label: "Misto", tone: "purple" };
  return { label: "N/D", tone: "neutral" };
}

export const ExperimentsPage: React.FC<ExperimentsPageProps> = ({ health }) => {
  const [datasets, setDatasets] = useState<DatasetOut[]>([]);
  const [experiments, setExperiments] = useState<ExperimentOut[]>([]);
  const [comparisons, setComparisons] = useState<ExperimentComparisonOut[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<ExperimentDetailOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Modalità creazione: confronto multi-strategia vs singolo batch
  const [launchMode, setLaunchMode] = useState<"compare" | "single">("compare");
  const [name, setName] = useState("Benchmark strategie");
  const [datasetId, setDatasetId] = useState("");
  const [strategy, setStrategy] = useState<ExperimentStrategy>("adaptive");
  const [selectedStrategies, setSelectedStrategies] = useState<ExperimentStrategy[]>([
    "direct",
    "always",
    "adaptive",
  ]);
  const [maxItems, setMaxItems] = useState(5);
  const [maxRefinementCycles, setMaxRefinementCycles] = useState<0 | 1>(0);
  const [launching, setLaunching] = useState(false);

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [ds, exps, cmps] = await Promise.all([
        api.listDatasets(),
        api.listExperiments(),
        api.listComparisons(),
      ]);
      setDatasets(ds);
      setExperiments(exps);
      setComparisons(cmps);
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

  useEffect(() => {
    const anyActive = experiments.some((e) => e.status === "queued" || e.status === "running");
    if (!anyActive) return;
    const id = window.setInterval(() => void loadData(), 1200);
    return () => window.clearInterval(id);
  }, [experiments, loadData]);

  const toggleStrategy = (id: ExperimentStrategy) => {
    setSelectedStrategies((prev) =>
      prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id]
    );
  };

  const handleLaunch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!datasetId || !name.trim()) return;
    setLaunching(true);
    setError(null);
    try {
      if (launchMode === "compare") {
        if (selectedStrategies.length < 2) {
          setError("Seleziona almeno due strategie da confrontare.");
          setLaunching(false);
          return;
        }
        await api.compareExperiments({
          name: name.trim(),
          dataset_id: datasetId,
          strategies: selectedStrategies,
          max_items: maxItems,
          max_refinement_cycles: maxRefinementCycles,
        });
        await loadData();
      } else {
        const created = await api.createExperiment({
          name: name.trim(),
          dataset_id: datasetId,
          strategy,
          max_items: maxItems,
          max_refinement_cycles: maxRefinementCycles,
        });
        await loadData();
        const det = await api.getExperiment(created.id);
        setSelectedDetail(det);
      }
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
      title="Laboratorio Esperimenti"
      subtitle="Esegui esperimenti e confronti multi-strategia su dataset pronti (completamente separati dalla Chat)."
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

        {/* Pannello lancio: Confronto Multi-Strategia oppure Singolo Batch */}
        <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-[16px] font-bold text-[#171630]">Avvia esperimento su dataset</h2>
              <p className="mt-0.5 text-[13px] text-[#6E698F]">
                Le run degli esperimenti sono standalone (non creano chat fittizie) e mantengono la
                strategia configurata intatta nella Dashboard Metriche.
              </p>
            </div>

            <div className="inline-flex rounded-xl border border-[#E5E0F8] bg-[#FAF9FF] p-0.5 text-[12.5px]">
              <button
                type="button"
                onClick={() => setLaunchMode("compare")}
                className={`inline-flex items-center gap-1.5 rounded-[9px] px-3 py-1.5 font-semibold transition ${
                  launchMode === "compare"
                    ? "bg-[#6D4BE8] text-white shadow-sm"
                    : "text-[#58537A] hover:text-[#1D1A38]"
                }`}
              >
                <GitCompare className="h-3.5 w-3.5" />
                Confronto multi-strategia
              </button>
              <button
                type="button"
                onClick={() => setLaunchMode("single")}
                className={`inline-flex items-center gap-1.5 rounded-[9px] px-3 py-1.5 font-semibold transition ${
                  launchMode === "single"
                    ? "bg-[#6D4BE8] text-white shadow-sm"
                    : "text-[#58537A] hover:text-[#1D1A38]"
                }`}
              >
                <FlaskConical className="h-3.5 w-3.5" />
                Singola strategia
              </button>
            </div>
          </div>

          {datasets.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-[#DFD8FA] bg-[#FAF9FF] p-5 flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-[14px] font-semibold text-[#232042]">
                  Nessun dataset disponibile
                </p>
                <p className="text-[12.5px] text-[#6E698F]">
                  Carica il Dataset Demo (con 5 task e test unitari Python Pass@1) oppure importa un
                  tuo file JSON/JSONL dalla sezione Dataset.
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
            <form onSubmit={(e) => void handleLaunch(e)} className="space-y-4">
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4 items-end">
                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Nome</span>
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
                        {ds.name} ({ds.item_count} task{ds.has_executable_tests ? " · Pass@1" : ""})
                      </option>
                    ))}
                  </select>
                </label>

                {launchMode === "single" ? (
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
                ) : (
                  <label className="block">
                    <span className="text-[12px] font-semibold text-[#565178]">Max task / strategia</span>
                    <input
                      type="number"
                      min={1}
                      max={25}
                      value={maxItems}
                      onChange={(e) => setMaxItems(Math.max(1, Math.min(25, Number(e.target.value))))}
                      className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                    />
                  </label>
                )}

                {launchMode === "single" && (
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
                )}

                {launchMode === "compare" && (
                  <button
                    type="submit"
                    disabled={launching || selectedStrategies.length < 2}
                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2.5 text-[13.5px] font-semibold text-white shadow-[0_4px_12px_rgba(109,75,232,0.28)] hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50 transition"
                  >
                    <GitCompare className="h-4 w-4" />
                    {launching ? "Avvio..." : `Confronta ${selectedStrategies.length} strategie`}
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#ECE8F8] bg-[#FAF9FF] px-3.5 py-2.5 text-[12.5px]">
                <div>
                  <span className="font-semibold text-[#1A1835]">
                    Ciclo di raffinamento post-Judge (Patch v2)
                  </span>
                  <p className="text-[11.5px] text-[#6B668E]">
                    Se abilitato (1 ciclo), quando il Judge segnala modifiche necessarie, Agente Code
                    genera una revisione v2 prima della valutazione Pass@1.
                  </p>
                </div>
                <select
                  aria-label="Cicli di raffinamento post-Judge"
                  value={maxRefinementCycles}
                  onChange={(e) => setMaxRefinementCycles(Number(e.target.value) === 1 ? 1 : 0)}
                  className="rounded-lg border border-[#DCD4FA] bg-white px-2.5 py-1.5 text-[12.5px] font-semibold text-[#171630] focus:border-[#6D4BE8] focus:outline-none"
                >
                  <option value={0}>0 · Disattivato (solo v1)</option>
                  <option value={1}>1 · Raffinamento automatico v2</option>
                </select>
              </div>

              {launchMode === "compare" ? (
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                  {ALL_STRATEGIES.map((s) => {
                    const checked = selectedStrategies.includes(s.id);
                    return (
                      <label
                        key={s.id}
                        className={`flex items-start gap-2.5 rounded-xl border p-3 cursor-pointer transition ${
                          checked
                            ? "border-[#BFB0FA] bg-[#F5F1FF]"
                            : "border-[#ECE8F8] bg-[#FAF9FF] hover:bg-white"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleStrategy(s.id)}
                          className="mt-0.5 h-4 w-4 accent-[#6D4BE8]"
                        />
                        <div>
                          <div className="text-[13px] font-bold text-[#1A1835]">{s.label}</div>
                          <div className="text-[11.5px] text-[#6B668E] leading-snug">{s.hint}</div>
                        </div>
                      </label>
                    );
                  })}
                </div>
              ) : (
                <button
                  type="submit"
                  disabled={launching}
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2.5 text-[13.5px] font-semibold text-white shadow-[0_4px_12px_rgba(109,75,232,0.28)] hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50 transition"
                >
                  <Play className="h-4 w-4" />
                  {launching ? "Avvio..." : "Avvia batch"}
                </button>
              )}
            </form>
          )}
        </section>

        {/* Confronti multi-strategia side-by-side */}
        {comparisons.length > 0 && (
          <section className="space-y-4">
            <div className="flex items-center gap-2">
              <GitCompare className="h-5 w-5 text-[#6D4BE8]" />
              <h2 className="text-[16px] font-bold text-[#171630]">
                Confronti multi-strategia ({comparisons.length})
              </h2>
            </div>

            {comparisons.map((cmp) => (
              <div
                key={cmp.comparison_group_id}
                className="rounded-2xl border border-[#DFD8FA] bg-white p-5 shadow-card"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#F2EFFB]">
                  <div>
                    <h3 className="text-[15.5px] font-bold text-[#171630]">{cmp.name}</h3>
                    <p className="text-[12.5px] text-[#6E698F]">
                      Dataset: <strong>{cmp.dataset_name || cmp.dataset_id}</strong> · Avviato il{" "}
                      {formatDateTime(cmp.created_at)}
                    </p>
                  </div>
                  <StatusBadge tone="purple">{cmp.experiments.length} strategie confrontate</StatusBadge>
                </div>

                <div className="mt-3 overflow-x-auto">
                  <table className="w-full text-left text-[13px]">
                    <thead>
                      <tr className="border-b border-[#EFEBFB] text-[12px] font-semibold text-[#7A759C]">
                        <th className="py-2 pr-3">Strategia</th>
                        <th className="py-2 pr-3">Avanzamento</th>
                        <th className="py-2 pr-3">Accuratezza</th>
                        <th className="py-2 pr-3">Metodo</th>
                        <th className="py-2 pr-3">Token medi</th>
                        <th className="py-2 pr-3">Latenza media</th>
                        <th className="py-2 pr-3">Scelte effettive Router</th>
                        <th className="py-2">Stato</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#F4F1FC]">
                      {cmp.experiments.map((exp) => {
                        const strat = formatStrategyLabel(exp.strategy);
                        const st = formatRunStatus(exp.status);
                        const em = evalLabel(exp.evaluation_method);
                        const rd = exp.router_distribution;
                        return (
                          <tr
                            key={exp.id}
                            className="hover:bg-[#FAF9FF] cursor-pointer"
                            onClick={() => void handleSelectExperiment(exp.id)}
                          >
                            <td className="py-2.5 pr-3">
                              <StatusBadge tone={strat.tone}>{strat.shortLabel}</StatusBadge>
                            </td>
                            <td className="py-2.5 pr-3 tabular-nums">
                              {exp.completed_items} / {exp.total_items}
                            </td>
                            <td className="py-2.5 pr-3 font-bold tabular-nums text-[#171630]">
                              {exp.accuracy !== null
                                ? `${exp.accuracy.toFixed(1).replace(".", ",")}%`
                                : "N/D"}
                            </td>
                            <td className="py-2.5 pr-3">
                              <StatusBadge tone={em.tone}>{em.label}</StatusBadge>
                            </td>
                            <td className="py-2.5 pr-3 tabular-nums text-[#4E4970]">
                              {exp.avg_tokens !== null
                                ? Math.round(exp.avg_tokens).toLocaleString("it-IT")
                                : "—"}
                            </td>
                            <td className="py-2.5 pr-3 tabular-nums text-[#4E4970]">
                              {formatLatency(exp.avg_latency_ms)}
                            </td>
                            <td className="py-2.5 pr-3 text-[12px] text-[#5B567E]">
                              {rd.direct} dir · {rd.debate_judge} dib · {rd.debate_judge_verify} ver
                              {rd.verification_fallbacks > 0 && (
                                <span className="ml-1 text-[#B5650B]">
                                  ({rd.verification_fallbacks} fallback)
                                </span>
                              )}
                            </td>
                            <td className="py-2.5">
                              <StatusBadge tone={st.tone} dot>
                                {st.label}
                              </StatusBadge>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            ))}
          </section>
        )}

        {/* Lista completa esperimenti */}
        <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
          <h2 className="text-[16px] font-bold text-[#171630]">
            Tutti gli esperimenti ({experiments.length})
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
                    <th className="py-2.5 pr-3">Valutazione</th>
                    <th className="py-2.5 pr-3">Latenza</th>
                    <th className="py-2.5 pr-3">Costo</th>
                    <th className="py-2.5 pr-3">Stato</th>
                    <th className="py-2.5">Azioni</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F4F1FC]">
                  {experiments.map((exp) => {
                    const st = formatRunStatus(exp.status);
                    const strat = formatStrategyLabel(exp.strategy);
                    const em = evalLabel(exp.evaluation_method);
                    const active = exp.status === "queued" || exp.status === "running";
                    return (
                      <tr
                        key={exp.id}
                        className={`hover:bg-[#FAF9FF] ${
                          selectedDetail?.experiment.id === exp.id ? "bg-[#F5F1FF]/60" : ""
                        }`}
                      >
                        <td className="py-3 pr-3 font-semibold text-[#1A1835]">
                          <div>{exp.name}</div>
                          {exp.max_refinement_cycles > 0 && (
                            <span className="mt-0.5 inline-block rounded-full bg-[#EFEAFF] px-2 py-0.5 text-[10.5px] font-semibold text-[#5B3CE0]">
                              Raffinamento v2
                            </span>
                          )}
                        </td>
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
                        <td className="py-3 pr-3">
                          <StatusBadge tone={em.tone}>{em.label}</StatusBadge>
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
                  Creato il {formatDateTime(selectedDetail.experiment.created_at)} · Politica:{" "}
                  <strong>{formatStrategyLabel(selectedDetail.experiment.strategy).shortLabel}</strong>{" "}
                  · Provider: {selectedDetail.experiment.provider}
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
                const em = evalLabel(run.evaluation_method);
                return (
                  <div
                    key={run.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] px-4 py-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-[13.5px] font-semibold text-[#1B1836]">
                        {run.task_prompt}
                      </p>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[12px] text-[#6D688F]">
                        <StatusBadge tone={strat.tone}>
                          Eseguito: {strat.shortLabel}
                        </StatusBadge>
                        {run.fallback_reason && (
                          <StatusBadge tone="amber">Fallback: verifica non disp.</StatusBadge>
                        )}
                        <StatusBadge tone={st.tone}>{st.label}</StatusBadge>
                        {run.predicted_correctness !== null && (
                          <StatusBadge tone={run.predicted_correctness ? "green" : "red"}>
                            {run.predicted_correctness ? "PASS" : "FAIL"} · {em.label}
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
