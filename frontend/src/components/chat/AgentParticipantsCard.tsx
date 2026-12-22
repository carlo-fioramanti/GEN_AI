import React from "react";
import { Users } from "lucide-react";
import type { AgentRuntimeState } from "../../hooks/useConversationStream";
import { DEBATE_CORE_AGENT_IDS, getAgentMeta } from "../../utils/agents";
import { RoleAvatar } from "./RoleAvatar";

interface AgentParticipantsCardProps {
  agentStates: Record<string, AgentRuntimeState>;
  title?: string;
  onlyIds?: string[];
}

const STATUS_LABELS: Record<
  AgentRuntimeState["status"],
  { label: string; dotClass: string; textClass: string }
> = {
  running: {
    label: "In corso",
    dotClass: "bg-[#6D4BE8] animate-pulse-dot",
    textClass: "text-[#5B3CE0] font-semibold",
  },
  completed: {
    label: "Concluso",
    dotClass: "bg-[#22C55E]",
    textClass: "text-[#15803D] font-medium",
  },
  idle: {
    label: "In attesa",
    dotClass: "bg-[#CBD5E1]",
    textClass: "text-[#7A769B]",
  },
  not_involved: {
    label: "Non coinvolto",
    dotClass: "bg-[#E2E0F0]",
    textClass: "text-[#9995B8]",
  },
  error: {
    label: "Errore",
    dotClass: "bg-[#EF4444]",
    textClass: "text-[#C62828] font-semibold",
  },
};

export const AgentParticipantsCard: React.FC<AgentParticipantsCardProps> = ({
  agentStates,
  title = "Agenti",
  onlyIds,
}) => {
  const ids = onlyIds && onlyIds.length > 0 ? onlyIds : [...DEBATE_CORE_AGENT_IDS];

  return (
    <section
      aria-label={title}
      className="rounded-2xl border border-[#E9E4FA] bg-white p-4 shadow-card"
    >
      <div className="flex items-center gap-2.5 pb-3 border-b border-[#F2EFFB]">
        <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#F2EEFF] text-[#6D4BE8]">
          <Users className="h-4 w-4" />
        </div>
        <h2 className="text-[15.5px] font-bold text-[#171630]">{title}</h2>
      </div>

      <ul className="mt-3 space-y-2.5">
        {ids.map((id) => {
          const meta = getAgentMeta(id);
          const runtime = agentStates[id]?.status || "idle";
          const st = STATUS_LABELS[runtime];

          return (
            <li key={id} className="flex items-center justify-between gap-2.5">
              <div className="flex items-center gap-2.5 min-w-0">
                <RoleAvatar actor={id} size="sm" />
                <span className="truncate text-[13.5px] font-semibold text-[#1B1836]">
                  {meta.displayName}
                </span>
              </div>
              <span className={`inline-flex shrink-0 items-center gap-1.5 text-[12px] ${st.textClass}`}>
                <span className={`h-2 w-2 rounded-full ${st.dotClass}`} />
                {st.label}
              </span>
            </li>
          );
        })}
      </ul>
    </section>
  );
};
