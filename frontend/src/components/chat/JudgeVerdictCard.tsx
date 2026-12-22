import React from "react";
import { Check, Trophy } from "lucide-react";
import { formatVerdict } from "../../utils/format";
import { StatusBadge } from "../common/StatusBadge";

interface JudgeVerdictCardProps {
  verdict: string;
  summary: string;
  issues?: string[];
  suggestedAction?: string | null;
}

export const JudgeVerdictCard: React.FC<JudgeVerdictCardProps> = ({
  verdict,
  summary,
  issues = [],
  suggestedAction,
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
    </div>
  );
};
