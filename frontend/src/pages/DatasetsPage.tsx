import React, { useCallback, useEffect, useState } from "react";
import { Code2, Database, Eye, Sparkles, Trash2, Upload } from "lucide-react";
import { api } from "../api/client";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import type { DatasetDetailOut, DatasetOut, HealthResponse } from "../types/api";
import { formatDateTime } from "../utils/format";

interface DatasetsPageProps {
  health: HealthResponse | null;
}

const SAMPLE_JSONL = `{"id":"task_01","prompt":"Scrivi una funzione Python shortest_path_bfs(graph, start, goal) usando BFS.","entry_point":"shortest_path_bfs","test_code":"assert shortest_path_bfs({'A':['B'],'B':[]}, 'A', 'B') == ['A','B']"}
{"id":"task_02","prompt":"Scrivi una funzione Python format_greeting(name) che rimuove gli spazi superflui.","entry_point":"format_greeting","test_code":"assert format_greeting('  Marco ') == 'Ciao, Marco!'"}`;

export const DatasetsPage: React.FC<DatasetsPageProps> = ({ health }) => {
  const [datasets, setDatasets] = useState<DatasetOut[]>([]);
  const [preview, setPreview] = useState<DatasetDetailOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [format, setFormat] = useState<"jsonl" | "json">("jsonl");
  const [rawContent, setRawContent] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadDatasets = useCallback(async () => {
    setError(null);
    try {
      const list = await api.listDatasets();
      setDatasets(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore caricamento dataset.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDatasets();
  }, [loadDatasets]);

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    if (file.size > 1_048_576) {
      setError("Il file supera il limite massimo consentito di 1 MB.");
      return;
    }
    const text = await file.text();
    setRawContent(text);
    if (!name) {
      setName(file.name.replace(/\.(jsonl|json)$/i, ""));
    }
    setFormat(file.name.toLowerCase().endsWith(".json") ? "json" : "jsonl");
  };

  const handleImport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !rawContent.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await api.importDataset({
        name: name.trim(),
        description: description.trim(),
        format,
        raw_content: rawContent,
      });
      setName("");
      setDescription("");
      setRawContent("");
      setPreview(created);
      await loadDatasets();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore validazione dataset.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCreateDemo = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const created = await api.createDemoDataset();
      setPreview(created);
      await loadDatasets();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impossibile creare il dataset demo.");
    } finally {
      setSubmitting(false);
    }
  };

  const handlePreview = async (id: string) => {
    try {
      const detail = await api.getDataset(id);
      setPreview(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore anteprima dataset.");
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteDataset(id);
      if (preview?.dataset.id === id) setPreview(null);
      await loadDatasets();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore eliminazione dataset.");
    }
  };

  return (
    <AppShell
      health={health}
      title="Dataset"
      subtitle="Importa dataset JSON/JSONL con test unitari Python (Pass@1) o ground truth per esperimenti comparativi."
      titleIcon={<Database className="h-6 w-6" />}
      headerActions={
        <button
          type="button"
          onClick={() => void handleCreateDemo()}
          disabled={submitting}
          className="inline-flex items-center gap-1.5 rounded-xl bg-[#EFEAFF] px-3.5 py-2 text-[12.5px] font-semibold text-[#5837D4] hover:bg-[#E4DCFF] disabled:opacity-50 transition"
        >
          <Sparkles className="h-4 w-4" />
          Carica Dataset Demo (5 task · Pass@1)
        </button>
      }
    >
      <div className="mx-auto max-w-[1400px] space-y-6 p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} />}

        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 items-start">
          {/* Form import JSON / JSONL */}
          <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[16px] font-bold text-[#171630]">Importa dataset JSON / JSONL</h2>
              <button
                type="button"
                onClick={() => {
                  setName("Mini benchmark Python Pass@1");
                  setFormat("jsonl");
                  setRawContent(SAMPLE_JSONL);
                }}
                className="text-[12px] font-semibold text-[#6D4BE8] hover:underline"
              >
                Inserisci esempio con test_code
              </button>
            </div>

            <form onSubmit={(e) => void handleImport(e)} className="mt-4 space-y-3.5">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Nome dataset</span>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="es. HumanEval subset"
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  />
                </label>

                <label className="block">
                  <span className="text-[12px] font-semibold text-[#565178]">Formato</span>
                  <select
                    value={format}
                    onChange={(e) => setFormat(e.target.value as "jsonl" | "json")}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  >
                    <option value="jsonl">JSONL (un oggetto per riga)</option>
                    <option value="json">JSON (array di task)</option>
                  </select>
                </label>
              </div>

              <label className="block">
                <span className="text-[12px] font-semibold text-[#565178]">Descrizione</span>
                <input
                  type="text"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Descrizione opzionale dei task"
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                />
              </label>

              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[12px] font-semibold text-[#565178]">
                    Campi: prompt, test_code? (consigliato per Pass@1), entry_point?, expected_keywords?
                  </span>
                  <label className="inline-flex shrink-0 cursor-pointer items-center gap-1 text-[12px] font-semibold text-[#6D4BE8] hover:underline">
                    <Upload className="h-3.5 w-3.5" />
                    Carica file
                    <input
                      type="file"
                      accept=".json,.jsonl"
                      onChange={(e) => void handleFileChange(e)}
                      className="hidden"
                    />
                  </label>
                </div>
                <textarea
                  rows={6}
                  required
                  value={rawContent}
                  onChange={(e) => setRawContent(e.target.value)}
                  placeholder={SAMPLE_JSONL}
                  className="mt-1.5 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] p-3 font-mono text-[12px] text-[#1D1A38] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                />
              </div>

              <button
                type="submit"
                disabled={submitting || !name.trim() || !rawContent.trim()}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2 text-[13.5px] font-semibold text-white shadow-sm hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50 transition"
              >
                <Upload className="h-4 w-4" />
                {submitting ? "Importazione..." : "Valida e importa dataset"}
              </button>
            </form>
          </section>

          {/* Lista dataset salvati */}
          <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
            <h2 className="text-[16px] font-bold text-[#171630]">
              Dataset registrati ({datasets.length})
            </h2>

            {loading ? (
              <div className="mt-4 h-28 animate-pulse rounded-xl bg-[#F6F4FF]" />
            ) : datasets.length === 0 ? (
              <div className="mt-4 rounded-2xl border border-dashed border-[#E4DFF8] bg-[#FAF9FF] p-6 text-center">
                <p className="text-[14px] font-semibold text-[#232042]">
                  Nessun dataset registrato
                </p>
                <p className="mt-1 text-[12.5px] text-[#757098]">
                  Importa un file JSON/JSONL con campo <code>test_code</code> oppure usa
                  &ldquo;Carica Dataset Demo&rdquo; per testare subito Pass@1 e confronti tra
                  strategie.
                </p>
              </div>
            ) : (
              <div className="mt-4 space-y-3">
                {datasets.map((ds) => (
                  <div
                    key={ds.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#EFEBFB] bg-[#FAF9FF] p-4"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold text-[14.5px] text-[#171630]">{ds.name}</span>
                        {ds.is_demo && <StatusBadge tone="purple">Demo</StatusBadge>}
                        {ds.has_executable_tests ? (
                          <StatusBadge tone="green">Test Python Pass@1</StatusBadge>
                        ) : ds.has_ground_truth ? (
                          <StatusBadge tone="amber">Solo corrispondenza lessicale</StatusBadge>
                        ) : (
                          <StatusBadge tone="neutral">Senza ground truth</StatusBadge>
                        )}
                        {ds.summary?.is_binary_difficulty_source && (
                          <StatusBadge tone="blue">Difficoltà binaria (senza medium inventato)</StatusBadge>
                        )}
                      </div>
                      {ds.description && (
                        <p className="mt-1 text-[12.5px] text-[#69648B]">{ds.description}</p>
                      )}
                      {ds.summary && (
                        <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-[11px] text-[#5B567E]">
                          <span>
                            Difficoltà:{" "}
                            {Object.entries(ds.summary.derived_difficulty_counts)
                              .map(([k, v]) => `${k}=${v}`)
                              .join(", ")}
                          </span>
                          <span>·</span>
                          <span>
                            Rischio:{" "}
                            {Object.entries(ds.summary.risk_level_counts)
                              .map(([k, v]) => `${k}=${v}`)
                              .join(", ")}
                          </span>
                          {ds.summary.split_leakage_groups.length > 0 && (
                            <StatusBadge tone="red">Leakage tra split rilevato</StatusBadge>
                          )}
                        </div>
                      )}
                      <p className="mt-1 text-[11.5px] text-[#847FA5]">
                        {ds.item_count} task · formato {ds.source_format.toUpperCase()} ·{" "}
                        {formatDateTime(ds.created_at)}
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handlePreview(ds.id)}
                        className="inline-flex items-center gap-1 rounded-xl border border-[#DCD2FD] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#5837D4] hover:bg-[#F3EEFF]"
                      >
                        <Eye className="h-3.5 w-3.5" />
                        Anteprima
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleDelete(ds.id)}
                        className="rounded-xl border border-[#F8D0D0] bg-white p-1.5 text-[#C62828] hover:bg-[#FEECEC]"
                        aria-label={`Elimina dataset ${ds.name}`}
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Anteprima task del dataset selezionato */}
        {preview && (
          <section className="rounded-2xl border border-[#DFD8FA] bg-white p-5 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-[#F2EFFB]">
              <div>
                <h3 className="text-[16px] font-bold text-[#171630]">
                  Anteprima task — {preview.dataset.name}
                </h3>
                <p className="text-[12.5px] text-[#6E698F]">
                  {preview.items.length} task caricati e validati
                </p>
              </div>
              <button
                type="button"
                onClick={() => setPreview(null)}
                className="text-[12.5px] font-semibold text-[#6D4BE8] hover:underline"
              >
                Chiudi anteprima
              </button>
            </div>

            <div className="mt-4 space-y-3">
              {preview.items.map((item) => (
                <div
                  key={item.id}
                  className="rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3.5 text-[13px]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11.5px] font-semibold text-[#5E3EE0]">
                        {item.external_id}
                      </span>
                      {item.entry_point && (
                        <span className="inline-flex items-center gap-1 rounded bg-[#EFEAFF] px-1.5 py-0.5 font-mono text-[11px] text-[#5535CC]">
                          <Code2 className="h-3 w-3" />
                          {item.entry_point}()
                        </span>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {item.verifier_checks_code && <StatusBadge tone="blue">Check verificatore</StatusBadge>}
                      {item.test_code && <StatusBadge tone="green">Test riservati</StatusBadge>}
                      {item.original_difficulty_label && (
                        <StatusBadge tone="neutral">Orig: {item.original_difficulty_label}</StatusBadge>
                      )}
                      {item.difficulty_hint && (
                        <StatusBadge tone="amber">Diff: {item.difficulty_hint}</StatusBadge>
                      )}
                      {item.risk_level && item.risk_level !== "unknown" && (
                        <StatusBadge tone="red">Rischio: {item.risk_level}</StatusBadge>
                      )}
                      {item.split && item.split !== "unassigned" && (
                        <StatusBadge tone="purple">Split: {item.split}</StatusBadge>
                      )}
                    </div>
                  </div>
                  <p className="mt-1.5 font-medium text-[#1C1938]">{item.prompt}</p>
                  {item.test_code && (
                    <pre className="mt-2 overflow-x-auto rounded-lg bg-[#1A1730] p-2.5 font-mono text-[11.5px] text-[#D7D1F5]">
                      {item.test_code}
                    </pre>
                  )}
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
};
