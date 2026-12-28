import React from "react";
import { Calendar, Code2, Cpu, Database, GitCompare, RefreshCw } from "lucide-react";
import type {
  DatasetOut,
  ExperimentComparisonOut,
  MetricsSourceFilter,
  ProviderModeFilter,
} from "../../types/api";

interface MetricsFiltersProps {
  source: MetricsSourceFilter;
  providerMode: ProviderModeFilter;
  datasets: DatasetOut[];
  comparisons?: ExperimentComparisonOut[];
  datasetId: string;
  comparisonGroupId?: string;
  strategy: string;
  days: number;
  loading: boolean;
  onSourceChange: (v: MetricsSourceFilter) => void;
  onProviderModeChange: (v: ProviderModeFilter) => void;
  onDatasetChange: (v: string) => void;
  onComparisonGroupChange?: (v: string) => void;
  onStrategyChange: (v: string) => void;
  onDaysChange: (v: number) => void;
  onRefresh: () => void;
}

const SOURCE_TABS: Array<{ id: MetricsSourceFilter; label: string }> = [
  { id: "experiments", label: "Esperimenti" },
  { id: "chat", label: "Chat" },
  { id: "all", label: "Tutto" },
];

export const MetricsFilters: React.FC<MetricsFiltersProps> = ({
  source,
  providerMode,
  datasets,
  comparisons = [],
  datasetId,
  comparisonGroupId = "all",
  strategy,
  days,
  loading,
  onSourceChange,
  onProviderModeChange,
  onDatasetChange,
  onComparisonGroupChange,
  onStrategyChange,
  onDaysChange,
  onRefresh,
}) => {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="text-[13.5px] font-semibold text-[#3C385E]">Filtri:</span>

        {/* Separatore esplicito di origine: Esperimenti vs Chat vs Tutto */}
        <div
          role="tablist"
          aria-label="Origine dati metriche"
          className="inline-flex rounded-xl border border-[#E5E0F8] bg-white p-0.5 shadow-card text-[12.5px]"
        >
          {SOURCE_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={source === tab.id}
              onClick={() => onSourceChange(tab.id)}
              className={`rounded-[9px] px-3 py-1.5 font-semibold transition ${
                source === tab.id
                  ? "bg-[#6D4BE8] text-white shadow-sm"
                  : "text-[#58537A] hover:text-[#1D1A38]"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Separatore esplicito Mock vs Provider reali */}
        <label className="inline-flex items-center gap-2 rounded-xl border border-[#E5E0F8] bg-white px-3 py-2 text-[13px] shadow-card">
          <Cpu className="h-4 w-4 text-[#6D4BE8]" />
          <select
            aria-label="Filtra per tipo provider"
            value={providerMode}
            onChange={(e) => onProviderModeChange(e.target.value as ProviderModeFilter)}
            className="bg-transparent font-medium text-[#1D1A38] focus:outline-none"
          >
            <option value="all">Provider: Tutti</option>
            <option value="real">Solo provider reali</option>
            <option value="mock">Solo demo (mock)</option>
          </select>
        </label>

        {source !== "chat" && (
          <label className="inline-flex items-center gap-2 rounded-xl border border-[#E5E0F8] bg-white px-3 py-2 text-[13px] shadow-card">
            <Database className="h-4 w-4 text-[#6D4BE8]" />
            <select
              aria-label="Filtra per dataset"
              value={datasetId}
              onChange={(e) => onDatasetChange(e.target.value)}
              className="bg-transparent font-medium text-[#1D1A38] focus:outline-none"
            >
              <option value="all">Dataset: Tutti</option>
              {datasets.map((ds) => (
                <option key={ds.id} value={ds.id}>
                  {ds.name}
                </option>
              ))}
            </select>
          </label>
        )}

        {source === "experiments" && comparisons.length > 0 && onComparisonGroupChange && (
          <label className="inline-flex items-center gap-2 rounded-xl border border-[#E5E0F8] bg-white px-3 py-2 text-[13px] shadow-card">
            <GitCompare className="h-4 w-4 text-[#6D4BE8]" />
            <select
              aria-label="Filtra per confronto esperimenti"
              value={comparisonGroupId}
              onChange={(e) => onComparisonGroupChange(e.target.value)}
              className="bg-transparent font-medium text-[#1D1A38] focus:outline-none max-w-[200px]"
            >
              <option value="all">Confronto: Tutti</option>
              {comparisons.map((c) => (
                <option key={c.comparison_group_id} value={c.comparison_group_id}>
                  {c.name} ({c.is_demo_provider ? "mock" : "reale"})
                </option>
              ))}
            </select>
          </label>
        )}

        <label className="inline-flex items-center gap-2 rounded-xl border border-[#E5E0F8] bg-white px-3 py-2 text-[13px] shadow-card">
          <Code2 className="h-4 w-4 text-[#6D4BE8]" />
          <select
            aria-label="Filtra per strategia"
            value={strategy}
            onChange={(e) => onStrategyChange(e.target.value)}
            className="bg-transparent font-medium text-[#1D1A38] focus:outline-none"
          >
            <option value="all">Strategia: Tutte</option>
            <option value="direct">Singolo (A)</option>
            <option value="always">Always (B)</option>
            <option value="adaptive_no_verify">Adattiva senza verifica (C)</option>
            <option value="adaptive">Adaptiva + verifica (D)</option>
            <option value="simulate">Simulazione (E)</option>
            <option value="verify">Verifica (tutti)</option>
          </select>
        </label>

        <label className="inline-flex items-center gap-2 rounded-xl border border-[#E5E0F8] bg-white px-3 py-2 text-[13px] shadow-card">
          <Calendar className="h-4 w-4 text-[#6D4BE8]" />
          <select
            aria-label="Filtra per intervallo date"
            value={days}
            onChange={(e) => onDaysChange(Number(e.target.value))}
            className="bg-transparent font-medium text-[#1D1A38] focus:outline-none"
          >
            <option value={7}>Ultimi 7 giorni</option>
            <option value={30}>Ultimi 30 giorni</option>
            <option value={0}>Tutto lo storico</option>
          </select>
        </label>
      </div>

      <button
        type="button"
        onClick={onRefresh}
        disabled={loading}
        className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2 text-[13px] font-semibold text-white shadow-[0_4px_12px_rgba(109,75,232,0.28)] hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-60 transition"
      >
        <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
        Aggiorna
      </button>
    </div>
  );
};
