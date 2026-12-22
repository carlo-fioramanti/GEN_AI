import React from "react";
import { BarChart2, Clock, Coins, FileDiff, Layers } from "lucide-react";
import type { SessionDerivedMetrics } from "../../hooks/useConversationStream";
import { formatDifficultyLabel, formatLatency, formatTokens } from "../../utils/format";
import { StatusBadge } from "../common/StatusBadge";

interface SessionStatsCardProps {
  session: SessionDerivedMetrics;
  onOpenPatch?: () => void;
}

export const SessionStatsCard: React.FC<SessionStatsCardProps> = ({ session, onOpenPatch }) => {
  const diffMeta = formatDifficultyLabel(session.difficulty);

  return (
    <section
      aria-label="Statistiche sessione"
      className="rounded-2xl border border-[#E9E4FA] bg-white p-4 shadow-card"
    >
      <div className="flex items-center gap-2.5 pb-3 border-b border-[#F2EFFB]">
        <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#F2EEFF] text-[#6D4BE8]">
          <Layers className="h-4 w-4" />
        </div>
        <h2 className="text-[15.5px] font-bold text-[#171630]">Sessione</h2>
      </div>

      <dl className="mt-3 space-y-3 text-[13.5px]">
        <div className="flex items-center justify-between gap-2">
          <dt className="flex items-center gap-2 text-[#5B577B]">
            <BarChart2 className="h-4 w-4 text-[#7D77A3]" />
            <span>Difficoltà</span>
          </dt>
          <dd>
            <StatusBadge tone={diffMeta.tone}>{diffMeta.label}</StatusBadge>
          </dd>
        </div>

        <div className="flex items-center justify-between gap-2">
          <dt className="flex items-center gap-2 text-[#5B577B]">
            <Coins className="h-4 w-4 text-[#7D77A3]" />
            <span>{session.tokensSource === "provider_reported" ? "Token" : "Token stimati"}</span>
          </dt>
          <dd className="font-semibold text-[#191734] tabular-nums text-[13px]">
            {formatTokens(session.tokens, session.tokensSource)}
          </dd>
        </div>

        <div className="flex items-center justify-between gap-2">
          <dt className="flex items-center gap-2 text-[#5B577B]">
            <Clock className="h-4 w-4 text-[#7D77A3]" />
            <span>Latenza</span>
          </dt>
          <dd className="font-semibold text-[#191734] tabular-nums text-[13px]">
            {formatLatency(session.latencyMs)}
          </dd>
        </div>

        <div className="flex items-center justify-between gap-2 pt-1 border-t border-[#F4F1FC]">
          <dt className="flex items-center gap-2 text-[#5B577B]">
            <FileDiff className="h-4 w-4 text-[#7D77A3]" />
            <span>Patch</span>
          </dt>
          <dd>
            {session.patchArtifactId && onOpenPatch ? (
              <button
                type="button"
                onClick={onOpenPatch}
                className="text-[12.5px] font-semibold text-[#6D4BE8] hover:underline"
              >
                {session.patchFilesCount} file → Apri diff
              </button>
            ) : (
              <span className="text-[12.5px] text-[#7D789E]">
                {session.patchStatus === "not_applicable"
                  ? "Non applicabile"
                  : session.patchStatus === "empty"
                  ? "Nessun diff"
                  : "—"}
              </span>
            )}
          </dd>
        </div>
      </dl>
    </section>
  );
};
