import React, { useEffect, useMemo, useRef } from "react";
import type { StreamingDraft } from "../../hooks/useConversationStream";
import type { RunEventOut } from "../../types/api";
import { ErrorNotice } from "../common/ErrorNotice";
import { AgentStatusIndicator } from "./AgentStatusIndicator";
import { DebateStartCard } from "./DebateStartCard";
import { FinalAnswerCard } from "./FinalAnswerCard";
import { JudgeVerdictCard } from "./JudgeVerdictCard";
import { MessageBubble } from "./MessageBubble";
import { RoutingDecisionCard } from "./RoutingDecisionCard";
import { RunTimeline } from "./RunTimeline";
import { VerificationResultCard } from "./VerificationResultCard";

interface MessageListProps {
  events: RunEventOut[];
  streamingDrafts: Record<string, StreamingDraft>;
  activeActor: string | null;
  isRunning: boolean;
  onOpenPatch: (runId: string) => void;
  onRequestRefinement?: (runId: string) => void;
  refiningRunId?: string | null;
  showTechnicalTimeline?: boolean;
}

export const MessageList: React.FC<MessageListProps> = ({
  events,
  streamingDrafts,
  activeActor,
  isRunning,
  onOpenPatch,
  onRequestRefinement,
  refiningRunId = null,
  showTechnicalTimeline = false,
}) => {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [events.length, Object.keys(streamingDrafts).length, isRunning]);

  // Mappa per runId metadati ausiliari (difficoltà, patch files) da mostrare nelle card pertinenti
  const runMeta = useMemo(() => {
    const map: Record<
      string,
      {
        difficulty: string | null;
        difficultyReason: string | null;
        patchStatus: string | null;
        patchFilesCount: number;
        hasPatch: boolean;
        hasRefinement: boolean;
        debateParticipants: string[];
      }
    > = {};

    for (const evt of events) {
      if (!map[evt.run_id]) {
        map[evt.run_id] = {
          difficulty: null,
          difficultyReason: null,
          patchStatus: null,
          patchFilesCount: 0,
          hasPatch: false,
          hasRefinement: false,
          debateParticipants: [],
        };
      }
      const entry = map[evt.run_id];
      if (evt.type === "difficulty_estimated") {
        entry.difficulty = String(evt.payload.difficulty || "");
        entry.difficultyReason = String(evt.payload.reason || "");
      } else if (evt.type === "patch_proposed") {
        entry.hasPatch = true;
        entry.patchFilesCount = Number(evt.payload.files_changed || 0);
      } else if (evt.type === "refinement_started") {
        entry.hasRefinement = true;
      } else if (evt.type === "patch_analyzed") {
        entry.patchStatus = String(evt.payload.status || "");
        if (typeof evt.payload.files_changed === "number" && evt.payload.files_changed > 0) {
          entry.patchFilesCount = evt.payload.files_changed;
        }
      } else if (evt.type === "debate_round_started" && Number(evt.payload.round_index) === 1) {
        entry.debateParticipants = Array.isArray(evt.payload.participants)
          ? (evt.payload.participants as string[])
          : [];
      }
    }
    return map;
  }, [events]);

  const draftList = Object.values(streamingDrafts);

  return (
    <div
      role="log"
      aria-label="Cronologia conversazione multi-agente"
      className="flex flex-col gap-5 pb-4"
    >
      {events.map((evt) => {
        const meta = runMeta[evt.run_id];
        const p = evt.payload;

        if (evt.type === "user_message") {
          return (
            <MessageBubble
              key={evt.id}
              actor="user"
              displayName="Tu"
              text={String(p.text || "")}
              timestamp={evt.timestamp}
            />
          );
        }

        if (evt.type === "agent_message_completed" || evt.type === "reviewer_message") {
          if (evt.actor === "assistant") return null; // Reso da final_response
          const filesCount = evt.actor === "coding_agent" && meta?.hasPatch ? meta.patchFilesCount : 0;
          return (
            <MessageBubble
              key={evt.id}
              actor={evt.actor}
              displayName={typeof p.display_name === "string" ? p.display_name : undefined}
              text={String(p.text || "")}
              timestamp={evt.timestamp}
              roundIndex={typeof p.round_index === "number" ? p.round_index : undefined}
              isDemo={evt.is_demo}
              patchFilesCount={filesCount}
              onOpenPatch={filesCount > 0 ? () => onOpenPatch(evt.run_id) : undefined}
            />
          );
        }

        if (evt.type === "route_selected") {
          return (
            <RoutingDecisionCard
              key={evt.id}
              runId={evt.run_id}
              timestamp={evt.timestamp}
              difficulty={
                meta?.difficulty ||
                (typeof (p.inputs as Record<string, unknown> | undefined)?.difficulty === "string"
                  ? String((p.inputs as Record<string, unknown>).difficulty)
                  : null)
              }
              difficultyReason={meta?.difficultyReason}
              strategy={String(p.strategy || "direct")}
              reason={String(p.reason || "")}
              patchStatus={meta?.patchStatus}
              filesChanged={meta?.patchFilesCount || 0}
              userOverride={typeof p.user_override === "string" ? p.user_override : undefined}
            />
          );
        }

        if (evt.type === "debate_round_started" && Number(p.round_index) === 1) {
          const participants = Array.isArray(p.participants)
            ? (p.participants as string[])
            : ["coding_agent", "reviewer_a", "reviewer_b", "judge"];
          return <DebateStartCard key={evt.id} runId={evt.run_id} participants={participants} />;
        }

        if (evt.type === "verification_result") {
          return (
            <div key={evt.id} className="pl-0 sm:pl-12 max-w-[728px]">
              <VerificationResultCard
                status={String(p.status || "unavailable")}
                command={typeof p.command === "string" ? p.command : null}
                reason={typeof p.reason === "string" ? p.reason : null}
                output={typeof p.output === "string" ? p.output : null}
              />
            </div>
          );
        }

        if (evt.type === "judge_decision") {
          return (
            <div key={evt.id} className="pl-0 sm:pl-12 max-w-[728px]">
              <JudgeVerdictCard
                verdict={String(p.verdict || "uncertain")}
                summary={String(p.summary || "")}
                issues={Array.isArray(p.issues) ? (p.issues as string[]) : []}
                suggestedAction={
                  typeof p.suggested_action === "string" ? p.suggested_action : null
                }
                onRequestRefinement={
                  onRequestRefinement && !isRunning
                    ? () => onRequestRefinement(evt.run_id)
                    : undefined
                }
                refining={refiningRunId === evt.run_id}
                hasRefinement={Boolean(meta?.hasRefinement)}
              />
            </div>
          );
        }

        if (evt.type === "final_response") {
          return (
            <div key={evt.id} className="pl-0 sm:pl-12 max-w-[728px]">
              <FinalAnswerCard
                text={String(p.text || "")}
                strategy={typeof p.strategy === "string" ? p.strategy : null}
                debateExecuted={Boolean(p.debate_executed)}
                hasPatch={Boolean(p.patch_artifact_id) || Boolean(meta?.hasPatch)}
                onOpenPatch={() => onOpenPatch(evt.run_id)}
              />
            </div>
          );
        }

        if (evt.type === "run_failed") {
          return (
            <div key={evt.id} className="pl-0 sm:pl-12 max-w-[728px]">
              <ErrorNotice
                title="Esecuzione interrotta per errore"
                message={String(p.error || "Errore durante l'elaborazione della richiesta.")}
              />
            </div>
          );
        }

        if (evt.type === "run_cancelled") {
          return (
            <div
              key={evt.id}
              className="self-center rounded-full border border-[#E5E1F6] bg-[#F5F3FC] px-4 py-1.5 text-[12.5px] font-medium text-[#5A557D]"
            >
              Esecuzione annullata dall&apos;utente — stato salvato come interrotto.
            </div>
          );
        }

        return null;
      })}

      {/* Draft live in streaming */}
      {draftList.map((draft) => (
        <MessageBubble
          key={`draft_${draft.messageId}`}
          actor={draft.actor}
          displayName={draft.displayName}
          text={draft.text}
          timestamp={draft.timestamp}
          roundIndex={draft.roundIndex}
          isStreaming
        />
      ))}

      <AgentStatusIndicator activeActor={activeActor} isRunning={isRunning} />

      {showTechnicalTimeline && events.length > 0 && <RunTimeline events={events} />}

      <div ref={bottomRef} />
    </div>
  );
};
