import React from "react";
import { AlertCircle, RefreshCw } from "lucide-react";

interface ErrorNoticeProps {
  title?: string;
  message: string;
  onRetry?: () => void;
  className?: string;
}

export const ErrorNotice: React.FC<ErrorNoticeProps> = ({
  title = "Si è verificato un problema",
  message,
  onRetry,
  className = "",
}) => {
  return (
    <div
      role="alert"
      className={`flex items-start justify-between gap-3 rounded-2xl border border-[#FACACA] bg-[#FFF5F5] px-4 py-3 text-[#991B1B] ${className}`}
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#DC2626]" />
        <div className="text-[13px]">
          <p className="font-semibold text-[#7F1D1D]">{title}</p>
          <p className="mt-0.5 text-[#991B1B]">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex shrink-0 items-center gap-1 rounded-xl border border-[#F5B8B8] bg-white px-2.5 py-1.5 text-[12px] font-semibold text-[#991B1B] hover:bg-[#FEECEC] transition"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Riprova
        </button>
      )}
    </div>
  );
};
