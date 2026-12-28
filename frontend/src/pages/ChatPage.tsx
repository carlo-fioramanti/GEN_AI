import React, { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  ChevronDown,
  ChevronUp,
  FileCode2,
  FolderGit2,
  History,
  Layers,
  MessageCircle,
  MessageSquarePlus,
  Share2,
  Sparkles,
  Zap,
} from "lucide-react";
import { api } from "../api/client";
import { AgentParticipantsCard } from "../components/chat/AgentParticipantsCard";
import { ChatComposer } from "../components/chat/ChatComposer";
import { ConversationSidebar } from "../components/chat/ConversationSidebar";
import { MessageList } from "../components/chat/MessageList";
import { PatchDiffPanel } from "../components/chat/PatchDiffPanel";
import { SessionStatsCard } from "../components/chat/SessionStatsCard";
import { ErrorNotice } from "../components/common/ErrorNotice";
import { StatusBadge } from "../components/common/StatusBadge";
import { AppShell } from "../components/layout/AppShell";
import { useConversationStream } from "../hooks/useConversationStream";
import type {
  ConversationOut,
  DebateMode,
  HealthResponse,
  PatchArtifactOut,
  ProjectOut,
} from "../types/api";

interface ChatPageProps {
  health: HealthResponse | null;
}

const DEMO_SCENARIOS: Array<{
  title: string;
  subtitle: string;
  prompt: string;
  mode: DebateMode;
  needsAuthRepo: boolean;
}> = [
  {
    title: "Cammino più breve BFS (senza repository)",
    subtitle: "Auto → Dibattito multi-agente · Patch non applicabile",
    prompt: "Scrivi una funzione Python che trova il cammino più breve tra due nodi usando BFS.",
    mode: "auto",
    needsAuthRepo: false,
  },
  {
    title: "Bug validazione token (con repository)",
    subtitle: "Auto → Diff isolato reale + Dibattito + Verifica",
    prompt: "Correggi il bug nella validazione del token scaduto e proponi una patch.",
    mode: "auto",
    needsAuthRepo: true,
  },
  {
    title: "Docstring rapida (risposta diretta)",
    subtitle: "Mai → Solo Agente Code, nessun dibattito né Judge",
    prompt: "Aggiungi un commento chiaro alla funzione foo.",
    mode: "never",
    needsAuthRepo: false,
  },
];

export const ChatPage: React.FC<ChatPageProps> = ({ health }) => {
  const { conversationId: routeConvId } = useParams<{ conversationId?: string }>();
  const navigate = useNavigate();

  const [conversations, setConversations] = useState<ConversationOut[]>([]);
  const [projects, setProjects] = useState<ProjectOut[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(routeConvId || null);
  const [debateMode, setDebateMode] = useState<DebateMode>("auto");
  const [forceVerification, setForceVerification] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [showTechTimeline, setShowTechTimeline] = useState(false);
  const [mobilePanelOpen, setMobilePanelOpen] = useState(false);
  const [historyDrawerOpen, setHistoryDrawerOpen] = useState(false);
  const [projectFiles, setProjectFiles] = useState<string[]>([]);
  const [selectedFiles, setSelectedFiles] = useState<string[]>([]);
  const [filePickerOpen, setFilePickerOpen] = useState(false);
  const [fileFilter, setFileFilter] = useState("");

  // Patch drawer state
  const [patchDrawerOpen, setPatchDrawerOpen] = useState(false);
  const [patchLoading, setPatchLoading] = useState(false);
  const [activePatch, setActivePatch] = useState<PatchArtifactOut | null>(null);
  const [activePatches, setActivePatches] = useState<PatchArtifactOut[]>([]);
  const [refiningRunId, setRefiningRunId] = useState<string | null>(null);

  const {
    conversation,
    setConversation,
    events,
    streamingDrafts,
    session,
    loading,
    error,
    connectionState,
    refreshTimeline,
  } = useConversationStream(activeConvId);

  const loadSidebarData = useCallback(async () => {
    try {
      const [convs, projs] = await Promise.all([api.listConversations(), api.getProjects()]);
      setConversations(convs);
      setProjects(projs);
      if (!routeConvId && !activeConvId && convs.length > 0) {
        setActiveConvId(convs[0].id);
        navigate(`/chat/${convs[0].id}`, { replace: true });
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Errore caricamento chat.");
    }
  }, [routeConvId, activeConvId, navigate]);

  useEffect(() => {
    void loadSidebarData();
  }, []);

  useEffect(() => {
    if (routeConvId && routeConvId !== activeConvId) {
      setActiveConvId(routeConvId);
    }
  }, [routeConvId, activeConvId]);

  useEffect(() => {
    if (conversation?.default_debate_mode) {
      setDebateMode(conversation.default_debate_mode);
    }
  }, [conversation?.id, conversation?.default_debate_mode]);

  // Mantiene sincronizzati conteggi e stato della sola conversazione manuale corrente nello storico Chat
  useEffect(() => {
    if (!conversation) return;
    setConversations((prev) => {
      const exists = prev.some((c) => c.id === conversation.id);
      if (!exists) return [conversation, ...prev];
      return prev.map((c) => (c.id === conversation.id ? conversation : c));
    });
  }, [conversation]);

  useEffect(() => {
    const pid = conversation?.project_id;
    if (!pid) {
      setProjectFiles([]);
      setSelectedFiles([]);
      setFilePickerOpen(false);
      return;
    }
    api
      .getProjectFiles(pid)
      .then((res) => {
        setProjectFiles(res.files);
        setSelectedFiles((prev) => prev.filter((f) => res.files.includes(f)));
      })
      .catch(() => {
        setProjectFiles([]);
        setSelectedFiles([]);
      });
  }, [conversation?.project_id]);

  const handleNewChat = async (projectId: string | null = null, mode: DebateMode = debateMode) => {
    setActionError(null);
    try {
      const created = await api.createConversation({
        project_id: projectId,
        default_debate_mode: mode,
      });
      setConversations((prev) => [created, ...prev]);
      setActiveConvId(created.id);
      navigate(`/chat/${created.id}`);
      return created;
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Impossibile creare la chat.");
      return null;
    }
  };

  const handleDeleteChat = async (id: string) => {
    try {
      await api.deleteConversation(id);
      const remaining = conversations.filter((c) => c.id !== id);
      setConversations(remaining);
      if (activeConvId === id) {
        if (remaining.length > 0) {
          setActiveConvId(remaining[0].id);
          navigate(`/chat/${remaining[0].id}`, { replace: true });
        } else {
          setActiveConvId(null);
          navigate("/chat", { replace: true });
        }
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Impossibile eliminare la conversazione.");
    }
  };

  const handleProjectChange = async (nextProjectId: string) => {
    const projectId = nextProjectId || null;
    if (!activeConvId) {
      await handleNewChat(projectId, debateMode);
      return;
    }
    try {
      const updated = await api.updateConversation(activeConvId, { project_id: projectId });
      setConversation(updated);
      setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Errore aggiornamento progetto.");
    }
  };

  const handleSend = async (
    content: string,
    overrideMode?: DebateMode,
    overrideProjectId?: string | null
  ) => {
    setActionError(null);
    setSubmitting(true);
    try {
      let targetConvId = activeConvId;
      const modeToUse = overrideMode || debateMode;

      if (!targetConvId) {
        const created = await handleNewChat(overrideProjectId ?? null, modeToUse);
        if (!created) return;
        targetConvId = created.id;
      } else if (overrideProjectId !== undefined && conversation?.project_id !== overrideProjectId) {
        const updated = await api.updateConversation(targetConvId, {
          project_id: overrideProjectId,
        });
        setConversation(updated);
      }

      await api.sendMessage(targetConvId, {
        content,
        debate_mode: modeToUse,
        force_verification: forceVerification,
        selected_files: selectedFiles.length > 0 ? selectedFiles : undefined,
      });

      // Aggiorna la lista conversazioni (titolo generato dal primo messaggio)
      const freshConvs = await api.listConversations();
      setConversations(freshConvs);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Errore nell'invio del messaggio.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleStop = async () => {
    if (!session.activeRunId) return;
    try {
      await api.cancelRun(session.activeRunId);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Impossibile fermare la run.");
    }
  };

  const handleOpenPatch = async (runId: string) => {
    setPatchDrawerOpen(true);
    setPatchLoading(true);
    try {
      const [latest, allRevs] = await Promise.all([
        api.getRunPatch(runId),
        api.getRunPatches(runId).catch(() => [] as PatchArtifactOut[]),
      ]);
      setActivePatch(latest);
      setActivePatches(allRevs);
    } catch {
      setActivePatch(null);
      setActivePatches([]);
    } finally {
      setPatchLoading(false);
    }
  };

  const handleRequestRefinement = async (runId: string) => {
    setActionError(null);
    setRefiningRunId(runId);
    try {
      await api.refineRun(runId);
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Impossibile avviare la revisione v2."
      );
    } finally {
      setRefiningRunId(null);
    }
  };

  const runDemoScenario = async (scenario: (typeof DEMO_SCENARIOS)[number]) => {
    const authProject = projects.find((p) => p.name === "demo-auth-service") || projects[0] || null;
    const projectId = scenario.needsAuthRepo ? authProject?.id || null : null;
    setDebateMode(scenario.mode);
    const created = await handleNewChat(projectId, scenario.mode);
    if (!created) return;
    setSubmitting(true);
    try {
      await api.sendMessage(created.id, {
        content: scenario.prompt,
        debate_mode: scenario.mode,
        force_verification: false,
      });
      const freshConvs = await api.listConversations();
      setConversations(freshConvs);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Errore avvio scenario demo.");
    } finally {
      setSubmitting(false);
    }
  };

  const modeBadge =
    debateMode === "auto"
      ? { label: "Dibattito adattivo", tone: "green" as const }
      : debateMode === "always"
      ? { label: "Dibattito forzato", tone: "purple" as const }
      : { label: "Dibattito disattivato", tone: "neutral" as const };

  return (
    <AppShell
      health={health}
      title="Chat multi-agente"
      titleIcon={<MessageCircle className="h-6 w-6" />}
      headerBadges={
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge tone={modeBadge.tone} icon={<Zap className="h-3.5 w-3.5" />}>
            {modeBadge.label}
          </StatusBadge>
          {session.strategy && (
            <StatusBadge tone="purple" icon={<Share2 className="h-3.5 w-3.5" />}>
              Router attivo
            </StatusBadge>
          )}
          {connectionState === "reconnecting" && (
            <StatusBadge tone="amber" dot pulse>
              Riconnessione SSE...
            </StatusBadge>
          )}
        </div>
      }
      headerActions={
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setHistoryDrawerOpen((v) => !v)}
            aria-expanded={historyDrawerOpen}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-[12.5px] font-semibold transition ${
              historyDrawerOpen
                ? "border-[#6D4BE8] bg-[#EFEAFF] text-[#5535CC]"
                : "border-[#E6E1F8] bg-white text-[#3F3A60] hover:bg-[#F5F1FF]"
            }`}
          >
            <History className="h-4 w-4 text-[#6D4BE8]" />
            <span>Storico</span>
            <span className="rounded-full bg-[#EFEAFF] px-1.5 py-0.2 text-[11px] font-bold text-[#5535CC]">
              {conversations.length}
            </span>
          </button>

          <button
            type="button"
            onClick={() => void handleNewChat()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#6D4BE8] px-3 py-1.5 text-[12.5px] font-semibold text-white hover:bg-[#5938D4] transition"
            title="Nuova conversazione"
          >
            <MessageSquarePlus className="h-4 w-4" />
            <span className="hidden sm:inline">Nuova</span>
          </button>

          <label className="hidden sm:inline-flex items-center gap-1.5 rounded-xl border border-[#E6E1F8] bg-[#FAF9FF] px-2.5 py-1.5 text-[12.5px] text-[#3F3A60]">
            <FolderGit2 className="h-4 w-4 text-[#6D4BE8]" />
            <select
              aria-label="Seleziona repository autorizzato"
              value={conversation?.project_id || ""}
              onChange={(e) => void handleProjectChange(e.target.value)}
              className="bg-transparent font-medium text-[#1D1B38] focus:outline-none max-w-[170px]"
            >
              <option value="">Nessun repository</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.files_count} file)
                </option>
              ))}
            </select>
          </label>

          {conversation?.project_id && projectFiles.length > 0 && (
            <div className="relative hidden sm:block">
              <button
                type="button"
                onClick={() => setFilePickerOpen((v) => !v)}
                aria-expanded={filePickerOpen}
                className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-[12px] font-semibold transition ${
                  selectedFiles.length > 0
                    ? "border-[#6D4BE8] bg-[#EFEAFF] text-[#5535CC]"
                    : "border-[#E6E1F8] bg-white text-[#3F3A60] hover:bg-[#F5F1FF]"
                }`}
                title="Filtra i file inclusi nel contesto di Agente Code"
              >
                <FileCode2 className="h-3.5 w-3.5 text-[#6D4BE8]" />
                <span>
                  {selectedFiles.length > 0
                    ? `${selectedFiles.length} file selezionati`
                    : "File (auto)"}
                </span>
              </button>

              {filePickerOpen && (
                <div className="absolute right-0 top-10 z-40 w-72 rounded-2xl border border-[#E6E1F8] bg-white p-3 shadow-soft">
                  <div className="flex items-center justify-between gap-2 pb-2 border-b border-[#F2EFFB]">
                    <span className="text-[11.5px] font-bold uppercase tracking-wider text-[#6D6890]">
                      File nel contesto ({projectFiles.length})
                    </span>
                    {selectedFiles.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setSelectedFiles([])}
                        className="text-[11px] font-semibold text-[#6D4BE8] hover:underline"
                      >
                        Auto (tutti)
                      </button>
                    )}
                  </div>
                  <input
                    type="text"
                    value={fileFilter}
                    onChange={(e) => setFileFilter(e.target.value)}
                    placeholder="Filtra percorso file..."
                    className="mt-2 w-full rounded-lg border border-[#E6E1F8] bg-[#FAF9FF] px-2.5 py-1.5 text-[12px] focus:border-[#6D4BE8] focus:bg-white focus:outline-none"
                  />
                  <div className="mt-2 max-h-48 overflow-y-auto space-y-1">
                    {projectFiles
                      .filter((f) =>
                        fileFilter.trim()
                          ? f.toLowerCase().includes(fileFilter.trim().toLowerCase())
                          : true
                      )
                      .map((f) => {
                        const checked = selectedFiles.includes(f);
                        return (
                          <label
                            key={f}
                            className="flex items-center gap-2 rounded-lg px-2 py-1 text-[12px] hover:bg-[#F7F4FF] cursor-pointer"
                          >
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() =>
                                setSelectedFiles((prev) =>
                                  prev.includes(f)
                                    ? prev.filter((x) => x !== f)
                                    : [...prev, f]
                                )
                              }
                              className="h-3.5 w-3.5 accent-[#6D4BE8]"
                            />
                            <span className="font-mono text-[#232042] truncate">{f}</span>
                          </label>
                        );
                      })}
                  </div>
                  <p className="mt-2 text-[11px] text-[#7D789F]">
                    Nessuna spunta = selezione automatica dei file più rilevanti per il prompt.
                  </p>
                </div>
              )}
            </div>
          )}
        </div>
      }
    >
      <div className="relative mx-auto flex h-full max-w-[1440px] flex-col xl:flex-row">
        {/* Pannello storico conversazioni dedicato alla sola pagina Chat */}
        {historyDrawerOpen && (
          <>
            <aside
              aria-label="Storico conversazioni chat"
              className="hidden lg:block lg:w-[272px] lg:shrink-0 lg:border-r lg:border-[#ECE9F8] h-full overflow-hidden"
            >
              <ConversationSidebar
                conversations={conversations}
                activeId={activeConvId}
                onSelect={(id) => {
                  setActiveConvId(id);
                  navigate(`/chat/${id}`);
                }}
                onNewChat={() => void handleNewChat()}
                onDelete={(id) => void handleDeleteChat(id)}
                onClose={() => setHistoryDrawerOpen(false)}
              />
            </aside>
            <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true">
              <div
                className="fixed inset-0 bg-[#171630]/30 backdrop-blur-[2px]"
                onClick={() => setHistoryDrawerOpen(false)}
              />
              <div className="relative z-10 h-full w-[288px] max-w-[85vw] shadow-2xl">
                <ConversationSidebar
                  conversations={conversations}
                  activeId={activeConvId}
                  onSelect={(id) => {
                    setActiveConvId(id);
                    navigate(`/chat/${id}`);
                    setHistoryDrawerOpen(false);
                  }}
                  onNewChat={() => {
                    void handleNewChat();
                    setHistoryDrawerOpen(false);
                  }}
                  onDelete={(id) => void handleDeleteChat(id)}
                  onClose={() => setHistoryDrawerOpen(false)}
                />
              </div>
            </div>
          </>
        )}
        {/* Colonna centrale: timeline chat + composer fisso in basso */}
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          {/* Selettore repository e pannello sessione/agenti collassabile su mobile/tablet (< xl) */}
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EFEBFB] bg-white/80 px-4 py-2 xl:hidden">
            <label className="flex items-center gap-1.5 text-[12px] text-[#4C476D] sm:hidden flex-1 min-w-[160px]">
              <FolderGit2 className="h-4 w-4 text-[#6D4BE8] shrink-0" />
              <select
                aria-label="Repository mobile"
                value={conversation?.project_id || ""}
                onChange={(e) => void handleProjectChange(e.target.value)}
                className="bg-transparent font-medium text-[#1D1B38] focus:outline-none flex-1 truncate"
              >
                <option value="">Nessun repository</option>
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>

            <button
              type="button"
              onClick={() => setMobilePanelOpen((v) => !v)}
              aria-expanded={mobilePanelOpen}
              className="ml-auto inline-flex items-center gap-1.5 rounded-xl border border-[#E4DFF8] bg-[#F7F5FF] px-3 py-1.5 text-[12px] font-semibold text-[#5837D4] hover:bg-[#EFEAFF] transition"
            >
              <Layers className="h-3.5 w-3.5" />
              <span>Sessione e Agenti</span>
              {mobilePanelOpen ? (
                <ChevronUp className="h-3.5 w-3.5" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" />
              )}
            </button>
          </div>

          {mobilePanelOpen && (
            <div className="max-h-[45vh] overflow-y-auto border-b border-[#E6E1F8] bg-[#FAF9FF] p-4 space-y-3 xl:hidden">
              <SessionStatsCard
                session={session}
                onOpenPatch={
                  session.latestRunId && session.patchArtifactId
                    ? () => void handleOpenPatch(session.latestRunId!)
                    : undefined
                }
              />
              <AgentParticipantsCard agentStates={session.agentStates} title="Agenti" />
            </div>
          )}

          <div className="flex-1 overflow-y-auto px-4 py-5 sm:px-7">
            {(error || actionError) && (
              <ErrorNotice
                message={actionError || error || ""}
                onRetry={activeConvId ? () => void refreshTimeline(activeConvId) : undefined}
                className="mb-4"
              />
            )}

            {loading && events.length === 0 ? (
              <div className="space-y-4 py-6">
                <div className="h-16 w-2/3 animate-pulse rounded-2xl bg-[#EFEAFF]/70 ml-auto" />
                <div className="h-28 w-4/5 animate-pulse rounded-2xl bg-white border border-[#ECE8F8]" />
              </div>
            ) : events.length === 0 ? (
              <div className="mx-auto max-w-2xl py-6">
                <div className="rounded-3xl border border-[#E7E2FA] bg-white p-6 shadow-card">
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-[#EFEAFF] text-[#6D4BE8]">
                      <Sparkles className="h-5 w-5" />
                    </div>
                    <div>
                      <h2 className="text-[17px] font-bold text-[#171630]">
                        Avvia una sessione multi-agente
                      </h2>
                      <p className="text-[13px] text-[#69658A]">
                        Scrivi una richiesta di programmazione oppure prova uno degli scenari dimostrativi offline.
                      </p>
                    </div>
                  </div>

                  <div className="mt-5 grid gap-3 sm:grid-cols-3">
                    {DEMO_SCENARIOS.map((sc) => (
                      <button
                        key={sc.title}
                        type="button"
                        onClick={() => void runDemoScenario(sc)}
                        className="flex flex-col items-start rounded-2xl border border-[#E9E4FA] bg-[#FAF9FF] p-3.5 text-left hover:border-[#C7B6FB] hover:bg-[#F3EEFF] transition"
                      >
                        <span className="text-[13px] font-bold text-[#1C1938] leading-snug">
                          {sc.title}
                        </span>
                        <span className="mt-1.5 text-[11.5px] text-[#68638A] leading-snug">
                          {sc.subtitle}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <MessageList
                events={events}
                streamingDrafts={streamingDrafts}
                activeActor={session.activeActor}
                isRunning={session.isRunning}
                onOpenPatch={(rid) => void handleOpenPatch(rid)}
                onRequestRefinement={(rid) => void handleRequestRefinement(rid)}
                refiningRunId={refiningRunId}
                showTechnicalTimeline={showTechTimeline}
              />
            )}
          </div>

          {/* Composer fisso in basso */}
          <div className="shrink-0 border-t border-[#ECE9F8] bg-[#FAFAFE]/95 px-4 py-3.5 sm:px-7">
            <ChatComposer
              debateMode={debateMode}
              onDebateModeChange={setDebateMode}
              forceVerification={forceVerification}
              onForceVerificationChange={setForceVerification}
              isRunning={session.isRunning}
              submitting={submitting}
              hasProject={Boolean(conversation?.project_id)}
              onSend={(content) => handleSend(content)}
              onStop={handleStop}
            />
          </div>
        </div>

        {/* Colonna destra desktop: Sessione + Agenti fedele al mockup 01_chat_principale.webp */}
        <aside
          aria-label="Dettagli sessione e stato agenti"
          className="hidden xl:block xl:w-[308px] xl:shrink-0 xl:border-l xl:border-[#ECE9F8] bg-[#FAF9FF]/60 xl:p-5 space-y-4 xl:overflow-y-auto"
        >
          <SessionStatsCard
            session={session}
            onOpenPatch={
              session.latestRunId && session.patchArtifactId
                ? () => void handleOpenPatch(session.latestRunId!)
                : undefined
            }
          />
          <AgentParticipantsCard agentStates={session.agentStates} title="Agenti" />

          <div className="rounded-2xl border border-[#EAE5FA] bg-white p-3.5 text-[12px] text-[#666287]">
            <label className="flex items-center justify-between gap-2 cursor-pointer">
              <span className="font-medium text-[#3A365D]">Mostra traccia eventi tecnici</span>
              <input
                type="checkbox"
                checked={showTechTimeline}
                onChange={(e) => setShowTechTimeline(e.target.checked)}
                className="h-4 w-4 rounded accent-[#6D4BE8]"
              />
            </label>
          </div>
        </aside>
      </div>

      <PatchDiffPanel
        patch={activePatch}
        patches={activePatches}
        loading={patchLoading}
        open={patchDrawerOpen}
        onClose={() => setPatchDrawerOpen(false)}
      />
    </AppShell>
  );
};
