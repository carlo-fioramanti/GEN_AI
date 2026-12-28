import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, ExternalLink, Save, Share2 } from "lucide-react";
import { api } from "../api/client";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import type { HealthResponse, RouterConfigResponse, RouterPolicyConfig } from "../types/api";
import { formatDateTime, formatDifficultyLabel, formatStrategyLabel } from "../utils/format";

interface RouterPageProps {
  health: HealthResponse | null;
}

export const RouterPage: React.FC<RouterPageProps> = ({ health }) => {
  const [data, setData] = useState<RouterConfigResponse | null>(null);
  const [policy, setPolicy] = useState<RouterPolicyConfig | null>(null);
  const [patternsText, setPatternsText] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedNotice, setSavedNotice] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadConfig = useCallback(async () => {
    setError(null);
    try {
      const res = await api.getRouterConfig();
      setData(res);
      setPolicy(res.policy);
      setPatternsText(res.policy.sensitive_path_patterns.join(", "));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore caricamento configurazione router.");
    }
  }, []);

  useEffect(() => {
    void loadConfig();
  }, [loadConfig]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!policy) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateRouterConfig({
        ...policy,
        sensitive_path_patterns: patternsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      setPolicy(updated);
      setSavedNotice(true);
      setTimeout(() => setSavedNotice(false), 2000);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Errore salvataggio soglie router.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <AppShell
      health={health}
      title="Router deterministico"
      subtitle="Policy trasparente basata su difficoltà stimata, feature statiche della patch e override utente."
      titleIcon={<Share2 className="h-6 w-6" />}
    >
      <div className="mx-auto max-w-[1360px] space-y-6 p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} onRetry={() => void loadConfig()} />}

        {policy && (
          <form
            onSubmit={(e) => void handleSave(e)}
            className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-[16px] font-bold text-[#171630]">Soglie e regole della policy</h2>
                <p className="text-[12.5px] text-[#6E698F]">
                  Nessun modello ML nascosto: tutte le regole sono deterministiche e persistite su
                  SQLite.
                </p>
              </div>
              <StatusBadge tone={data?.sandbox_verification_enabled ? "green" : "amber"}>
                {data?.sandbox_verification_enabled
                  ? "Verifica sandbox abilitata"
                  : "Verifica sandbox disabilitata (fallback trasparente)"}
              </StatusBadge>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <label className="block">
                <span className="text-[12px] font-semibold text-[#565178]">
                  Soglia diff ampio (linee modificate)
                </span>
                <input
                  type="number"
                  min={5}
                  max={2000}
                  value={policy.large_diff_lines_threshold}
                  onChange={(e) =>
                    setPolicy({ ...policy, large_diff_lines_threshold: Number(e.target.value) })
                  }
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                />
              </label>

              <label className="block">
                <span className="text-[12px] font-semibold text-[#565178]">
                  Soglia multi-file (numero file)
                </span>
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={policy.many_files_threshold}
                  onChange={(e) =>
                    setPolicy({ ...policy, many_files_threshold: Number(e.target.value) })
                  }
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 text-[13.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                />
              </label>

              <label className="block sm:col-span-2 lg:col-span-1">
                <span className="text-[12px] font-semibold text-[#565178]">
                  Pattern path sensibili (separati da virgola)
                </span>
                <input
                  type="text"
                  value={patternsText}
                  onChange={(e) => setPatternsText(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-[#E4DFF8] bg-[#FAF9FF] px-3 py-2 font-mono text-[12.5px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                />
              </label>
            </div>

            <div className="grid gap-3 sm:grid-cols-3 pt-2">
              <label className="flex items-center gap-2.5 rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3 text-[13px] cursor-pointer">
                <input
                  type="checkbox"
                  checked={policy.escalate_unknown_difficulty}
                  onChange={(e) =>
                    setPolicy({ ...policy, escalate_unknown_difficulty: e.target.checked })
                  }
                  className="h-4 w-4 accent-[#6D4BE8]"
                />
                <span>Escalation conservativa se difficoltà sconosciuta</span>
              </label>

              <label className="flex items-center gap-2.5 rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3 text-[13px] cursor-pointer">
                <input
                  type="checkbox"
                  checked={policy.escalate_missing_tests_on_medium}
                  onChange={(e) =>
                    setPolicy({ ...policy, escalate_missing_tests_on_medium: e.target.checked })
                  }
                  className="h-4 w-4 accent-[#6D4BE8]"
                />
                <span>Segnala assenza di test su difficoltà media</span>
              </label>

              <label className="flex items-center gap-2.5 rounded-xl border border-[#EFEBFB] bg-[#FAF9FF] p-3 text-[13px] cursor-pointer">
                <input
                  type="checkbox"
                  checked={policy.enable_second_debate_round}
                  onChange={(e) =>
                    setPolicy({ ...policy, enable_second_debate_round: e.target.checked })
                  }
                  className="h-4 w-4 accent-[#6D4BE8]"
                />
                <span>Abilita Round 2 di convergenza</span>
              </label>
            </div>

            <div className="flex items-center gap-3 pt-1">
              <button
                type="submit"
                disabled={saving}
                className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2 text-[13px] font-semibold text-white hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50"
              >
                <Save className="h-4 w-4" />
                {saving ? "Salvataggio..." : "Salva configurazione"}
              </button>
              {savedNotice && (
                <span className="inline-flex items-center gap-1 text-[13px] font-semibold text-[#15803D]">
                  <Check className="h-4 w-4" /> Policy salvata
                </span>
              )}
            </div>
          </form>
        )}

        {/* Log decisioni recenti */}
        <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
          <h2 className="text-[16px] font-bold text-[#171630]">
            Log decisioni recenti ({data?.recent_decisions.length ?? 0})
          </h2>

          {!data || data.recent_decisions.length === 0 ? (
            <p className="mt-3 text-[13.5px] text-[#78739A]">
              Nessuna decisione registrata. Avvia una richiesta in Chat per vedere i segnali valutati
              dal Router.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-[13px]">
                <thead>
                  <tr className="border-b border-[#EFEBFB] text-[12px] font-semibold text-[#7A759C]">
                    <th className="py-2.5 pr-3">Quando</th>
                    <th className="py-2.5 pr-3">Origine</th>
                    <th className="py-2.5 pr-3">Richiesta</th>
                    <th className="py-2.5 pr-3">Difficoltà</th>
                    <th className="py-2.5 pr-3">Politica</th>
                    <th className="py-2.5 pr-3">Eseguita</th>
                    <th className="py-2.5 pr-3">Motivazione</th>
                    <th className="py-2.5">Link</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#F4F1FC]">
                  {data.recent_decisions.map((dec) => {
                    const diff = formatDifficultyLabel(dec.issue_difficulty);
                    const strat = formatStrategyLabel(dec.strategy);
                    const cfgStrat = formatStrategyLabel(dec.configured_strategy);
                    return (
                      <tr key={dec.run_id} className="hover:bg-[#FAF9FF]">
                        <td className="py-3 pr-3 whitespace-nowrap text-[#6E698F]">
                          {formatDateTime(dec.timestamp)}
                        </td>
                        <td className="py-3 pr-3">
                          <StatusBadge tone={dec.experiment_id ? "purple" : "neutral"}>
                            {dec.experiment_id ? "Esperimento" : "Chat"}
                          </StatusBadge>
                        </td>
                        <td className="py-3 pr-3 font-medium text-[#1C1938] max-w-[200px] truncate">
                          {dec.task_prompt}
                        </td>
                        <td className="py-3 pr-3">
                          <StatusBadge tone={diff.tone}>{diff.label}</StatusBadge>
                        </td>
                        <td className="py-3 pr-3">
                          <StatusBadge tone={cfgStrat.tone}>{cfgStrat.shortLabel}</StatusBadge>
                        </td>
                        <td className="py-3 pr-3">
                          <div className="flex flex-wrap items-center gap-1">
                            <StatusBadge tone={strat.tone}>{strat.shortLabel}</StatusBadge>
                            {dec.fallback_reason && (
                              <StatusBadge tone="amber">Fallback</StatusBadge>
                            )}
                          </div>
                        </td>
                        <td className="py-3 pr-3 text-[#4F4A70] max-w-[300px]">{dec.reason}</td>
                        <td className="py-3">
                          <Link
                            to={`/debates/${dec.run_id}`}
                            className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#6D4BE8] hover:underline"
                          >
                            Apri
                            <ExternalLink className="h-3.5 w-3.5" />
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </AppShell>
  );
};
