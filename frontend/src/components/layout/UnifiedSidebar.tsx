import React from "react";
import { NavLink } from "react-router-dom";
import {
  BarChart2,
  Database,
  FlaskConical,
  Layers,
  MessageCircle,
  PlayCircle,
  Settings,
  Share2,
  Users,
  X,
} from "lucide-react";
import type { HealthResponse } from "../../types/api";

interface UnifiedSidebarProps {
  health: HealthResponse | null;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  extraContent?: React.ReactNode;
}

const PRIMARY_NAV = [
  { to: "/chat", label: "Chat", icon: MessageCircle },
  { to: "/experiments", label: "Esperimenti", icon: FlaskConical },
  { to: "/datasets", label: "Dataset", icon: Database },
  { to: "/metrics", label: "Metriche", icon: BarChart2 },
  { to: "/replay", label: "Replay", icon: PlayCircle },
];

const SECONDARY_NAV = [
  { to: "/agents", label: "Agenti", icon: Users },
  { to: "/router", label: "Router", icon: Share2 },
  { to: "/settings", label: "Impostazioni", icon: Settings },
];

export const UnifiedSidebar: React.FC<UnifiedSidebarProps> = ({
  health,
  mobileOpen,
  onCloseMobile,
  extraContent,
}) => {
  const sidebarBody = (
    <div className="flex h-full flex-col bg-gradient-to-b from-[#F7F5FF] to-[#F3F0FF] border-r border-[#EAE6FA] px-3.5 py-5">
      {/* Brand header — fedele ai mockup V3 */}
      <div className="flex items-center justify-between px-2 pb-6">
        <NavLink to="/chat" onClick={onCloseMobile} className="flex items-center gap-3 group">
          <div className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-[13px] bg-gradient-to-br from-[#7B5BF2] to-[#5633D6] text-white shadow-[0_6px_16px_rgba(109,75,232,0.32)]">
            <Layers className="h-5 w-5 stroke-[2.2]" />
          </div>
          <div className="min-w-0">
            <div className="text-[18px] font-bold tracking-tight text-[#171630] leading-tight">
              AgentDebate
            </div>
            <div className="text-[11px] font-medium text-[#6C688A] leading-snug">
              Multi-Agent AI per Coding e Ricerca
            </div>
          </div>
        </NavLink>

        <button
          type="button"
          onClick={onCloseMobile}
          className="rounded-lg p-1.5 text-[#6C688A] hover:bg-[#EAE4FF] lg:hidden"
          aria-label="Chiudi menu di navigazione"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {/* Menu unificato principale */}
      <nav aria-label="Navigazione principale" className="space-y-1">
        {PRIMARY_NAV.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            onClick={onCloseMobile}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-[14.5px] font-medium transition-colors ${
                isActive
                  ? "bg-[#E9E2FF] text-[#5B3CE0] font-semibold shadow-[inset_0_0_0_1px_rgba(109,75,232,0.12)]"
                  : "text-[#2A2847] hover:bg-[#EFEAFF]/70 hover:text-[#4D30C9]"
              }`
            }
          >
            <Icon className="h-[18px] w-[18px] shrink-0 stroke-[1.9]" />
            <span>{label}</span>
          </NavLink>
        ))}

        <div className="my-3.5 border-t border-[#E6E0F8]" />

        {SECONDARY_NAV.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            onClick={onCloseMobile}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-[14.5px] font-medium transition-colors ${
                isActive
                  ? "bg-[#E9E2FF] text-[#5B3CE0] font-semibold shadow-[inset_0_0_0_1px_rgba(109,75,232,0.12)]"
                  : "text-[#2A2847] hover:bg-[#EFEAFF]/70 hover:text-[#4D30C9]"
              }`
            }
          >
            <Icon className="h-[18px] w-[18px] shrink-0 stroke-[1.9]" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      {/* Slot facoltativo (es. lista conversazioni nella vista Chat) */}
      {extraContent && <div className="mt-4 flex-1 min-h-0 overflow-hidden flex flex-col">{extraContent}</div>}
      {!extraContent && <div className="flex-1" />}

      {/* Stato connessione / provider in fondo alla sidebar */}
      <div className="mt-4 rounded-2xl border border-[#E5DFFA] bg-white/80 p-3 shadow-card">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-2 rounded-full bg-[#E6F9EE] px-2.5 py-1 text-[12px] font-semibold text-[#147D46]">
            <span className="h-2 w-2 rounded-full bg-[#22C55E]" />
            {health
              ? health.is_demo_mode
                ? "Modalità demo"
                : "Sistema attivo"
              : "Connessione..."}
          </span>
          {health && (
            <span className="text-[11px] font-mono text-[#78749A]">v{health.version}</span>
          )}
        </div>
        <p className="mt-2 text-[11.5px] leading-snug text-[#696588]">
          {health
            ? health.is_demo_mode
              ? "MockProvider offline (0 chiamate a pagamento)"
              : `Provider: ${health.provider} · ${health.model}`
            : "Verifica stato backend FastAPI"}
        </p>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop permanent sidebar */}
      <aside className="hidden lg:block lg:w-[252px] lg:shrink-0 h-full">{sidebarBody}</aside>

      {/* Mobile / Tablet drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-[#171630]/30 backdrop-blur-[2px]"
            onClick={onCloseMobile}
          />
          <div className="relative z-10 h-full w-[272px] max-w-[85vw] shadow-2xl">
            {sidebarBody}
          </div>
        </div>
      )}
    </>
  );
};
