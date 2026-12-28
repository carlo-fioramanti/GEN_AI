import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  BarChart2,
  Clock,
  Coins,
  Database,
  FlaskConical,
  Share2,
  Target,
  Users,
} from "lucide-react";
import { api } from "../api/client";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import { MetricsFilters } from "../components/metrics/MetricsFilters";
import { MetricsKpiCard } from "../components/metrics/MetricsKpiCard";
import {
  MetricsStrategyChart,
  type ChartBarDatum,
} from "../components/metrics/MetricsStrategyChart";
import type {
  DatasetOut,
  ExperimentComparisonOut,
  HealthResponse,
  MetricsByStrategyResponse,
  MetricsSourceFilter,
  MetricsSummaryResponse,
  ProviderModeFilter,
} from "../types/api";
import {
  formatCost,
  formatLatency,
  formatRunStatus,
  formatStrategyLabel,
} from "../utils/format";

interface MetricsDashboardPageProps {
  health: HealthResponse | null;
}

function evalMethodBadge(method: string): { label: string; tone: "green" | "amber" | "purple" | "neutral" } {
  if (method === "unit_tests") return { label: "Pass@1 (Test unitari)", tone: "green" };
  if (method === "keyword_heuristic") return { label: "Corrispondenza lessicale (keyword)", tone: "amber" };
  if (method === "mixed") return { label: "Misto (Test + Lessicale)", tone: "purple" };
  return { label: "Nessuna valutazione", tone: "neutral" };
}

export const MetricsDashboardPage: React.FC<MetricsDashboardPageProps> = ({ health }) => {
  const [source, setSource] = useState<MetricsSourceFilter>("experiments");
  const [providerMode, setProviderMode] = useState<ProviderModeFilter>("all");
  const [datasets, setDatasets] = useState<DatasetOut[]>([]);
  const [comparisons, setComparisons] = useState<ExperimentComparisonOut[]>([]);
  const [datasetId, setDatasetId] = useState("all");
  const [comparisonGroupId, setComparisonGroupId] = useState("all");
  const [strategy, setStrategy] = useState("all");
  const [days, setDays] = useState(30);
  const [rightMetric, setRightMetric] = useState<"auto" | "cost" | "tokens" | "latency">("auto");

  const [summary, setSummary] = useState<MetricsSummaryResponse | null>(null);
  const [byStrategy, setByStrategy] = useState<MetricsByStrategyResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const effectiveDataset = source === "chat" ? "all" : datasetId;
      const effectiveCmp = source === "experiments" ? comparisonGroupId : "all";
      const [ds, cmps, sum, strat] = await Promise.all([
        api.listDatasets(),
        api.listComparisons(providerMode).catch(() => [] as ExperimentComparisonOut[]),
        api.getMetricsSummary({
          source,
          provider_mode: providerMode,
          dataset_id: effectiveDataset,
          comparison_group_id: effectiveCmp,
          strategy,
          days,
        }),
        api.getMetricsByStrategy({
          source,
          provider_mode: providerMode,
          dataset_id: effectiveDataset,
          comparison_group_id: effectiveCmp,
          strategy,
          days,
        }),
      ]);
      setDatasets(ds);
      setComparisons(cmps);
      setSummary(sum);
      setByStrategy(strat);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore caricamento metriche.");
    } finally {
      setLoading(false);
    }
  }, [source, providerMode, datasetId, comparisonGroupId, strategy, days]);

  useEffect(() => {
    void fetchAll();
  }, [fetchAll]);

  const leftChartData = useMemo<ChartBarDatum[]>(() => {
    if (!byStrategy) return [];
    if (byStrategy.has_ground_truth) {
      return byStrategy.strategies.map((s) => ({
        label: s.label,
        value: s.accuracy ?? 0,
        displayValue: s.accuracy !== null ? `${s.accuracy.toFixed(1).replace(".", ",")}%` : "N/D",
        sampleNote:
          s.accuracy_sample_size > 0
            ? `n=${s.accuracy_sample_size} (${evalMethodBadge(s.evaluation_method).label})`
            : "Nessun task valutato",
      }));
    }
    return byStrategy.strategies.map((s) => ({
      label: s.label,
      value: s.completed_count,
      displayValue: `${s.completed_count}`,
      sampleNote: `${s.completed_count}/${s.run_count} run completate`,
    }));
  }, [byStrategy]);

  const hasRealCost = Boolean(
    byStrategy?.strategies.some((s) => s.avg_cost_usd !== null && s.cost_measurement_source !== "mock")
  );
  const effectiveRightMode =
    rightMetric === "auto" ? (hasRealCost ? "cost" : "tokens") : rightMetric;

  const rightChartData = useMemo<ChartBarDatum[]>(() => {
    if (!byStrategy) return [];
    if (effectiveRightMode === "cost") {
      return byStrategy.strategies.map((s) => ({
        label: s.label,
        value: s.avg_cost_usd ?? 0,
        displayValue:
          s.avg_cost_usd !== null ? `$${s.avg_cost_usd.toFixed(3).replace(".", ",")}` : "N/D",
        sampleNote: `Fonte: ${s.cost_measurement_source} (n=${s.run_count})`,
      }));
    }
    if (effectiveRightMode === "latency") {
      return byStrategy.strategies.map((s) => ({
        label: s.label,
        value: s.avg_latency_ms ? Number((s.avg_latency_ms / 1000).toFixed(2)) : 0,
        displayValue: formatLatency(s.avg_latency_ms),
        sampleNote: `Latenza media su ${s.run_count} run`,
      }));
    }
    return byStrategy.strategies.map((s) => ({
      label: s.label,
      value: Math.round(s.avg_tokens ?? 0),
      displayValue: s.avg_tokens ? `${Math.round(s.avg_tokens).toLocaleString("it-IT")}` : "0",
      sampleNote: `Token medi/run (${s.cost_measurement_source})`,
    }));
  }, [byStrategy, effectiveRightMode]);

  const accBadge = evalMethodBadge(summary?.accuracy_method || "none");
  const routerDist = byStrategy?.router_distribution;
  const adaptiveRow = byStrategy?.strategies.find((s) => s.strategy === "adaptive");

  return (
    <AppShell
      health={health}
      title="Dashboard metriche"
      subtitle="Metriche reali raggruppate per strategia configurata, con separazione Esperimenti/Chat e Pass@1 su test unitari."
      titleIcon={<BarChart2 className="h-6 w-6" />}
    >
      <div className="mx-auto max-w-[1400px] space-y-6 p-4 sm:p-6 lg:p-7">
        <MetricsFilters
          source={source}
          providerMode={providerMode}
          datasets={datasets}
          comparisons={comparisons}
          datasetId={datasetId}
          comparisonGroupId={comparisonGroupId}
          strategy={strategy}
          days={days}
          loading={loading}
          onSourceChange={(v) => {
            setSource(v);
            if (v === "chat") {
              setDatasetId("all");
              setComparisonGroupId("all");
            }
          }}
          onProviderModeChange={setProviderMode}
          onDatasetChange={setDatasetId}
          onComparisonGroupChange={setComparisonGroupId}
          onStrategyChange={setStrategy}
          onDaysChange={setDays}
          onRefresh={() => void fetchAll()}
        />

        {summary && (summary.ambiguous_runs ?? 0) > 0 && (
          <div className="rounded-xl border border-[#FDE2B3] bg-[#FFFBF2] px-4 py-2.5 text-[12.5px] text-[#9A5B13]">
            Rilevati <strong>{summary.ambiguous_runs}</strong> record con origine ambigua: esclusi automaticamente dai confronti di Esperimenti e dalla cronologia Chat.
          </div>
        )}

        {error && <ErrorNotice message={error} onRetry={() => void fetchAll()} />}

        {/* 4 KPI cards (ZERO cifre inventate, metodo di valutazione sempre visibile) */}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <MetricsKpiCard
            title="Accuratezza"
            value={
              summary && summary.accuracy !== null
                ? `${summary.accuracy.toFixed(1).replace(".", ",")}%`
                : "N/D"
            }
            sublabel={
              summary && summary.accuracy_sample_size > 0
                ? `Su ${summary.accuracy_sample_size} task · ${summary.accuracy_definition}`
                : source === "chat"
                ? "Le chat interattive non hanno ground truth automatica"
                : "Esegui un esperimento su dataset con test unitari o ground truth"
            }
            icon={<Target className="h-5 w-5" />}
            badge={
              <div className="flex flex-wrap items-center gap-1.5">
                <StatusBadge tone={accBadge.tone}>{accBadge.label}</StatusBadge>
                {summary && summary.accuracy_sample_size > 0 && (
                  <StatusBadge tone="purple">n = {summary.accuracy_sample_size}</StatusBadge>
                )}
              </div>
            }
          />

          <MetricsKpiCard
            title="Costo medio"
            value={formatCost(summary?.avg_cost_usd, summary?.cost_measurement_source)}
            sublabel={
              summary?.cost_measurement_source === "mock"
                ? "MockProvider attivo: spesa reale $0,00 (non sommata)"
                : summary?.cost_sample_size
                ? `Totale ${formatCost(summary.total_cost_usd)} su ${summary.cost_sample_size} run reali`
                : "Nessuna chiamata a provider a pagamento"
            }
            icon={<Coins className="h-5 w-5" />}
            badge={
              <StatusBadge
                tone={summary?.cost_measurement_source === "provider_reported" ? "green" : "purple"}
              >
                {summary?.cost_measurement_source === "provider_reported"
                  ? "Provider reale"
                  : summary?.cost_measurement_source === "mock"
                  ? "Demo (mock)"
                  : "Non disponibile"}
              </StatusBadge>
            }
          />

          <MetricsKpiCard
            title="Tempo medio"
            value={formatLatency(summary?.avg_latency_ms)}
            sublabel={
              summary && summary.total_runs > 0
                ? summary.median_latency_ms !== null && summary.median_latency_ms !== undefined
                  ? `Mediana ${formatLatency(summary.median_latency_ms)} · p95 ${formatLatency(summary.p95_latency_ms)} (n=${summary.total_runs})`
                  : `Latenza reale misurata su ${summary.total_runs} esecuzioni`
                : "Nessuna esecuzione nel filtro selezionato"
            }
            icon={<Clock className="h-5 w-5" />}
          />

          <MetricsKpiCard
            title={source === "experiments" ? "Task esperimenti" : source === "chat" ? "Run Chat" : "Task totali"}
            value={(summary?.total_runs ?? 0).toLocaleString("it-IT")}
            sublabel={
              summary
                ? `${summary.completed_runs} completate · ${summary.failed_runs} errori · ${summary.cancelled_runs} annullate`
                : "Conteggio reale dal database"
            }
            icon={<Users className="h-5 w-5" />}
          />
        </div>

        {/* 2 Grafici affiancati raggruppati per STRATEGIA CONFIGURATA (zero leak tra bucket) */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <MetricsStrategyChart
            title={
              byStrategy?.has_ground_truth
                ? "Accuratezza per strategia configurata"
                : "Run completate per strategia configurata"
            }
            subtitle={byStrategy?.metric_unit_note}
            icon={<BarChart2 className="h-5 w-5" />}
            data={leftChartData}
            unitSuffix={byStrategy?.has_ground_truth ? "%" : ""}
            emptyMessage={
              source === "experiments"
                ? "Avvia un esperimento (o un confronto multi-strategia) dalla pagina Esperimenti."
                : "Nessuna run registrata nel filtro corrente."
            }
          />

          <MetricsStrategyChart
            title={
              effectiveRightMode === "cost"
                ? "Costo medio per strategia"
                : effectiveRightMode === "latency"
                ? "Latenza media per strategia"
                : "Token medi per strategia (demo/stima)"
            }
            subtitle={
              effectiveRightMode === "cost"
                ? "USD medi per run (esclude MockProvider)"
                : effectiveRightMode === "latency"
                ? "Secondi medi misurati per singola run"
                : "Media token per run raggruppata per strategia configurata"
            }
            icon={<Coins className="h-5 w-5" />}
            data={rightChartData}
            unitSuffix={effectiveRightMode === "latency" ? "s" : ""}
            emptyMessage={
              effectiveRightMode === "cost"
                ? "Nessuna spesa USD registrata (Modalità demo/MockProvider)."
                : "Nessun dato disponibile nel filtro selezionato."
            }
            headerRight={
              <div className="inline-flex rounded-xl border border-[#E6E1F8] bg-[#FAF9FF] p-0.5 text-[11.5px]">
                {(
                  [
                    ["tokens", "Token"],
                    ["cost", "Costo $"],
                    ["latency", "Latenza"],
                  ] as const
                ).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    onClick={() => setRightMetric(key)}
                    className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                      effectiveRightMode === key
                        ? "bg-[#6D4BE8] text-white"
                        : "text-[#5B567C] hover:text-[#1D1B38]"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            }
          />
        </div>

        {/* Pannello dedicato: Distribuzione effettiva delle scelte del Router (distinto dalla strategia configurata!) */}
        {routerDist && summary && summary.total_runs > 0 && (
          <section
            aria-label="Distribuzione effettiva del Router"
            className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Share2 className="h-5 w-5 text-[#6D4BE8]" />
                <div>
                  <h2 className="text-[16px] font-bold text-[#171630]">
                    Distribuzione effettiva delle decisioni del Router
                  </h2>
                  <p className="text-[12px] text-[#7A759C]">
                    Mostra i rami realmente eseguiti (distinti dalla strategia configurata: le run in
                    fallback per verifica non disponibile non gonfiano il conteggio di Verifica).
                  </p>
                </div>
              </div>
              {adaptiveRow && adaptiveRow.run_count > 0 && (
                <StatusBadge tone="purple">
                  In Adaptiva ({adaptiveRow.run_count} task): {adaptiveRow.router_distribution.direct} diretti ·{" "}
                  {adaptiveRow.router_distribution.debate_judge} dibattito ·{" "}
                  {adaptiveRow.router_distribution.debate_judge_verify} verifica reale
                </StatusBadge>
              )}
            </div>

            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3.5">
                <div className="text-[12px] font-medium text-[#6B668E]">Eseguiti: Diretto</div>
                <div className="mt-1 text-[22px] font-extrabold text-[#171630] tabular-nums">
                  {routerDist.direct}
                </div>
              </div>
              <div className="rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3.5">
                <div className="text-[12px] font-medium text-[#6B668E]">Eseguiti: Dibattito + Judge</div>
                <div className="mt-1 text-[22px] font-extrabold text-[#5B3CE0] tabular-nums">
                  {routerDist.debate_judge}
                </div>
              </div>
              <div className="rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3.5">
                <div className="text-[12px] font-medium text-[#6B668E]">Eseguiti: Verifica reale</div>
                <div className="mt-1 text-[22px] font-extrabold text-[#15803D] tabular-nums">
                  {routerDist.debate_judge_verify}
                </div>
              </div>
              <div className="rounded-xl border border-[#FDE2B3] bg-[#FFFBF2] p-3.5">
                <div className="text-[12px] font-medium text-[#9A5B13]">
                  Fallback (verifica non disp.)
                </div>
                <div className="mt-1 text-[22px] font-extrabold text-[#B5650B] tabular-nums">
                  {routerDist.verification_fallbacks}
                </div>
              </div>
            </div>
          </section>
        )}

        {/* Riga inferiore: Esperimenti recenti + Dataset */}
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[2fr_1fr]">
          <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
            <div className="flex items-center justify-between gap-2 pb-4">
              <div className="flex items-center gap-2.5">
                <FlaskConical className="h-5 w-5 text-[#6D4BE8]" />
                <h2 className="text-[16px] font-bold text-[#171630]">Esperimenti recenti</h2>
              </div>
              <Link
                to="/experiments"
                className="text-[12.5px] font-semibold text-[#6D4BE8] hover:underline"
              >
                Apri Laboratorio Esperimenti →
              </Link>
            </div>

            {!summary || summary.recent_experiments.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-[#E4DFF8] bg-[#FAF9FF] p-6 text-center">
                <p className="text-[13.5px] font-semibold text-[#2C284B]">
                  {source === "chat"
                    ? "Filtro impostato su Solo Chat"
                    : "Nessun esperimento batch eseguito"}
                </p>
                <p className="mt-1 text-[12.5px] text-[#757098]">
                  Importa un dataset con test Python e lancia un confronto multi-strategia dalla
                  sezione Esperimenti.
                </p>
                <Link
                  to="/experiments"
                  className="mt-3 inline-flex items-center gap-1.5 rounded-xl bg-[#6D4BE8] px-3.5 py-2 text-[12.5px] font-semibold text-white hover:bg-[#5938D4] transition"
                >
                  Vai a Esperimenti
                </Link>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13.5px]">
                  <thead>
                    <tr className="border-b border-[#EFEBFB] text-[12px] font-semibold text-[#7A759C]">
                      <th className="py-2.5 pr-3">Strategia</th>
                      <th className="py-2.5 pr-3">Dataset / Nome</th>
                      <th className="py-2.5 pr-3">Accuratezza</th>
                      <th className="py-2.5 pr-3">Valutazione</th>
                      <th className="py-2.5">Stato</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#F4F1FC]">
                    {summary.recent_experiments.map((exp) => {
                      const st = formatRunStatus(exp.status);
                      const strat = formatStrategyLabel(exp.strategy);
                      const em = evalMethodBadge(exp.evaluation_method);
                      return (
                        <tr key={exp.id} className="hover:bg-[#FAF9FF]">
                          <td className="py-3 pr-3 font-semibold text-[#1B1836]">
                            {strat.shortLabel}
                          </td>
                          <td className="py-3 pr-3 text-[#413C63]">
                            <Link to="/experiments" className="hover:text-[#6D4BE8] hover:underline">
                              {exp.dataset_name || exp.name}
                            </Link>
                          </td>
                          <td className="py-3 pr-3 font-semibold tabular-nums">
                            {exp.accuracy !== null
                              ? `${exp.accuracy.toFixed(1).replace(".", ",")}%`
                              : "N/D"}
                          </td>
                          <td className="py-3 pr-3">
                            <StatusBadge tone={em.tone}>{em.label}</StatusBadge>
                          </td>
                          <td className="py-3">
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
            )}
          </section>

          <section className="flex flex-col justify-between rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
            <div>
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <Database className="h-5 w-5 text-[#6D4BE8]" />
                  <h2 className="text-[16px] font-bold text-[#171630]">Dataset</h2>
                </div>
                <Link
                  to="/datasets"
                  className="text-[12.5px] font-semibold text-[#6D4BE8] hover:underline"
                >
                  Apri →
                </Link>
              </div>

              <div className="mt-6 grid grid-cols-2 divide-x divide-[#EFEBFB] text-center">
                <div className="px-2">
                  <div className="text-[30px] font-extrabold text-[#171630] tabular-nums">
                    {(summary?.datasets_count ?? 0).toLocaleString("it-IT")}
                  </div>
                  <div className="mt-1 text-[13px] text-[#6B668E]">Dataset</div>
                </div>
                <div className="px-2">
                  <div className="text-[30px] font-extrabold text-[#171630] tabular-nums">
                    {(summary?.dataset_items_count ?? 0).toLocaleString("it-IT")}
                  </div>
                  <div className="mt-1 text-[13px] text-[#6B668E]">Task totali</div>
                </div>
              </div>
            </div>

            <div className="mt-6 rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3 text-[12px] text-[#635E86]">
              {summary && summary.datasets_count > 0
                ? "I dataset con test Python consentono di misurare Pass@1 reale su tutte le strategie."
                : "Carica il Dataset Demo (5 task con assert pytest) dalla pagina Dataset per iniziare subito."}
            </div>
          </section>
        </div>
      </div>
    </AppShell>
  );
};
