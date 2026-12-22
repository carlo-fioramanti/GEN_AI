import React, { useState } from "react";
import { Check, CheckCircle2, Copy, FileDiff } from "lucide-react";
import { SafeMarkdown } from "../common/SafeMarkdown";
import { StatusBadge } from "../common/StatusBadge";

interface FinalAnswerCardProps {
  text: string;
  strategy?: string | null;
  debateExecuted?: boolean;
  onOpenPatch?: () => void;
  hasPatch?: boolean;
}

export const FinalAnswerCard: React.FC<FinalAnswerCardProps> = ({
  text,
  strategy,
  debateExecuted = true,
  onOpenPatch,
  hasPatch = false,
}) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore
    }
  };

  return (
    <div
      data-testid="final-answer-card"
      className="rounded-2xl border border-[#BCEAD0] bg-gradient-to-r from-[#EFFBF4] to-[#F6FDF9] p-4 sm:p-5 shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#DCF7E7] text-[#15803D]">
            <CheckCircle2 className="h-5 w-5" />
          </div>
          <h3 className="text-[16px] font-bold text-[#142F22]">Risposta finale</h3>
          {(!debateExecuted || strategy === "direct") && (
            <StatusBadge tone="neutral">Nessun dibattito eseguito</StatusBadge>
          )}
        </div>

        <div className="flex items-center gap-2">
          {hasPatch && onOpenPatch && (
            <button
              type="button"
              onClick={onOpenPatch}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#B7E4CA] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#166534] hover:bg-[#E7F8EE] transition"
            >
              <FileDiff className="h-3.5 w-3.5" />
              Visualizza diff
            </button>
          )}
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#C6EBD5] bg-white px-3 py-1.5 text-[12px] font-semibold text-[#166534] hover:bg-[#E7F8EE] transition"
            aria-label="Copia risposta finale"
          >
            {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
            {copied ? "Copiata" : "Copia"}
          </button>
        </div>
      </div>

      <div className="mt-3">
        <SafeMarkdown content={text} />
      </div>
    </div>
  );
};
