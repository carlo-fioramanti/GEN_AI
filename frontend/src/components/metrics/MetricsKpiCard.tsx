import React from "react";

interface MetricsKpiCardProps {
  title: string;
  value: string;
  sublabel: string;
  icon: React.ReactNode;
  badge?: React.ReactNode;
}

export const MetricsKpiCard: React.FC<MetricsKpiCardProps> = ({
  title,
  value,
  sublabel,
  icon,
  badge,
}) => {
  return (
    <div className="rounded-2xl border border-[#EAE5FA] bg-white p-4 sm:p-5 shadow-card">
      <div className="flex items-start gap-3.5">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-[#F1ECFF] text-[#6D4BE8]">
          {icon}
        </div>
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-medium text-[#5E597E]">{title}</div>
          <div className="mt-0.5 text-[24px] font-extrabold tracking-tight text-[#171630] tabular-nums leading-tight sm:text-[26px]">
            {value}
          </div>
          {badge && <div className="mt-2">{badge}</div>}
          <p className="mt-1.5 text-[11.5px] leading-snug text-[#7C779E]">{sublabel}</p>
        </div>
      </div>
    </div>
  );
};
