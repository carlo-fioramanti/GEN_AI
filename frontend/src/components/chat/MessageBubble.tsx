import React from "react";
import { FileDiff } from "lucide-react";
import { getAgentMeta } from "../../utils/agents";
import { formatTime } from "../../utils/format";
import { SafeMarkdown } from "../common/SafeMarkdown";
import { RoleAvatar } from "./RoleAvatar";

interface MessageBubbleProps {
  actor: string;
  displayName?: string;
  text: string;
  timestamp: string;
  roundIndex?: number;
  isStreaming?: boolean;
  isDemo?: boolean;
  patchFilesCount?: number;
  onOpenPatch?: () => void;
}

export const MessageBubble: React.FC<MessageBubbleProps> = ({
  actor,
  displayName,
  text,
  timestamp,
  roundIndex,
  isStreaming = false,
  isDemo = false,
  patchFilesCount = 0,
  onOpenPatch,
}) => {
  const meta = getAgentMeta(actor);
  const label = displayName || meta.displayName;

  if (actor === "user") {
    return (
      <div className="flex items-start justify-end gap-3">
        <div className="flex max-w-[82%] flex-col items-end sm:max-w-[74%]">
          <div className="mb-1 flex items-center gap-2 text-[12.5px]">
            <span className="text-[#837FA3]">{formatTime(timestamp)}</span>
            <span className="font-bold text-[#171630]">{label}</span>
          </div>
          <div className="rounded-2xl rounded-tr-sm bg-[#ECE8FE] px-4 py-3 text-[14px] leading-relaxed text-[#1B1836] shadow-[0_1px_4px_rgba(109,75,232,0.08)]">
            <SafeMarkdown content={text} />
          </div>
        </div>
        <RoleAvatar actor="user" size="md" />
      </div>
    );
  }

  return (
    <div className="flex items-start gap-3">
      <RoleAvatar actor={actor} size="md" />
      <div className="min-w-0 flex-1 max-w-[680px]">
        <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[12.5px]">
          <span className="font-bold text-[#171630]">{label}</span>
          {typeof roundIndex === "number" && actor !== "coding_agent" && (
            <span className="rounded-full bg-[#F2EEFF] px-2 py-0.5 text-[11px] font-semibold text-[#5F3EE0]">
              Round {roundIndex}
            </span>
          )}
          {isDemo && (
            <span className="rounded-full border border-[#E5E0F8] bg-[#FAF9FF] px-2 py-0.5 text-[10.5px] font-medium text-[#757098]">
              Demo
            </span>
          )}
          <span className="text-[#8580A4]">{formatTime(timestamp)}</span>
        </div>

        <div
          className={`rounded-2xl rounded-tl-sm border bg-white px-4 py-3.5 shadow-card ${meta.borderClass}`}
        >
          <SafeMarkdown content={text} />
          {isStreaming && (
            <span
              className="ml-1 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-[#6D4BE8] align-middle"
              aria-label="In streaming"
            />
          )}

          {patchFilesCount > 0 && onOpenPatch && (
            <div className="mt-3 flex items-center gap-2 border-t border-[#F1EEFA] pt-2.5">
              <button
                type="button"
                onClick={onOpenPatch}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#DDD4FE] bg-[#F5F1FF] px-3 py-1.5 text-[12px] font-semibold text-[#5837D4] hover:bg-[#EAE3FF] transition"
              >
                <FileDiff className="h-3.5 w-3.5" />
                Visualizza diff ({patchFilesCount} {patchFilesCount === 1 ? "file" : "file"})
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
