import React from "react";
import { Check, RefreshCw, Trophy, Wrench } from "lucide-react";
import { formatVerdict } from "../../utils/format";
import { StatusBadge } from "../common/StatusBadge";

interface JudgeVerdictCardProps {
  verdict: string;
  summary: string;
  issues?: string[];
  suggestedAction?: string | null;
  onRequestRefinement?: () => void;
  refining?: boolean;
  hasRefinement?: boolean;
}

export const JudgeVerdictCard: React.FC<JudgeVerdictCardProps> = ({
  verdict,
  summary,
  issues = [],
  suggestedAction,
  onRequestRefinement,
  refining = false,
  hasRefinement = false,
}) => {
  const verdictMeta = formatVerdict(verdict);

  return (
    <div
      data-testid="judge-verdict-card"
      className="rounded-2xl border border-[#D8CEFA] bg-gradient-to-r from-[#F5F1FF] to-[#F9F7FF] p-4 sm:p-5 shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#EAE2FF] text-[#5F3EE0]">
            <Trophy className="h-5 w-5" />
          </div>
          <h3 className="text-[16px] font-bold text-[#191734]">Decisione del giudice</h3>
        </div>

        <StatusBadge
          tone={verdictMeta.tone}
          icon={verdict === "approved" ? <Check className="h-3.5 w-3.5" /> : undefined}
        >
          {verdictMeta.label}
        </StatusBadge>
      </div>

      <p className="mt-3 text-[14px] leading-relaxed text-[#29254A]">
        <strong className="text-[#5B3CE0]">Valutazione:</strong> {summary}
      </p>

      {issues.length > 0 && (
        <ul className="mt-2.5 list-disc space-y-1 pl-5 text-[13px] text-[#4A456B]">
          {issues.map((issue, idx) => (
            <li key={idx}>{issue}</li>
          ))}
        </ul>
      )}

      {suggestedAction && (
        <div className="mt-3 rounded-xl border border-[#E4DDFB] bg-white/80 px-3.5 py-2 text-[12.5px] text-[#3F3A60]">
          <span className="font-semibold text-[#5635CE]">Azione consigliata:</span>{" "}
          {suggestedAction}
        </div>
      )}

      {verdict === "changes_requested" && onRequestRefinement && (
        <div className="mt-3.5 flex flex-wrap items-center gap-2.5 pt-2.5 border-t border-[#E6DFFA]">
          <button
            type="button"
            disabled={refining}
            onClick={onRequestRefinement}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-3.5 py-2 text-[12.5px] font-semibold text-white shadow-[0_3px_10px_rgba(109,75,232,0.28)] hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-50 transition"
          >
            {refining ? (
              <RefreshCw className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Wrench className="h-3.5 w-3.5" />
            )}
            {refining
              ? "Generazione revisione v2 in corso..."
              : "Chiedi ad Agente Code di correggere la proposta secondo il Judge"}
          </button>
          {hasRefinement && (
            <StatusBadge tone="green" icon={<Check className="h-3.5 w-3.5" />}>
              Revisione v2 disponibile
            </StatusBadge>
          )}
        </div>
      )}
    </div>
  );
};
