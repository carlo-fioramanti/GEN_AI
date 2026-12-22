import React, { useState } from "react";
import { ChevronDown, ChevronUp, FlaskConical, Terminal } from "lucide-react";
import { StatusBadge, type BadgeTone } from "../common/StatusBadge";

interface VerificationResultCardProps {
  status: string;
  command?: string | null;
  reason?: string | null;
  output?: string | null;
}

const STATUS_META: Record<string, { label: string; tone: BadgeTone }> = {
  passed: { label: "Test superati (sandbox)", tone: "green" },
  failed: { label: "Test falliti", tone: "red" },
  unavailable: { label: "Verifica non disponibile", tone: "amber" },
  infrastructure_error: { label: "Errore infrastrutturale", tone: "red" },
  cancelled: { label: "Verifica annullata", tone: "neutral" },
};

export const VerificationResultCard: React.FC<VerificationResultCardProps> = ({
  status,
  command,
  reason,
  output,
}) => {
  const [showLog, setShowLog] = useState(false);
  const meta = STATUS_META[status] || { label: status, tone: "neutral" };

  return (
    <div
      data-testid="verification-result-card"
      className="rounded-2xl border border-[#D4EFEA] bg-[#F4FCFA] p-4 shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#DFF6F2] text-[#0D9488]">
            <FlaskConical className="h-4 w-4" />
          </div>
          <div>
            <div className="text-[14px] font-bold text-[#143734]">Verifica tecnica isolata</div>
            {command && (
              <div className="mt-0.5 inline-flex items-center gap-1 font-mono text-[11px] text-[#356C66]">
                <Terminal className="h-3 w-3" />
                {command}
              </div>
            )}
          </div>
        </div>
        <StatusBadge tone={meta.tone}>{meta.label}</StatusBadge>
      </div>

      {reason && <p className="mt-2.5 text-[13px] text-[#28534F]">{reason}</p>}

      {output && output.trim().length > 0 && (
        <div className="mt-2.5">
          <button
            type="button"
            onClick={() => setShowLog((v) => !v)}
            className="inline-flex items-center gap-1 text-[12px] font-semibold text-[#0F766E] hover:underline"
          >
            {showLog ? "Nascondi log sanitizzato" : "Mostra log sanitizzato"}
            {showLog ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
          </button>
          {showLog && (
            <pre className="mt-2 max-h-56 overflow-auto rounded-xl bg-[#152826] p-3 font-mono text-[12px] text-[#D7F4EF]">
              {output}
            </pre>
          )}
        </div>
      )}
    </div>
  );
};
