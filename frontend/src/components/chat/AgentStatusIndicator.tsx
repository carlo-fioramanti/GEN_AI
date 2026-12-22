import React from "react";
import { Loader2 } from "lucide-react";
import { getAgentMeta } from "../../utils/agents";
import { RoleAvatar } from "./RoleAvatar";

interface AgentStatusIndicatorProps {
  activeActor: string | null;
  isRunning: boolean;
}

export const AgentStatusIndicator: React.FC<AgentStatusIndicatorProps> = ({
  activeActor,
  isRunning,
}) => {
  if (!isRunning) return null;
  const actor = activeActor || "system";
  const meta = getAgentMeta(actor);

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-3 self-start rounded-2xl border border-[#E5DFFA] bg-white px-4 py-2.5 shadow-card"
    >
      <RoleAvatar actor={actor} size="sm" />
      <div className="flex items-center gap-2 text-[13px] font-medium text-[#3A3560]">
        <Loader2 className="h-3.5 w-3.5 animate-spin text-[#6D4BE8]" />
        <span>
          <strong className="font-semibold text-[#171630]">{meta.displayName}</strong> sta
          elaborando...
        </span>
      </div>
    </div>
  );
};
