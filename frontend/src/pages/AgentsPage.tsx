import React, { useEffect, useState } from "react";
import { Cpu, Users } from "lucide-react";
import { api } from "../api/client";
import { RoleAvatar } from "../components/chat/RoleAvatar";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import type { AgentInfoOut, HealthResponse } from "../types/api";

interface AgentsPageProps {
  health: HealthResponse | null;
}

export const AgentsPage: React.FC<AgentsPageProps> = ({ health }) => {
  const [agents, setAgents] = useState<AgentInfoOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .listAgents()
      .then(setAgents)
      .catch((err) => setError(err instanceof Error ? err.message : "Errore caricamento agenti."))
      .finally(() => setLoading(false));
  }, []);

  const debateAgents = agents.filter((a) => a.category === "debate_agent");
  const pipelineComponents = agents.filter((a) => a.category === "pipeline_component");

  return (
    <AppShell
      health={health}
      title="Agenti"
      subtitle="Ruoli visibili nel dibattito, componenti di orchestrazione e modelli configurati (senza segreti o prompt interni)."
      titleIcon={<Users className="h-6 w-6" />}
    >
      <div className="mx-auto max-w-[1360px] space-y-6 p-4 sm:p-6 lg:p-7">
        {error && <ErrorNotice message={error} />}

        {loading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[1, 2, 3, 4].map((n) => (
              <div key={n} className="h-44 animate-pulse rounded-2xl bg-white border border-[#ECE8F8]" />
            ))}
          </div>
        ) : (
          <>
            <section>
              <h2 className="mb-3 text-[16px] font-bold text-[#171630]">
                Team di dibattito (agenti visibili in chat)
              </h2>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                {debateAgents.map((agent) => (
                  <article
                    key={agent.id}
                    className="flex flex-col justify-between rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <RoleAvatar actor={agent.id} size="lg" />
                        <StatusBadge tone={agent.is_demo ? "purple" : "green"}>
                          {agent.is_demo ? "Mock (demo)" : agent.provider}
                        </StatusBadge>
                      </div>
                      <h3 className="mt-3.5 text-[16px] font-bold text-[#171630]">
                        {agent.display_name}
                      </h3>
                      <p className="mt-0.5 font-mono text-[11.5px] text-[#7D789F]">
                        ID interno: {agent.id}
                      </p>
                      <p className="mt-2.5 text-[13px] leading-relaxed text-[#524D73]">
                        {agent.role_summary}
                      </p>
                    </div>

                    <div className="mt-4 flex items-center justify-between border-t border-[#F2EFFB] pt-3 text-[12px]">
                      <span className="truncate font-mono text-[#5B3CE0]" title={agent.model}>
                        {agent.model}
                      </span>
                      <span className="shrink-0 font-semibold text-[#4B466E]">
                        {agent.runs_participated} run
                      </span>
                    </div>
                  </article>
                ))}
              </div>
            </section>

            <section>
              <div className="mb-3 flex items-center gap-2">
                <Cpu className="h-5 w-5 text-[#6D4BE8]" />
                <h2 className="text-[16px] font-bold text-[#171630]">
                  Componenti di pipeline e controllo
                </h2>
              </div>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                {pipelineComponents.map((comp) => (
                  <article
                    key={comp.id}
                    className="flex flex-col justify-between rounded-2xl border border-[#EAE5FA] bg-white p-4 shadow-card"
                  >
                    <div>
                      <div className="flex items-center gap-3">
                        <RoleAvatar actor={comp.id} size="md" />
                        <div>
                          <h3 className="text-[14.5px] font-bold text-[#171630]">
                            {comp.display_name}
                          </h3>
                          <div className="font-mono text-[11px] text-[#7D789F]">{comp.id}</div>
                        </div>
                      </div>
                      <p className="mt-3 text-[12.5px] leading-relaxed text-[#555078]">
                        {comp.role_summary}
                      </p>
                    </div>

                    <div className="mt-3.5 flex items-center justify-between border-t border-[#F2EFFB] pt-2.5 text-[11.5px]">
                      <span className="font-mono text-[#6D4BE8]">{comp.model}</span>
                      <span className="font-semibold text-[#555078]">
                        {comp.runs_participated} run
                      </span>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          </>
        )}
      </div>
    </AppShell>
  );
};
