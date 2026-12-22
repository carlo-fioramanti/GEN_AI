import React, { useState } from "react";
import { ChevronDown, ChevronUp, Layers } from "lucide-react";
import type { DebateRoundOut } from "../../types/api";
import { formatTime } from "../../utils/format";
import { SafeMarkdown } from "../common/SafeMarkdown";
import { RoleAvatar } from "../chat/RoleAvatar";

interface DebateRoundAccordionProps {
  round: DebateRoundOut;
  totalRounds: number;
  defaultOpen?: boolean;
}

export const DebateRoundAccordion: React.FC<DebateRoundAccordionProps> = ({
  round,
  totalRounds,
  defaultOpen = true,
}) => {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <section
      aria-label={`Round ${round.round_index}: ${round.title}`}
      className="overflow-hidden rounded-2xl border border-[#E4DFF8] bg-white shadow-card"
    >
      {/* Header lavanda arrotondato fedele a 02_dibattito_agenti.webp */}
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 bg-[#F3EFFF] px-4 py-3 text-left hover:bg-[#ECE6FF] transition"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <Layers className="h-4 w-4 shrink-0 text-[#6D4BE8]" />
          <span className="truncate text-[14.5px] font-bold text-[#1A1836]">
            Round {round.round_index} — {round.title}
          </span>
        </div>

        <div className="flex items-center gap-2.5 shrink-0 text-[13px] font-semibold text-[#5A547E]">
          <span>
            {round.round_index} / {Math.max(totalRounds, round.round_index)}
          </span>
          {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
        </div>
      </button>

      {open && (
        <div className="relative space-y-3 p-4">
          {round.messages.length === 0 ? (
            <p className="text-[13px] text-[#7D789E] italic">
              In attesa degli interventi del round...
            </p>
          ) : (
            <div className="relative space-y-3 before:absolute before:bottom-5 before:left-5 before:top-5 before:w-px before:bg-[#E7E2FA]">
              {round.messages.map((msg) => (
                <div
                  key={msg.event_id}
                  className="relative flex items-start gap-3.5 rounded-2xl border border-[#ECE8F8] bg-white p-3.5 shadow-[0_1px_4px_rgba(40,28,92,0.035)]"
                >
                  <RoleAvatar actor={msg.actor} size="md" className="relative z-10" />
                  <div className="min-w-0 flex-1">
                    <div className="mb-1 flex flex-wrap items-center gap-2">
                      <span className="text-[14px] font-bold text-[#171630]">
                        {msg.display_name}
                      </span>
                      <span className="text-[12px] text-[#837EA3]">{formatTime(msg.timestamp)}</span>
                      {msg.is_demo && (
                        <span className="rounded-full bg-[#F6F4FF] px-2 py-0.5 text-[10.5px] font-medium text-[#757098]">
                          Demo
                        </span>
                      )}
                    </div>
                    <SafeMarkdown content={msg.text} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
};
