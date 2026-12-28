import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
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
  ProjectOut,
  ProviderModeFilter,
  RouterModeType,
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

const ALL_STRATEGIES: Array<{
  id: ExperimentStrategy;
  code: string;
  label: string;
  hint: string;
}> = [
  { id: "direct", code: "A", label: "Singolo (A)", hint: "Solo Agente Code, nessun dibattito né verifica" },
  { id: "always", code: "B", label: "Always (B)", hint: "Dibattito Research↔Critic + Judge sempre, senza verifica" },
  {
    id: "adaptive_no_verify",
    code: "C",
    label: "Adattiva no ver. (C)",
    hint: "Router adattivo: diretto su basso, dibattito su medio/alto, senza verifica",
  },
  {
    id: "adaptive",
    code: "D",
    label: "Adaptiva + ver. (D)",
    hint: "Stesso router di C, con verifica aggiunta solo sul ramo alto",
  },
  {
    id: "simulate",
    code: "E",
    label: "Simulazione (E)",
    hint: "Previsione conseguenze senza dibattito + Judge (baseline P4)",
  },
  {
    id: "verify",
    code: "V",
    label: "Verifica tutti",
    hint: "Forza dibattito + verifica sandbox su tutti i task",
  },
];

function evalLabel(method: string): { label: string; tone: "green" | "amber" | "purple" | "neutral" } {
  if (method === "unit_tests") return { label: "Pass@1 (Test)", tone: "green" };
  if (method === "keyword_heuristic") return { label: "Lessicale (kw)", tone: "amber" };
  if (method === "mixed") return { label: "Misto", tone: "purple" };
  return { label: "N/D", tone: "neutral" };
}

export const ExperimentsPage: React.FC<ExperimentsPageProps> = ({ health }) => {
  const { experimentId: routeExpId } = useParams<{ experimentId?: string }>();
  const navigate = useNavigate();

  const [datasets, setDatasets] = useState<DatasetOut[]>([]);
  const [projects, setProjects] = useState<ProjectOut[]>([]);
  const [experiments, setExperiments] = useState<ExperimentOut[]>([]);
  const [comparisons, setComparisons] = useState<ExperimentComparisonOut[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<ExperimentDetailOut | null>(null);
  const [providerFilter, setProviderFilter] = useState<ProviderModeFilter>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Parametri lancio
  const [launchMode, setLaunchMode] = useState<"compare" | "single">("compare");
  const [name, setName] = useState("Confronto P4 A-E");
  const [datasetId, setDatasetId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [splitFilter, setSplitFilter] = useState<"all" | "dev" | "eval" | "test">("all");
  const [routerMode, setRouterMode] = useState<RouterModeType>("hybrid_default");
  const [strategy, setStrategy] = useState<ExperimentStrategy>("adaptive");
  const [selectedStrategies, setSelectedStrategies] = useState<ExperimentStrategy[]>([
    "direct",
    "always",
    "adaptive_no_verify",
    "adaptive",
    "simulate",
  ]);
  const [pairedProtocol, setPairedProtocol] = useState(true);
  const [includeOracleControl, setIncludeOracleControl] = useState(false);
  const [randomSeed, setRandomSeed] = useState(42);
  const [maxItems, setMaxItems] = useState(5);
  const [maxRefinementCycles, setMaxRefinementCycles] = useState<0 | 1>(0);
  const [launching, setLaunching] = useState(false);

  // Guard contro risposte tardive / cambi rapidi di selezione esperimento
  const selectedIdRef = useRef<string | null>(routeExpId || null);
  const detailReqTokenRef = useRef<number>(0);

  const fetchExperimentDetail = useCallback(async (expId: string) => {
    selectedIdRef.current = expId;
    const token = ++detailReqTokenRef.current;
    try {
      const det = await api.getExperiment(expId);
      if (selectedIdRef.current === expId && detailReqTokenRef.current === token) {
        setSelectedDetail(det);
      }
    } catch (err) {
      if (selectedIdRef.current === expId && detailReqTokenRef.current === token) {
        setError(err instanceof Error ? err.message : "Impossibile caricare il dettaglio.");
      }
    }
  }, []);

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [ds, projs, exps, cmps] = await Promise.all([
        api.listDatasets(),
        api.getProjects().catch(() => [] as ProjectOut[]),
        api.listExperiments(providerFilter),
        api.listComparisons(providerFilter),
      ]);
      setDatasets(ds);
      setProjects(projs);
      setExperiments(exps);
      setComparisons(cmps);
      if (!datasetId && ds.length > 0) {
        setDatasetId(ds[0].id);
      }
      const targetId = selectedIdRef.current || routeExpId || null;
      if (targetId && exps.some((e) => e.id === targetId)) {
        await fetchExperimentDetail(targetId);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore caricamento esperimenti.");
    } finally {
      setLoading(false);
    }
  }, [datasetId, providerFilter, routeExpId, fetchExperimentDetail]);

  useEffect(() => {
    void loadData();
  }, [providerFilter]);

  useEffect(() => {
    if (routeExpId && routeExpId !== selectedIdRef.current) {
      void fetchExperimentDetail(routeExpId);
    }
  }, [routeExpId, fetchExperimentDetail]);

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

  const handleSelectExperiment = async (expId: string) => {
    navigate(`/experiments/${expId}`);
    await fetchExperimentDetail(expId);
  };

  const handleLaunch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!datasetId || !name.trim()) return;
    setLaunching(true);
    setError(null);
    try {
      if (launchMode === "compare") {
        if (selectedStrategies.length < 2 && !includeOracleControl) {
          setError("Seleziona almeno due strategie da confrontare.");
          setLaunching(false);
          return;
        }
        const cmp = await api.compareExperiments({
          name: name.trim(),
          dataset_id: datasetId,
          project_id: projectId || null,
          strategies: selectedStrategies,
          router_mode: routerMode,
          include_oracle_control: includeOracleControl,
          split_filter: splitFilter,
          max_items: maxItems,
          max_refinement_cycles: maxRefinementCycles,
          paired_protocol: pairedProtocol,
          random_seed: randomSeed,
        });
        await loadData();
        if (cmp.experiments[0]) {
          await handleSelectExperiment(cmp.experiments[0].id);
        }
      } else {
        const created = await api.createExperiment({
          name: name.trim(),
          dataset_id: datasetId,
          project_id: projectId || null,
          strategy,
          router_mode: routerMode,
          split_filter: splitFilter,
          max_items: maxItems,
          max_refinement_cycles: maxRefinementCycles,
          random_seed: randomSeed,
        });
        await loadData();
        await handleSelectExperiment(created.id);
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

  return (
    <AppShell
      health={health}
      title="Laboratorio Esperimenti"
      subtitle="Seleziona dataset, condizioni A–E, router e parametri; monitora batch, errori, confronti e replay in completo isolamento dalla Chat."
      titleIcon={<FlaskConical className="h-6 w-6" />}
      headerActions={
        <div className="flex flex-wrap items-center gap-2">
          <div
            role="tablist"
            aria-label="Filtra esperimenti per provider"
            className="inline-flex rounded-xl border border-[#E5E0F8] bg-white p-0.5 text-[12px]"
          >
            {(
              [
                ["all", "Tutti"],
                ["real", "Solo reali"],
                ["mock", "Solo mock"],
              ] as const
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                role="tab"
                aria-selected={providerFilter === val}
                onClick={() => setProviderFilter(val)}
                className={`rounded-lg px-2.5 py-1 font-semibold transition ${
                  providerFilter === val
                    ? "bg-[#6D4BE8] text-white"
                    : "text-[#58537A] hover:text-[#1D1A38]"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => void loadData()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#E5E0F8] bg-white px-3 py-1.5 text-[12.5px] font-semibold text-[#5535CC] hover:bg-[#F5F1FF]"
          >
            <RefreshCw className="h-4 w-4" />
            Aggiorna
          </button>
        </div>
      }
    >
      <div className="mx-auto max-w-[1400px] space-y-6 p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} onRetry={() => void loadData()} />}

        {/* Pannello lancio: Confronto Multi-Condizione (A–E) oppure Singolo Batch */}
        <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-[16px] font-bold text-[#171630]">Avvia esperimento su dataset</h2>
              <p className="mt-0.5 text-[13px] text-[#6E698F]">
                Le run batch hanno <code>conversation_id = null</code> (nessuna contaminazione della Chat)
                e separano esplicitamente smoke test Mock da provider LLM reali.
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
                Confronto A–E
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
                <p className="text-[14px] font-semibold text-[#232042]">Nessun dataset disponibile</p>
                <p className="text-[12.5px] text-[#6E698F]">
                  Carica il Dataset Demo oppure importa un file JSON/JSONL dalla sezione Dataset.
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
                    aria-label="Dataset esperimento"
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

                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Split</span>
                  <select
                    aria-label="Split dataset"
                    value={splitFilter}
                    onChange={(e) => setSplitFilter(e.target.value as "all" | "dev" | "eval" | "test")}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  >
                    <option value="all">Tutti gli split</option>
                    <option value="dev">Solo sviluppo (dev)</option>
                    <option value="eval">Solo valutazione (eval)</option>
                    <option value="test">Solo test riservato (test)</option>
                  </select>
                </label>

                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Router</span>
                  <select
                    aria-label="Modalità router"
                    value={routerMode}
                    onChange={(e) => setRouterMode(e.target.value as RouterModeType)}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  >
                    <option value="hybrid_default">Ibrido (Estimator + regole)</option>
                    <option value="rules">Solo regole deterministiche</option>
                    <option value="llm">Router LLM + soglie</option>
                    <option value="oracle">Router ideale (oracolo)</option>
                  </select>
                </label>
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4 items-end">
                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Repository (opzionale)</span>
                  <select
                    aria-label="Repository batch"
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  >
                    <option value="">Nessun repository (task standalone)</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>

                {launchMode === "single" ? (
                  <label className="block">
                    <span className="text-[12px] font-semibold text-[#565178]">Condizione / Strategia</span>
                    <select
                      aria-label="Strategia singolo esperimento"
                      value={strategy}
                      onChange={(e) => setStrategy(e.target.value as ExperimentStrategy)}
                      className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                    >
                      {ALL_STRATEGIES.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.label}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : (
                  <label className="block">
                    <span className="text-[12px] font-semibold text-[#565178]">Seed randomizzazione</span>
                    <input
                      type="number"
                      min={0}
                      max={999999}
                      value={randomSeed}
                      onChange={(e) => setRandomSeed(Math.max(0, Number(e.target.value)))}
                      className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                    />
                  </label>
                )}

                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Max task / strategia</span>
                  <input
                    type="number"
                    min={1}
                    max={50}
                    value={maxItems}
                    onChange={(e) => setMaxItems(Math.max(1, Math.min(50, Number(e.target.value))))}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  />
                </label>

                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Raffinamento v2</span>
                  <select
                    aria-label="Cicli di raffinamento post-Judge"
                    value={maxRefinementCycles}
                    onChange={(e) => setMaxRefinementCycles(Number(e.target.value) === 1 ? 1 : 0)}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] text-[#171630] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  >
                    <option value={0}>0 · Disattivato (solo v1)</option>
                    <option value={1}>1 · Revisione v2 automatica</option>
                  </select>
                </label>
              </div>

              {launchMode === "compare" && (
                <>
                  <div className="flex flex-wrap items-center gap-4 rounded-xl border border-[#ECE8F8] bg-[#FAF9FF] px-3.5 py-2.5 text-[12.5px]">
                    <label className="inline-flex items-center gap-2 cursor-pointer font-semibold text-[#1A1835]">
                      <input
                        type="checkbox"
                        checked={pairedProtocol}
                        onChange={(e) => setPairedProtocol(e.target.checked)}
                        className="h-4 w-4 accent-[#6D4BE8]"
                      />
                      <span>Protocollo appaiato (riusa 1 proposta iniziale e congela router tra C e D)</span>
                    </label>
                    <label className="inline-flex items-center gap-2 cursor-pointer font-semibold text-[#1A1835]">
                      <input
                        type="checkbox"
                        checked={includeOracleControl}
                        onChange={(e) => setIncludeOracleControl(e.target.checked)}
                        className="h-4 w-4 accent-[#6D4BE8]"
                      />
                      <span>Includi controllo D_oracle (router ideale con etichette di rischio)</span>
                    </label>
                  </div>

                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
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
                </>
              )}

              <div>
                <button
                  type="submit"
                  disabled={launching || (launchMode === "compare" && selectedStrategies.length < 2 && !includeOracleControl)}
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2.5 text-[13.5px] font-semibold text-white shadow-[0_4px_12px_rgba(109,75,232,0.28)] hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50 transition"
                >
                  {launchMode === "compare" ? <GitCompare className="h-4 w-4" /> : <Play className="h-4 w-4" />}
                  {launching
                    ? "Avvio..."
                    : launchMode === "compare"
                    ? `Confronta ${selectedStrategies.length + (includeOracleControl ? 1 : 0)} condizioni`
                    : "Avvia batch"}
                </button>
              </div>
            </form>
          )}
        </section>

        {/* Confronti multi-strategia side-by-side */}
        {comparisons.length > 0 && (
          <section className="space-y-4">
            <div className="flex items-center gap-2">
              <GitCompare className="h-5 w-5 text-[#6D4BE8]" />
              <h2 className="text-[16px] font-bold text-[#171630]">
                Confronti multi-condizione ({comparisons.length})
              </h2>
            </div>

            {comparisons.map((cmp) => (
              <div
                key={cmp.comparison_group_id}
                className="rounded-2xl border border-[#DFD8FA] bg-white p-5 shadow-card"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#F2EFFB]">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-[15.5px] font-bold text-[#171630]">{cmp.name}</h3>
                      <StatusBadge tone={cmp.is_demo_provider ? "amber" : "green"}>
                        {cmp.is_demo_provider ? "Smoke Mock (non scientifico)" : "Provider reale"}
                      </StatusBadge>
                      {cmp.paired_protocol && (
                        <StatusBadge tone="purple">
                          Appaiato · seed {cmp.random_seed ?? 42}
                        </StatusBadge>
                      )}
                    </div>
                    <p className="text-[12.5px] text-[#6E698F]">
                      Dataset: <strong>{cmp.dataset_name || cmp.dataset_id}</strong> · Avviato il{" "}
                      {formatDateTime(cmp.created_at)}
                    </p>
                  </div>
                  <StatusBadge tone="purple">{cmp.experiments.length} condizioni</StatusBadge>
                </div>

                <div className="mt-3 overflow-x-auto">
                  <table className="w-full text-left text-[13px]">
                    <thead>
                      <tr className="border-b border-[#EFEBFB] text-[12px] font-semibold text-[#7A759C]">
                        <th className="py-2 pr-3">Cond.</th>
                        <th className="py-2 pr-3">Avanzamento</th>
                        <th className="py-2 pr-3">Esito / E2E</th>
                        <th className="py-2 pr-3">Metodo</th>
                        <th className="py-2 pr-3">Token medi</th>
                        <th className="py-2 pr-3">Latenza med / p95</th>
                        <th className="py-2 pr-3">Rami eseguiti</th>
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
                              <StatusBadge tone={strat.tone}>
                                {exp.condition_code ? `[${exp.condition_code}] ` : ""}
                                {strat.shortLabel}
                              </StatusBadge>
                            </td>
                            <td className="py-2.5 pr-3 tabular-nums">
                              {exp.completed_items} / {exp.total_items}
                              {(exp.failed_items ?? 0) > 0 && (
                                <span className="ml-1 text-[#C62828] font-semibold">
                                  ({exp.failed_items} err)
                                </span>
                              )}
                            </td>
                            <td className="py-2.5 pr-3 font-bold tabular-nums text-[#171630]">
                              {exp.end_to_end_success_rate !== null && exp.end_to_end_success_rate !== undefined
                                ? `${exp.end_to_end_success_rate.toFixed(1).replace(".", ",")}%`
                                : exp.accuracy !== null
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
                              {formatLatency(exp.median_latency_ms ?? exp.avg_latency_ms)} /{" "}
                              {formatLatency(exp.p95_latency_ms)}
                            </td>
                            <td className="py-2.5 pr-3 text-[12px] text-[#5B567E]">
                              {rd.direct} dir · {rd.debate_judge} dib · {rd.debate_judge_verify} ver
                              {(rd.simulate_judge ?? 0) > 0 && ` · ${rd.simulate_judge} sim`}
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
              Nessun esperimento registrato nel filtro corrente.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-[13.5px]">
                <thead>
                  <tr className="border-b border-[#EFEBFB] text-[12px] font-semibold text-[#7A759C]">
                    <th className="py-2.5 pr-3">Nome / Provider</th>
                    <th className="py-2.5 pr-3">Dataset</th>
                    <th className="py-2.5 pr-3">Strategia</th>
                    <th className="py-2.5 pr-3">Avanzamento</th>
                    <th className="py-2.5 pr-3">Esito</th>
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
                          <div className="mt-1 flex flex-wrap items-center gap-1">
                            <StatusBadge tone={exp.is_demo_provider ? "amber" : "green"}>
                              {exp.is_demo_provider ? "Mock" : exp.provider}
                            </StatusBadge>
                            {exp.max_refinement_cycles > 0 && (
                              <StatusBadge tone="purple">v2</StatusBadge>
                            )}
                          </div>
                          {exp.error && (
                            <div className="mt-1 inline-flex items-center gap-1 text-[11.5px] font-normal text-[#C62828]">
                              <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                              <span className="truncate max-w-[260px]" title={exp.error}>
                                {exp.error}
                              </span>
                            </div>
                          )}
                        </td>
                        <td className="py-3 pr-3 text-[#4C476D]">{exp.dataset_name || "—"}</td>
                        <td className="py-3 pr-3">
                          <StatusBadge tone={strat.tone}>{strat.shortLabel}</StatusBadge>
                        </td>
                        <td className="py-3 pr-3 tabular-nums text-[#3E3A60]">
                          {exp.completed_items} / {exp.total_items}
                          {(exp.failed_items ?? 0) > 0 && (
                            <span className="block text-[11px] font-semibold text-[#C62828]">
                              {exp.failed_items} falliti
                            </span>
                          )}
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
          <section className="rounded-2xl border border-[#DFD8FA] bg-white p-5 shadow-card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-4 border-b border-[#F2EFFB]">
              <div>
                <h3 className="text-[16px] font-bold text-[#171630]">
                  Run dell&apos;esperimento: {selectedDetail.experiment.name}
                </h3>
                <p className="text-[12.5px] text-[#6E698F]">
                  Creato il {formatDateTime(selectedDetail.experiment.created_at)} · Politica:{" "}
                  <strong>{formatStrategyLabel(selectedDetail.experiment.strategy).shortLabel}</strong>{" "}
                  · Router: <strong>{selectedDetail.experiment.router_mode || "hybrid_default"}</strong>{" "}
                  · Provider: {selectedDetail.experiment.provider}
                </p>
              </div>
              <StatusBadge tone={formatRunStatus(selectedDetail.experiment.status).tone}>
                {formatRunStatus(selectedDetail.experiment.status).label}
              </StatusBadge>
            </div>

            {selectedDetail.experiment.error && (
              <ErrorNotice
                title="Segnalazione errori nel batch"
                message={selectedDetail.experiment.error}
              />
            )}

            <div className="space-y-2.5">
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
                        {run.predicted_risk_level && (
                          <StatusBadge tone="neutral">Rischio: {run.predicted_risk_level}</StatusBadge>
                        )}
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
                      {run.error && (
                        <p className="mt-1 text-[12px] text-[#C62828]">{run.error}</p>
                      )}
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      <Link
                        to={`/debates/${run.id}?from=experiments&experimentId=${selectedDetail.experiment.id}`}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#DCD2FD] bg-white px-2.5 py-1.5 text-[12px] font-semibold text-[#5837D4] hover:bg-[#F3EEFF]"
                      >
                        Dibattito
                        <ExternalLink className="h-3.5 w-3.5" />
                      </Link>
                      <Link
                        to={`/replay/${run.id}?from=experiments&experimentId=${selectedDetail.experiment.id}`}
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
