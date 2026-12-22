import React, { useRef, useState } from "react";
import { Paperclip, Send, Square } from "lucide-react";
import type { DebateMode } from "../../types/api";
import { DebateModeSelector } from "./DebateModeSelector";

interface ChatComposerProps {
  debateMode: DebateMode;
  onDebateModeChange: (mode: DebateMode) => void;
  forceVerification: boolean;
  onForceVerificationChange: (v: boolean) => void;
  isRunning: boolean;
  submitting: boolean;
  hasProject: boolean;
  onSend: (content: string) => Promise<void>;
  onStop: () => Promise<void>;
}

export const ChatComposer: React.FC<ChatComposerProps> = ({
  debateMode,
  onDebateModeChange,
  forceVerification,
  onForceVerificationChange,
  isRunning,
  submitting,
  hasProject,
  onSend,
  onStop,
}) => {
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  const handleSubmit = async () => {
    const clean = text.trim();
    if (!clean || isRunning || submitting) return;
    setText("");
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
    }
    await onSend(clean);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSubmit();
    }
  };

  const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setText(e.target.value);
    const el = e.target;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  };

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 px-1">
        <DebateModeSelector
          value={debateMode}
          onChange={onDebateModeChange}
          forceVerification={forceVerification}
          onForceVerificationChange={onForceVerificationChange}
          disabled={isRunning}
          hasProject={hasProject}
        />
        <span className="hidden text-[11.5px] text-[#837EA3] sm:inline">
          Invio per inviare · Shift+Invio nuova riga
        </span>
      </div>

      {/* Box composer bianco arrotondato fedele a 01_chat_principale.webp */}
      <div className="flex items-end gap-2.5 rounded-2xl border border-[#E4DFF8] bg-white px-3.5 py-2.5 shadow-soft focus-within:border-[#A892F8] focus-within:ring-2 focus-within:ring-[#6D4BE8]/15 transition">
        <button
          type="button"
          disabled
          aria-disabled="true"
          title="Upload file disabilitato nell'MVP: seleziona un repository autorizzato nell'intestazione per fornire contesto codice."
          className="mb-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-[#A8A3C4] cursor-not-allowed"
          aria-label="Allegato non disponibile: usa il selettore repository"
        >
          <Paperclip className="h-[18px] w-[18px]" />
        </button>

        <textarea
          ref={textareaRef}
          rows={1}
          value={text}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          disabled={isRunning || submitting}
          placeholder="Scrivi un messaggio..."
          aria-label="Scrivi un messaggio al team multi-agente"
          className="max-h-40 min-h-[38px] flex-1 resize-none bg-transparent py-2 text-[14.5px] text-[#171630] placeholder-[#8E89AD] focus:outline-none disabled:opacity-60"
        />

        {isRunning ? (
          <button
            type="button"
            onClick={() => void onStop()}
            className="mb-0.5 inline-flex shrink-0 items-center gap-2 rounded-xl bg-[#DC2626] px-4 py-2 text-[13.5px] font-semibold text-white shadow-sm hover:bg-[#B91C1C] transition"
            aria-label="Ferma esecuzione in corso"
          >
            <Square className="h-3.5 w-3.5 fill-current" />
            Ferma
          </button>
        ) : (
          <button
            type="button"
            onClick={() => void handleSubmit()}
            disabled={!text.trim() || submitting}
            className="mb-0.5 inline-flex shrink-0 items-center gap-2 rounded-xl bg-gradient-to-r from-[#7452F0] to-[#6340DF] px-4 py-2 text-[13.5px] font-semibold text-white shadow-[0_4px_12px_rgba(109,75,232,0.3)] hover:from-[#6844E8] hover:to-[#5432CC] disabled:opacity-45 disabled:shadow-none transition"
            aria-label="Invia messaggio"
          >
            <Send className="h-4 w-4" />
            Invia
          </button>
        )}
      </div>
    </div>
  );
};
