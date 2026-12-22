import React from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { getAgentMeta } from "../../utils/agents";
import { RoleAvatar } from "./RoleAvatar";

interface DebateStartCardProps {
  runId: string;
  participants: string[];
}

export const DebateStartCard: React.FC<DebateStartCardProps> = ({ runId, participants }) => {
  const unique = Array.from(new Set(participants)).filter((id) =>
    ["coding_agent", "reviewer_a", "reviewer_b", "judge"].includes(id)
  );
  if (unique.length === 0) return null;

  return (
    <div className="flex items-start gap-3">
      <RoleAvatar actor="system" size="md" />
      <div className="min-w-0 flex-1 max-w-[680px]">
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
          <p className="text-[14px] font-medium text-[#201D3D]">
            Avvio dibattito tra <strong>{unique.length} agenti</strong>:
          </p>
          <Link
            to={`/debates/${runId}`}
            className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-[#6D4BE8] hover:text-[#5534CF]"
          >
            Apri pagina dibattito
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>

        {/* Griglia mini-card agenti fedele al mockup 01_chat_principale.webp */}
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          {unique.map((actorId) => {
            const meta = getAgentMeta(actorId);
            return (
              <div
                key={actorId}
                className="flex flex-col items-center justify-center gap-2 rounded-2xl border border-[#E8E4F8] bg-white px-3 py-3.5 text-center shadow-card"
              >
                <RoleAvatar actor={actorId} size="md" />
                <span className="text-[13px] font-semibold text-[#1A1835] leading-tight">
                  {meta.displayName}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
