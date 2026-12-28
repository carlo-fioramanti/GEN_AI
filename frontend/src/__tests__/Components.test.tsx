import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { FinalAnswerCard } from "../components/chat/FinalAnswerCard";
import { JudgeVerdictCard } from "../components/chat/JudgeVerdictCard";
import { RoutingDecisionCard } from "../components/chat/RoutingDecisionCard";
import { VerificationResultCard } from "../components/chat/VerificationResultCard";
import { SafeMarkdown } from "../components/common/SafeMarkdown";
import { DebateRoundAccordion } from "../components/debate/DebateRoundAccordion";

describe("Core AgentDebate UI Components", () => {
  it("renders RoutingDecisionCard with Analisi task, Decisione router and expandable details", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RoutingDecisionCard
          runId="run_abc"
          timestamp="2026-12-21T10:24:00Z"
          difficulty="medium"
          difficultyReason="Algoritmo BFS con cicli"
          strategy="debate_judge"
          reason="Difficoltà stimata media."
          patchStatus="not_applicable"
          userOverride="auto"
        />
      </MemoryRouter>
    );

    expect(screen.getByText("Analisi task")).toBeInTheDocument();
    expect(screen.getByText("Decisione router")).toBeInTheDocument();
    expect(screen.getByText("Media")).toBeInTheDocument();
    expect(screen.getByText("Attiva dibattito")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Apri dettagli/i })).toHaveAttribute(
      "href",
      "/debates/run_abc"
    );

    await user.click(screen.getByRole("button", { name: /Dettagli/i }));
    expect(screen.getByText(/Non applicabile \(richiesta senza repository\)/i)).toBeInTheDocument();
  });

  it("collapses and expands DebateRoundAccordion without losing messages", async () => {
    const user = userEvent.setup();
    render(
      <DebateRoundAccordion
        totalRounds={2}
        round={{
          round_index: 1,
          title: "Proposte e prime valutazioni",
          status: "completed",
          participants: ["coding_agent", "reviewer_a"],
          messages: [
            {
              event_id: "e1",
              message_id: "m1",
              actor: "coding_agent",
              display_name: "Agente Code",
              text: "Propongo di usare BFS.",
              timestamp: "2026-12-21T10:25:00Z",
              is_demo: true,
            },
          ],
        }}
      />
    );

    expect(screen.getByText(/Round 1 — Proposte e prime valutazioni/i)).toBeInTheDocument();
    expect(screen.getByText("Propongo di usare BFS.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Round 1/i }));
    expect(screen.queryByText("Propongo di usare BFS.")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Round 1/i }));
    expect(screen.getByText("Propongo di usare BFS.")).toBeInTheDocument();
  });

  it("keeps JudgeVerdictCard and FinalAnswerCard distinct and labels direct mode honestly", async () => {
    const user = userEvent.setup();
    const onPatch = vi.fn();
    const onRefine = vi.fn();
    render(
      <>
        <JudgeVerdictCard
          verdict="changes_requested"
          summary="Manca la gestione token scaduto."
          issues={["Aggiungere TTL in login()"]}
          suggestedAction="Aggiornare login() e test"
          onRequestRefinement={onRefine}
        />
        <FinalAnswerCard
          text="Risposta diretta di Agente Code."
          strategy="direct"
          debateExecuted={false}
          hasPatch
          onOpenPatch={onPatch}
        />
      </>
    );

    expect(screen.getByTestId("judge-verdict-card")).toHaveTextContent("Modifiche richieste");
    expect(screen.getByTestId("final-answer-card")).toHaveTextContent("Nessun dibattito eseguito");

    const refineBtn = screen.getByRole("button", {
      name: /Chiedi ad Agente Code di correggere la proposta secondo il Judge/i,
    });
    await user.click(refineBtn);
    expect(onRefine).toHaveBeenCalledTimes(1);
  });

  it("displays VerificationResultCard unavailable honestly without faking passed tests", () => {
    render(
      <VerificationResultCard
        status="unavailable"
        reason="Verifica automatica disabilitata dalla configurazione server."
      />
    );
    expect(screen.getByText("Verifica non disponibile")).toBeInTheDocument();
    expect(screen.queryByText(/Test superati/i)).not.toBeInTheDocument();
  });

  it("sanitizes Markdown and does not inject executable script elements", () => {
    const { container } = render(
      <SafeMarkdown content={'Testo sicuro <script>window.__pwned=true</script> **ok**'} />
    );
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText("ok")).toBeInTheDocument();
  });
});
