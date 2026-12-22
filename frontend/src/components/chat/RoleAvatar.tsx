import React from "react";
import {
  BarChart2,
  CheckCircle2,
  Code2,
  FileDiff,
  FlaskConical,
  Lightbulb,
  Search,
  Share2,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { getAgentMeta } from "../../utils/agents";

interface RoleAvatarProps {
  actor: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}

export const RoleAvatar: React.FC<RoleAvatarProps> = ({
  actor,
  size = "md",
  className = "",
}) => {
  const meta = getAgentMeta(actor);
  const sizeClass =
    size === "sm"
      ? "h-7 w-7 text-[11px]"
      : size === "lg"
      ? "h-11 w-11 text-[14px]"
      : "h-9 w-9 text-[12px]";
  const iconSize = size === "sm" ? "h-3.5 w-3.5" : size === "lg" ? "h-5 w-5" : "h-[18px] w-[18px]";

  const renderIcon = () => {
    switch (actor) {
      case "user":
        return <span className="font-bold tracking-tight">UT</span>;
      case "coding_agent":
        return <Code2 className={iconSize} />;
      case "reviewer_a":
        return <Search className={iconSize} />;
      case "reviewer_b":
        return <ShieldCheck className={iconSize} />;
      case "judge":
        return <Lightbulb className={iconSize} />;
      case "difficulty_estimator":
        return <BarChart2 className={iconSize} />;
      case "patch_analyzer":
        return <FileDiff className={iconSize} />;
      case "router":
        return <Share2 className={iconSize} />;
      case "verification_tool":
        return <FlaskConical className={iconSize} />;
      case "assistant":
        return <CheckCircle2 className={iconSize} />;
      default:
        return <Sparkles className={iconSize} />;
    }
  };

  return (
    <div
      className={`inline-flex shrink-0 items-center justify-center rounded-full ${sizeClass} ${meta.bgClass} ${meta.textClass} ${className}`}
      title={meta.displayName}
      aria-hidden="true"
    >
      {renderIcon()}
    </div>
  );
};
