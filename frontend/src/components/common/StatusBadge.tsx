import React from "react";

export type BadgeTone = "green" | "purple" | "blue" | "amber" | "red" | "neutral";

interface StatusBadgeProps {
  tone?: BadgeTone;
  icon?: React.ReactNode;
  dot?: boolean;
  pulse?: boolean;
  children: React.ReactNode;
  className?: string;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  green: "bg-[#E6F9EE] text-[#147D46] border-[#C6F0D7]",
  purple: "bg-[#EFEAFF] text-[#5E3EE0] border-[#DED3FD]",
  blue: "bg-[#E8F3FF] text-[#1D6FD6] border-[#C9E1FE]",
  amber: "bg-[#FFF4E0] text-[#B5650B] border-[#FDE2B3]",
  red: "bg-[#FEECEC] text-[#C62828] border-[#FACACA]",
  neutral: "bg-[#F3F2F9] text-[#555273] border-[#E4E1F2]",
};

const DOT_CLASSES: Record<BadgeTone, string> = {
  green: "bg-[#22C55E]",
  purple: "bg-[#6D4BE8]",
  blue: "bg-[#2589F5]",
  amber: "bg-[#F59E0B]",
  red: "bg-[#EF4444]",
  neutral: "bg-[#9490B5]",
};

export const StatusBadge: React.FC<StatusBadgeProps> = ({
  tone = "neutral",
  icon,
  dot = false,
  pulse = false,
  children,
  className = "",
}) => {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12px] font-semibold leading-none whitespace-nowrap ${TONE_CLASSES[tone]} ${className}`}
    >
      {dot && (
        <span
          className={`h-2 w-2 rounded-full ${DOT_CLASSES[tone]} ${pulse ? "animate-pulse-dot" : ""}`}
        />
      )}
      {icon}
      {children}
    </span>
  );
};
