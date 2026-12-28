import React, { useEffect, useState } from "react";
import { AlertTriangle, Check, FolderGit2, Lock, Save, Settings, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import type { AppSettingsOut, DebateMode, HealthResponse } from "../types/api";

interface SettingsPageProps {
  health: HealthResponse | null;
}

export const SettingsPage: React.FC<SettingsPageProps> = ({ health }) => {
  const [settings, setSettings] = useState<AppSettingsOut | null>(null);
  const [defaultMode, setDefaultMode] = useState<DebateMode>("auto");
  const [maxRounds, setMaxRounds] = useState(2);
  const [compactEvents, setCompactEvents] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [resetSuccess, setResetSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .getSettings()
      .then((res) => {
        setSettings(res);
        setDefaultMode(res.default_debate_mode);
        setMaxRounds(res.max_debate_rounds);
        setCompactEvents(res.compact_technical_events);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Errore caricamento impostazioni."));
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateSettings({
        default_debate_mode: defaultMode,
        max_debate_rounds: maxRounds,
        compact_technical_events: compactEvents,
      });
      setSettings(updated);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore salvataggio preferenze.");
    } finally {
      setSaving(false);
    }
  };

  const handleResetDatabase = async () => {
    setResetting(true);
    setError(null);
    setResetSuccess(null);
    try {
      const res = await api.resetDatabase();
      const totalRemoved = Object.values(res.deleted).reduce((acc, v) => acc + v, 0);
      setResetSuccess(
        `Database locale ripulito (${res.deleted.runs || 0} run, ${res.deleted.experiments || 0} esperimenti, ${res.deleted.datasets || 0} dataset, ${res.deleted.conversations || 0} chat rimosse · totale ${totalRemoved} record).`
      );
      setConfirmReset(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore durante il reset del database locale.");
    } finally {
      setResetting(false);
    }
  };

  return (
    <AppShell
      health={health}
      title="Impostazioni"
      subtitle="Provider LLM, limiti di budget/sicurezza, preferenze UX e repository locali autorizzati."
      titleIcon={<Settings className="h-6 w-6" />}
    >
      <div className="mx-auto max-w-[1200px] space-y-6 p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} />}

        {settings && (
          <>
            <div className="grid gap-6 lg:grid-cols-2">
              {/* Stato provider e sicurezza backend-only */}
              <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-[16px] font-bold text-[#171630]">Provider LLM e sicurezza</h2>
                  <StatusBadge tone={settings.is_demo_mode ? "purple" : "green"}>
                    {settings.is_demo_mode ? "MockProvider (offline)" : settings.effective_provider}
                  </StatusBadge>
                </div>

                <dl className="space-y-2.5 text-[13.5px]">
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">Modello attivo</dt>
                    <dd className="font-mono font-semibold text-[#171630]">{settings.model}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">Host endpoint LLM</dt>
                    <dd className="font-mono text-[#3F3A60]">{settings.llm_base_url_host}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">API key server-side (.env)</dt>
                    <dd>
                      <StatusBadge tone={settings.has_api_key_configured ? "green" : "neutral"}>
                        {settings.has_api_key_configured ? "Configurata sul server" : "Non impostata"}
                      </StatusBadge>
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">Limite token / run</dt>
                    <dd className="font-semibold tabular-nums">
                      {settings.max_run_tokens.toLocaleString("it-IT")}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">Budget costo max / run</dt>
                    <dd className="font-semibold tabular-nums">
                      ${settings.max_run_cost_usd.toFixed(2)}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">Timeout max / run</dt>
                    <dd className="font-semibold tabular-nums">{settings.max_run_duration_seconds} s</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">Listino prezzi (.env)</dt>
                    <dd className="text-right">
                      {settings.custom_pricing_configured ? (
                        <StatusBadge tone="green">
                          ${settings.llm_price_input_per_1m}/1M in · ${settings.llm_price_output_per_1m}/1M out
                        </StatusBadge>
                      ) : (
                        <StatusBadge tone="neutral">Default OpenAI / N/D</StatusBadge>
                      )}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-[#69648B]">Verifica sandbox isolata</dt>
                    <dd className="flex items-center gap-1.5">
                      <StatusBadge tone={settings.enable_sandbox_verification ? "green" : "amber"}>
                        {settings.enable_sandbox_verification ? "Abilitata" : "Disabilitata"}
                      </StatusBadge>
                      <StatusBadge tone="purple">
                        {settings.sandbox_execution_mode === "docker"
                          ? `Docker (${settings.sandbox_docker_image})`
                          : "Temp dir locale"}
                      </StatusBadge>
                    </dd>
                  </div>
                </dl>

                <div className="flex items-start gap-2 rounded-xl border border-[#ECE8FA] bg-[#FAF9FF] p-3 text-[12px] text-[#5B567E]">
                  <Lock className="mt-0.5 h-4 w-4 shrink-0 text-[#6D4BE8]" />
                  <span>
                    Per attivare un provider LLM reale imposta <code>LLM_PROVIDER=openai_compatible</code> e{" "}
                    <code>LLM_API_KEY</code> nel file <code>.env</code> del backend. Le credenziali non
                    vengono mai inviate né salvate nel browser.
                  </span>
                </div>
              </section>

              {/* Preferenze applicative salvabili */}
              <form
                onSubmit={(e) => void handleSave(e)}
                className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card space-y-4"
              >
                <h2 className="text-[16px] font-bold text-[#171630]">Preferenze operative</h2>

                <label className="block">
                  <span className="text-[12.5px] font-semibold text-[#565178]">
                    Modalità dibattito predefinita per nuove chat
                  </span>
                  <select
                    value={defaultMode}
                    onChange={(e) => setDefaultMode(e.target.value as DebateMode)}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  >
                    <option value="auto">Auto (Router adattivo)</option>
                    <option value="always">Sempre (Dibattito + Judge)</option>
                    <option value="never">Mai (Risposta diretta)</option>
                  </select>
                </label>

                <label className="block">
                  <span className="text-[12.5px] font-semibold text-[#565178]">
                    Round massimi di dibattito (tetto server: {settings.server_max_debate_rounds})
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={settings.server_max_debate_rounds}
                    value={maxRounds}
                    onChange={(e) => setMaxRounds(Number(e.target.value))}
                    className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  />
                </label>

                <label className="flex items-center gap-2.5 rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3 text-[13px] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={compactEvents}
                    onChange={(e) => setCompactEvents(e.target.checked)}
                    className="h-4 w-4 accent-[#6D4BE8]"
                  />
                  <span>Comprimi gli eventi tecnici nella timeline della chat</span>
                </label>

                <div className="flex items-center gap-3 pt-1">
                  <button
                    type="submit"
                    disabled={saving}
                    className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2 text-[13px] font-semibold text-white hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50"
                  >
                    <Save className="h-4 w-4" />
                    {saving ? "Salvataggio..." : "Salva preferenze"}
                  </button>
                  {saved && (
                    <span className="inline-flex items-center gap-1 text-[13px] font-semibold text-[#15803D]">
                      <Check className="h-4 w-4" /> Preferenze salvate
                    </span>
                  )}
                </div>
              </form>
            </div>

            {/* Repository autorizzati nell'allowlist */}
            <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
              <div className="flex items-center gap-2.5">
                <FolderGit2 className="h-5 w-5 text-[#6D4BE8]" />
                <h2 className="text-[16px] font-bold text-[#171630]">
                  Repository autorizzati ({settings.projects.length})
                </h2>
              </div>
              <p className="mt-1 text-[12.5px] text-[#6E698F]">
                Solo le cartelle presenti dentro <code>ALLOWED_REPOS_ROOT</code> sono accessibili in
                sola lettura; i file <code>.env</code>, le chiavi e i binari sono bloccati.
              </p>

              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                {settings.projects.map((p) => (
                  <div
                    key={p.id}
                    className="rounded-2xl border border-[#EFEBFB] bg-[#FAF9FF] p-4 flex items-start justify-between gap-3"
                  >
                    <div>
                      <div className="font-bold text-[14.5px] text-[#171630]">{p.name}</div>
                      <p className="mt-1 text-[12.5px] text-[#66618A]">{p.description}</p>
                      <div className="mt-2 flex items-center gap-2 text-[11.5px]">
                        <StatusBadge tone="purple">{p.files_count} file leggibili</StatusBadge>
                        {p.has_tests && <StatusBadge tone="green">Suite test presente</StatusBadge>}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </section>
            {/* Gestione dati demo / Reset database locale */}
            <section className="rounded-2xl border border-[#F3D2D2] bg-white p-5 shadow-card space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-start gap-2.5">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#FEECEC] text-[#C62828]">
                    <Trash2 className="h-4 w-4" />
                  </div>
                  <div>
                    <h2 className="text-[16px] font-bold text-[#171630]">
                      Gestione dati locali e demo
                    </h2>
                    <p className="mt-0.5 text-[12.5px] text-[#6E698F]">
                      Ripulisce chat, run, esperimenti, eventi, patch e dataset dal database SQLite
                      locale. Mantiene intatte le preferenze, la policy del Router e i repository autorizzati.
                    </p>
                  </div>
                </div>

                {!confirmReset ? (
                  <button
                    type="button"
                    onClick={() => {
                      setConfirmReset(true);
                      setResetSuccess(null);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-[#F5B8B8] bg-[#FFF5F5] px-3.5 py-2 text-[12.5px] font-semibold text-[#B91C1C] hover:bg-[#FEE8E8] transition"
                  >
                    <Trash2 className="h-4 w-4" />
                    Reset database locale
                  </button>
                ) : (
                  <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[#F5B8B8] bg-[#FFF5F5] px-3 py-2">
                    <span className="inline-flex items-center gap-1.5 text-[12.5px] font-semibold text-[#991B1B]">
                      <AlertTriangle className="h-4 w-4" />
                      Confermi la cancellazione dei dati locali?
                    </span>
                    <button
                      type="button"
                      disabled={resetting}
                      onClick={() => void handleResetDatabase()}
                      className="rounded-lg bg-[#DC2626] px-3 py-1 text-[12px] font-semibold text-white hover:bg-[#B91C1C] disabled:opacity-50 transition"
                    >
                      {resetting ? "Pulizia..." : "Conferma reset"}
                    </button>
                    <button
                      type="button"
                      disabled={resetting}
                      onClick={() => setConfirmReset(false)}
                      className="rounded-lg border border-[#E4DFF8] bg-white px-2.5 py-1 text-[12px] font-semibold text-[#4B466E] hover:bg-[#FAF9FF]"
                    >
                      Annulla
                    </button>
                  </div>
                )}
              </div>

              {resetSuccess && (
                <div className="flex items-center gap-2 rounded-xl border border-[#C6EBD5] bg-[#F2FBF6] px-3.5 py-2.5 text-[12.5px] font-medium text-[#156C3D]">
                  <Check className="h-4 w-4 shrink-0" />
                  <span>{resetSuccess}</span>
                </div>
              )}
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
};
