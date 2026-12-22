import React, { useState } from "react";
import { Link } from "react-router-dom";
import { BarChart2, ChevronDown, ChevronUp, ExternalLink, Share2 } from "lucide-react";
import { formatDifficultyLabel, formatStrategyLabel, formatTime } from "../../utils/format";
import { StatusBadge } from "../common/StatusBadge";
import { RoleAvatar } from "./RoleAvatar";

interface RoutingDecisionCardProps {
  runId: string;
  timestamp: string;
  difficulty: string | null;
  difficultyReason?: string | null;
  strategy: string;
  reason: string;
  patchStatus?: string | null;
  filesChanged?: number;
  userOverride?: string;
}

export const RoutingDecisionCard: React.FC<RoutingDecisionCardProps> = ({
  runId,
  timestamp,
  difficulty,
  difficultyReason,
  strategy,
  reason,
  patchStatus,
  filesChanged = 0,
  userOverride,
}) => {
  const [expanded, setExpanded] = useState(false);
  const diffMeta = formatDifficultyLabel(difficulty);
  const stratMeta = formatStrategyLabel(strategy);

  return (
    <div className="flex items-start gap-3">
      <RoleAvatar actor="system" size="md" />
      <div className="min-w-0 flex-1 max-w-[680px]">
        <div className="mb-1.5 flex items-center gap-2 text-[13px]">
          <span className="font-bold text-[#171630]">Sistema</span>
          <span className="text-[12px] text-[#837FA3]">{formatTime(timestamp)}</span>
        </div>

        {/* Card a due riquadri affiancati fedele al mockup 01_chat_principale.webp */}
        <div className="rounded-2xl border border-[#E4DFFA] bg-gradient-to-br from-white to-[#FBF9FF] p-4 shadow-card">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 sm:divide-x sm:divide-[#EAE5FA]">
            {/* Analisi task */}
            <div className="flex items-center gap-3.5">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#F1ECFF] text-[#6D4BE8]">
                <BarChart2 className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <div className="text-[13px] font-semibold text-[#1D1B38]">Analisi task</div>
                <div className="mt-1.5">
                  <StatusBadge tone={diffMeta.tone}>{diffMeta.label}</StatusBadge>
                </div>
              </div>
            </div>

            {/* Decisione router */}
            <div className="flex items-center gap-3.5 sm:pl-4">
              <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#F1ECFF] text-[#6D4BE8]">
                <Share2 className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <div className="text-[13px] font-semibold text-[#1D1B38]">Decisione router</div>
                <div className="mt-1.5">
                  <StatusBadge tone={stratMeta.tone}>{stratMeta.label}</StatusBadge>
                </div>
              </div>
            </div>
          </div>

          {/* Motivazione sintetica e azioni */}
          <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 border-t border-[#EFEBFB] pt-3">
            <p className="text-[12.5px] leading-snug text-[#545075]">{reason}</p>

            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setExpanded((v) => !v)}
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[12px] font-semibold text-[#5E3EE0] hover:bg-[#F1ECFF] transition"
              >
                {expanded ? "Nascondi" : "Dettagli"}
                {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
              </button>

              {strategy !== "direct" && (
                <Link
                  to={`/debates/${runId}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-[#DCD2FD] bg-[#F5F1FF] px-2.5 py-1 text-[12px] font-semibold text-[#5B3CE0] hover:bg-[#EAE3FF] transition"
                >
                  Apri dettagli
                  <ExternalLink className="h-3 w-3" />
                </Link>
              )}
            </div>
          </div>

          {expanded && (
            <div className="mt-3 rounded-xl border border-[#ECE8FA] bg-[#FAF9FF] p-3 text-[12px] text-[#4C486D] space-y-1.5">
              {difficultyReason && (
                <div>
                  <span className="font-semibold text-[#232042]">Difficulty Estimator:</span>{" "}
                  {difficultyReason}
                </div>
              )}
              <div>
                <span className="font-semibold text-[#232042]">Patch Analyzer:</span>{" "}
                {patchStatus === "not_applicable"
                  ? "Non applicabile (richiesta senza repository)"
                  : patchStatus === "empty"
                  ? "Nessuna modifica prodotta"
                  : patchStatus === "malformed"
                  ? "Diff malformato rilevato (percorso conservativo)"
                  : `${filesChanged} file modificati analizzati`}
              </div>
              {userOverride && (
                <div>
                  <span className="font-semibold text-[#232042]">Modalità utente:</span>{" "}
                  <code className="rounded bg-[#EFEAFF] px-1.5 py-0.5 font-mono text-[11px] text-[#5B3CE0]">
                    {userOverride}
                  </code>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
