import React, { useState } from "react";
import { Bell, Menu } from "lucide-react";
import type { HealthResponse } from "../../types/api";
import { UnifiedSidebar } from "./UnifiedSidebar";

interface AppShellProps {
  health: HealthResponse | null;
  title: string;
  subtitle?: string;
  titleIcon?: React.ReactNode;
  headerBadges?: React.ReactNode;
  headerActions?: React.ReactNode;
  sidebarExtra?: React.ReactNode;
  children: React.ReactNode;
}

export const AppShell: React.FC<AppShellProps> = ({
  health,
  title,
  subtitle,
  titleIcon,
  headerBadges,
  headerActions,
  sidebarExtra,
  children,
}) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[#FAFAFE] text-[#171630]">
      <UnifiedSidebar
        health={health}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
        extraContent={sidebarExtra}
      />

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        {/* Top bar fedele ai mockup V3 */}
        <header className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-[#ECE9F8] bg-white/90 px-4 py-3.5 backdrop-blur-sm sm:px-6 lg:px-7">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-[#E7E3F7] bg-white text-[#4E4A6D] hover:bg-[#F5F2FF] lg:hidden"
              aria-label="Apri menu di navigazione"
            >
              <Menu className="h-5 w-5" />
            </button>

            {titleIcon && (
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-[#6D4BE8]">
                {titleIcon}
              </div>
            )}

            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="truncate text-[20px] font-bold tracking-tight text-[#171630] sm:text-[23px]">
                  {title}
                </h1>
                {headerBadges}
              </div>
              {subtitle && (
                <p className="mt-0.5 truncate text-[13px] text-[#6B678C]">{subtitle}</p>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {headerActions}

            <div className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((v) => !v)}
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#E7E3F7] bg-white text-[#4A466B] hover:bg-[#F6F4FF] transition"
                aria-label="Stato sistema e notifiche"
                title="Stato sistema"
              >
                <Bell className="h-[18px] w-[18px]" />
              </button>
              {notifOpen && (
                <div className="absolute right-0 top-11 z-40 w-72 rounded-2xl border border-[#E6E1F8] bg-white p-3.5 shadow-soft">
                  <div className="text-[12px] font-semibold uppercase tracking-wider text-[#7A769B]">
                    Stato piattaforma
                  </div>
                  <div className="mt-2 space-y-1.5 text-[13px] text-[#2D2A4A]">
                    <p>
                      Provider attivo:{" "}
                      <strong className="text-[#5B3CE0]">
                        {health?.is_demo_mode ? "MockProvider (demo)" : health?.provider || "—"}
                      </strong>
                    </p>
                    <p>
                      Verifica sandbox:{" "}
                      <strong>
                        {health?.sandbox_verification_enabled ? "Abilitata" : "Disabilitata"}
                      </strong>
                    </p>
                    <p className="text-[12px] text-[#7A769B]">
                      Le patch vengono generate solo in workspace isolati e mai applicate automaticamente.
                    </p>
                  </div>
                </div>
              )}
            </div>

            <div
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#6D4BE8] text-[13px] font-bold text-white shadow-[0_3px_10px_rgba(109,75,232,0.28)]"
              title="Utente locale"
              aria-label="Utente locale"
            >
              UT
            </div>
          </div>
        </header>

        {/* Main scrollable area */}
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
};
