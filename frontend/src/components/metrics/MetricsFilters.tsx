import React from "react";
import { Calendar, Code2, Database, RefreshCw } from "lucide-react";
import type { DatasetOut, MetricsSourceFilter } from "../../types/api";

interface MetricsFiltersProps {
  source: MetricsSourceFilter;
  datasets: DatasetOut[];
  datasetId: string;
  strategy: string;
  days: number;
  loading: boolean;
  onSourceChange: (v: MetricsSourceFilter) => void;
  onDatasetChange: (v: string) => void;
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
  datasets,
  datasetId,
  strategy,
  days,
  loading,
  onSourceChange,
  onDatasetChange,
  onStrategyChange,
  onDaysChange,
  onRefresh,
}) => {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="text-[13.5px] font-semibold text-[#3C385E]">Filtri:</span>

        {/* Separatore esplicito di dominio: Esperimenti vs Chat vs Tutto */}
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

        <label className="inline-flex items-center gap-2 rounded-xl border border-[#E5E0F8] bg-white px-3 py-2 text-[13px] shadow-card">
          <Code2 className="h-4 w-4 text-[#6D4BE8]" />
          <select
            aria-label="Filtra per strategia"
            value={strategy}
            onChange={(e) => onStrategyChange(e.target.value)}
            className="bg-transparent font-medium text-[#1D1A38] focus:outline-none"
          >
            <option value="all">Strategia: Tutte</option>
            <option value="direct">Singolo (Diretto)</option>
            <option value="always">Always (Dibattito forzato)</option>
            <option value="adaptive">Adaptiva (Auto)</option>
            <option value="verify">Verifica (Dibattito + Test)</option>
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
