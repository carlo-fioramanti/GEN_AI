import React, { useState } from "react";
import { Check, Copy, Download, FileCode2, ShieldAlert, X } from "lucide-react";
import { apiUrl } from "../../api/client";
import type { PatchArtifactOut } from "../../types/api";
import { StatusBadge } from "../common/StatusBadge";

interface PatchDiffPanelProps {
  patch: PatchArtifactOut | null;
  loading: boolean;
  open: boolean;
  onClose: () => void;
}

export const PatchDiffPanel: React.FC<PatchDiffPanelProps> = ({
  patch,
  loading,
  open,
  onClose,
}) => {
  const [copied, setCopied] = useState(false);

  if (!open) return null;

  const handleCopy = async () => {
    if (!patch?.diff) return;
    try {
      await navigator.clipboard.writeText(patch.diff);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore
    }
  };

  const diffLines = (patch?.diff || "").split("\n");

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Visualizzatore patch diff">
      <div className="fixed inset-0 bg-[#171630]/30 backdrop-blur-[2px]" onClick={onClose} />

      <div className="relative z-10 flex h-full w-full max-w-2xl flex-col bg-white shadow-2xl border-l border-[#E6E1F8]">
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-[#ECE8F8] px-5 py-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <FileCode2 className="h-5 w-5 text-[#6D4BE8]" />
              <h2 className="text-[17px] font-bold text-[#171630]">Patch proposta (Unified Diff)</h2>
            </div>
            {patch && patch.status === "proposed" && (
              <div className="mt-1 flex flex-wrap items-center gap-2 text-[12px] text-[#666287]">
                <span>{patch.files.length} file modificati</span>
                <span className="font-mono font-semibold text-[#15803D]">+{patch.lines_added}</span>
                <span className="font-mono font-semibold text-[#C62828]">-{patch.lines_removed}</span>
                <StatusBadge tone="purple">Workspace isolato</StatusBadge>
              </div>
            )}
          </div>

          <div className="flex items-center gap-2">
            {patch && patch.diff && (
              <>
                <button
                  type="button"
                  onClick={handleCopy}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#DFD8FA] bg-[#F7F5FF] px-3 py-1.5 text-[12px] font-semibold text-[#5838D4] hover:bg-[#EEE8FF] transition"
                >
                  {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  {copied ? "Copiato" : "Copia diff"}
                </button>
                <a
                  href={apiUrl(`/api/runs/${patch.run_id}/patch?format=raw`)}
                  download={`${patch.run_id}.diff`}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[#6D4BE8] px-3 py-1.5 text-[12px] font-semibold text-white hover:bg-[#5938D4] transition"
                >
                  <Download className="h-3.5 w-3.5" />
                  Esporta .diff
                </a>
              </>
            )}
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl p-2 text-[#646083] hover:bg-[#F3F0FF]"
              aria-label="Chiudi pannello diff"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Avviso di sicurezza */}
        <div className="flex items-center gap-2 border-b border-[#F2E6C8] bg-[#FFFBF0] px-5 py-2.5 text-[12px] text-[#8B5A12]">
          <ShieldAlert className="h-4 w-4 shrink-0 text-[#D97706]" />
          <span>
            La patch è un artefatto generato in una copia temporanea isolata: <strong>nessun file</strong>{" "}
            del repository originale è stato modificato automaticamente.
          </span>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {loading && (
            <div className="py-12 text-center text-[14px] text-[#6E6A8F]">
              Caricamento diff in corso...
            </div>
          )}

          {!loading && (!patch || !patch.diff) && (
            <div className="rounded-2xl border border-[#ECE8F8] bg-[#FAFAFE] p-6 text-center">
              <p className="text-[14px] font-semibold text-[#232042]">
                Nessun diff disponibile per questa esecuzione
              </p>
              <p className="mt-1 text-[13px] text-[#6E6A8F]">
                {patch?.status === "not_applicable"
                  ? "La richiesta è stata eseguita senza un repository selezionato (Patch Analyzer non applicabile)."
                  : "Agente Code non ha prodotto modifiche su file del repository."}
              </p>
            </div>
          )}

          {!loading && patch && patch.diff && (
            <>
              {/* Lista file toccati */}
              <div className="rounded-2xl border border-[#E9E4FA] bg-[#FAF9FF] p-3.5">
                <div className="text-[11.5px] font-bold uppercase tracking-wider text-[#746F96]">
                  File coinvolti ({patch.files.length})
                </div>
                <div className="mt-2 space-y-1.5">
                  {patch.files.map((f) => (
                    <div
                      key={f.path}
                      className="flex items-center justify-between rounded-xl bg-white px-3 py-2 text-[13px] border border-[#EFEBFB]"
                    >
                      <span className="font-mono text-[#1F1C3C] truncate">{f.path}</span>
                      <div className="flex items-center gap-2 shrink-0 text-[12px] font-mono">
                        <span className="rounded bg-[#F2EEFF] px-1.5 py-0.5 text-[11px] text-[#5D3CE0]">
                          {f.status}
                        </span>
                        <span className="text-[#15803D]">+{f.lines_added}</span>
                        <span className="text-[#C62828]">-{f.lines_removed}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Unified diff colorato per riga */}
              <div className="overflow-hidden rounded-2xl border border-[#E4DFF8] bg-[#161329]">
                <div className="overflow-x-auto p-3 font-mono text-[12px] leading-[1.6]">
                  {diffLines.map((line, i) => {
                    let rowClass = "text-[#D9D5F2]";
                    if (line.startsWith("+++") || line.startsWith("---")) {
                      rowClass = "text-[#A78BFA] font-semibold";
                    } else if (line.startsWith("@@")) {
                      rowClass = "bg-[#2C2454] text-[#C4B5FD] px-2 -mx-2 rounded";
                    } else if (line.startsWith("+")) {
                      rowClass = "bg-[#113A2A] text-[#86EFAC] px-2 -mx-2";
                    } else if (line.startsWith("-")) {
                      rowClass = "bg-[#3F1622] text-[#FCA5A5] px-2 -mx-2";
                    }
                    return (
                      <div key={i} className={`whitespace-pre ${rowClass}`}>
                        {line || " "}
                      </div>
                    );
                  })}
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
