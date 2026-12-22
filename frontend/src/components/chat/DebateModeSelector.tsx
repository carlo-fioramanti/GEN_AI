import React from "react";
import type { DebateMode } from "../../types/api";

interface DebateModeSelectorProps {
  value: DebateMode;
  onChange: (mode: DebateMode) => void;
  forceVerification: boolean;
  onForceVerificationChange: (v: boolean) => void;
  disabled?: boolean;
  hasProject?: boolean;
}

const MODES: Array<{ id: DebateMode; label: string; hint: string }> = [
  { id: "auto", label: "Auto", hint: "Il router sceglie automaticamente la strategia" },
  { id: "always", label: "Sempre", hint: "Forza dibattito tra revisori e verdetto Judge" },
  { id: "never", label: "Mai", hint: "Risposta diretta di Agente Code, nessun dibattito" },
];

export const DebateModeSelector: React.FC<DebateModeSelectorProps> = ({
  value,
  onChange,
  forceVerification,
  onForceVerificationChange,
  disabled = false,
  hasProject = false,
}) => {
  return (
    <div className="flex flex-wrap items-center gap-2.5">
      <div
        role="radiogroup"
        aria-label="Modalità dibattito"
        className="inline-flex items-center rounded-xl border border-[#E5E0F7] bg-[#F7F5FF] p-0.5"
      >
        {MODES.map((m) => {
          const active = value === m.id;
          return (
            <button
              key={m.id}
              type="button"
              role="radio"
              aria-checked={active}
              title={m.hint}
              disabled={disabled}
              onClick={() => onChange(m.id)}
              className={`rounded-[9px] px-3 py-1 text-[12px] font-semibold transition ${
                active
                  ? "bg-[#6D4BE8] text-white shadow-sm"
                  : "text-[#58537A] hover:text-[#28234A]"
              } disabled:opacity-50`}
            >
              {m.label}
            </button>
          );
        })}
      </div>

      {value !== "never" && (
        <label
          className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1 text-[12px] font-medium transition ${
            forceVerification
              ? "border-[#CFC2FB] bg-[#F3EEFF] text-[#5635CE]"
              : "border-[#E8E4F7] bg-white text-[#5D587D]"
          } ${disabled ? "opacity-50 cursor-not-allowed" : "cursor-pointer"}`}
          title={
            hasProject
              ? "Richiedi l'esecuzione della verifica tecnica isolata (se abilitata sul server)"
              : "Puoi richiedere la verifica aggiuntiva; senza repository verrà segnalata non disponibile"
          }
        >
          <input
            type="checkbox"
            checked={forceVerification}
            disabled={disabled}
            onChange={(e) => onForceVerificationChange(e.target.checked)}
            className="h-3.5 w-3.5 rounded accent-[#6D4BE8]"
          />
          <span>Verifica aggiuntiva</span>
        </label>
      )}
    </div>
  );
};
