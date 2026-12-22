import React from "react";
import { Calendar, Code2, Database, RefreshCw } from "lucide-react";
import type { DatasetOut } from "../../types/api";

interface MetricsFiltersProps {
  datasets: DatasetOut[];
  datasetId: string;
  strategy: string;
  days: number;
  loading: boolean;
  onDatasetChange: (v: string) => void;
  onStrategyChange: (v: string) => void;
  onDaysChange: (v: number) => void;
  onRefresh: () => void;
}

export const MetricsFilters: React.FC<MetricsFiltersProps> = ({
  datasets,
  datasetId,
  strategy,
  days,
  loading,
  onDatasetChange,
  onStrategyChange,
  onDaysChange,
  onRefresh,
}) => {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="flex flex-wrap items-center gap-2.5">
        <span className="text-[13.5px] font-semibold text-[#3C385E]">Filtri:</span>

        <label className="inline-flex items-center gap-2 rounded-xl border border-[#E5E0F8] bg-white px-3 py-2 text-[13px] shadow-card">
          <Database className="h-4 w-4 text-[#6D4BE8]" />
          <select
            aria-label="Filtra per dataset"
            value={datasetId}
            onChange={(e) => onDatasetChange(e.target.value)}
            className="bg-transparent font-medium text-[#1D1A38] focus:outline-none"
          >
            <option value="all">Dataset: Tutti</option>
            <option value="chat_only">Solo Chat interattive</option>
            {datasets.map((ds) => (
              <option key={ds.id} value={ds.id}>
                {ds.name}
              </option>
            ))}
          </select>
        </label>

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
