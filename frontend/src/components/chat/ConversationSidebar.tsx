import React from "react";
import { FolderGit2, MessageSquarePlus, Trash2, X } from "lucide-react";
import type { ConversationOut } from "../../types/api";
import { formatStrategyLabel } from "../../utils/format";

interface ConversationSidebarProps {
  conversations: ConversationOut[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNewChat: () => void;
  onDelete: (id: string) => void;
  onClose?: () => void;
}

export const ConversationSidebar: React.FC<ConversationSidebarProps> = ({
  conversations,
  activeId,
  onSelect,
  onNewChat,
  onDelete,
  onClose,
}) => {
  return (
    <div className="flex h-full min-h-0 flex-col bg-[#FAF9FF] p-3.5">
      <div className="mb-3 flex items-center justify-between gap-2 border-b border-[#ECE8F8] pb-3">
        <span className="text-[12px] font-bold uppercase tracking-wider text-[#5B5580]">
          Storico chat ({conversations.length})
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onNewChat}
            className="inline-flex items-center gap-1 rounded-lg bg-[#6D4BE8] px-2.5 py-1 text-[11.5px] font-semibold text-white hover:bg-[#5938D4] transition"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" />
            Nuova
          </button>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1 text-[#7D789F] hover:bg-[#EAE4FF] hover:text-[#171630] transition"
              aria-label="Chiudi storico conversazioni"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto space-y-1.5 pr-0.5">
        {conversations.length === 0 && (
          <p className="px-2 py-3 text-[12px] text-[#837EA3]">
            Nessuna chat salvata. Avvia una nuova conversazione.
          </p>
        )}
        {conversations.map((conv) => {
          const isActive = conv.id === activeId;
          const strat = conv.last_strategy ? formatStrategyLabel(conv.last_strategy) : null;
          return (
            <div
              key={conv.id}
              className={`group flex items-center justify-between gap-1 rounded-xl px-2.5 py-2 transition cursor-pointer ${
                isActive
                  ? "bg-white text-[#1A1835] shadow-card border border-[#DDD5FB]"
                  : "text-[#49456B] hover:bg-white/80 border border-transparent"
              }`}
              onClick={() => onSelect(conv.id)}
            >
              <div className="min-w-0 flex-1">
                <div className="truncate text-[13px] font-semibold">{conv.title}</div>
                <div className="mt-0.5 flex items-center gap-1.5 text-[11px] text-[#7D789F]">
                  {conv.project_name && (
                    <span className="inline-flex items-center gap-0.5 truncate">
                      <FolderGit2 className="h-3 w-3 shrink-0 text-[#6D4BE8]" />
                      {conv.project_name}
                    </span>
                  )}
                  {strat && <span>· {strat.shortLabel}</span>}
                </div>
              </div>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onDelete(conv.id);
                }}
                className="rounded-lg p-1 text-[#9994B8] opacity-0 hover:bg-[#FEECEC] hover:text-[#C62828] group-hover:opacity-100 focus:opacity-100 transition"
                aria-label={`Elimina conversazione ${conv.title}`}
                title="Elimina conversazione"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
};
