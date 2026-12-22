import React, { useState } from "react";
import { ChevronDown, ChevronUp, Clock } from "lucide-react";
import type { RunEventOut } from "../../types/api";
import { formatTime } from "../../utils/format";

interface RunTimelineProps {
  events: RunEventOut[];
}

export const RunTimeline: React.FC<RunTimelineProps> = ({ events }) => {
  const [open, setOpen] = useState(false);
  if (events.length === 0) return null;

  const summaryEvents = events.filter((e) => e.type !== "agent_message_delta");

  return (
    <div className="rounded-xl border border-[#ECE8F8] bg-[#FAF9FF] px-3 py-2 text-[12px]">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between text-left font-semibold text-[#58537A] hover:text-[#232042]"
      >
        <span className="inline-flex items-center gap-1.5">
          <Clock className="h-3.5 w-3.5 text-[#6D4BE8]" />
          Cronologia tecnica ({summaryEvents.length} eventi persistiti)
        </span>
        {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
      </button>

      {open && (
        <ol className="mt-2.5 space-y-1.5 border-t border-[#EAE6FA] pt-2">
          {summaryEvents.map((evt) => (
            <li key={evt.id} className="flex items-center justify-between gap-2 text-[11.5px]">
              <div className="flex items-center gap-2 min-w-0">
                <span className="font-mono text-[#8A85AA]">#{evt.seq}</span>
                <span className="rounded bg-[#EFEAFF] px-1.5 py-0.5 font-mono text-[10.5px] text-[#5938D4]">
                  {evt.type}
                </span>
                <span className="truncate text-[#494569]">{evt.actor}</span>
              </div>
              <span className="shrink-0 font-mono text-[#8A85AA]">{formatTime(evt.timestamp)}</span>
            </li>
          ))}
        </ol>
      )}
    </div>
  );
};
