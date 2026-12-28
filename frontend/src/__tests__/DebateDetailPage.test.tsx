import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api } from "../api/client";
import { DebateDetailPage } from "../pages/DebateDetailPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("DebateDetailPage", () => {
  it("renders real rounds, judge verdict, final answer and omits invented confidence", async () => {
    vi.spyOn(api, "getRunDebate").mockResolvedValue({
      run: {
        id: "run_1",
        conversation_id: null,
        user_message_id: null,
        project_id: null,
        experiment_id: "exp_1",
        dataset_id: "ds_1",
        task_prompt: "Trova il cammino più breve tra due nodi usando BFS.",
        debate_mode: "auto",
        force_verification: false,
        max_refinement_cycles: 0,
        refinement_count: 0,
        configured_strategy: "adaptive",
        requested_strategy: "debate_judge",
        selected_strategy: "debate_judge",
        fallback_reason: null,
        status: "completed",
        provider: "mock",
        model: "mock-deterministic-v1",
        measurement_source: "mock",
        input_tokens: 400,
        output_tokens: 300,
        total_tokens: 700,
        cost_usd: null,
        latency_ms: 1450,
        total_rounds: 2,
        ground_truth: null,
        predicted_correctness: true,
        evaluation_method: "unit_tests",
        evaluation_details: null,
        error: null,
        started_at: "2026-12-21T10:24:00Z",
        ended_at: "2026-12-21T10:24:02Z",
      },
      context_label: "Esperimento: Benchmark BFS",
      conversation_title: null,
      experiment_name: "Benchmark BFS",
      project_name: null,
      issue_difficulty: "medium",
      difficulty_reason: "Grafo non pesato",
      route_strategy: "debate_judge",
      requested_strategy: "debate_judge",
      fallback_reason: null,
      route_reason: "Difficoltà media.",
      route_signals: {},
      participants: [
        { id: "coding_agent", display_name: "Agente Code", status: "completed" },
        { id: "reviewer_a", display_name: "Agente Research", status: "completed" },
        { id: "reviewer_b", display_name: "Agente Critic", status: "completed" },
        { id: "judge", display_name: "Agente Judge", status: "completed" },
      ],
      initial_proposal: {
        event_id: "e1",
        message_id: "m1",
        actor: "coding_agent",
        display_name: "Agente Code",
        text: "Propongo BFS con deque.",
        timestamp: "2026-12-21T10:24:01Z",
        is_demo: true,
      },
      refinement_proposal: null,
      rounds: [
        {
          round_index: 1,
          title: "Valutazioni indipendenti (parallelo)",
          status: "completed",
          participants: ["reviewer_a", "reviewer_b"],
          messages: [
            {
              event_id: "e2",
              message_id: "m2",
              actor: "reviewer_a",
              display_name: "Agente Research",
              text: "BFS garantisce il cammino minimo.",
              timestamp: "2026-12-21T10:24:01Z",
              is_demo: true,
            },
          ],
        },
        {
          round_index: 2,
          title: "Validazione e convergenza",
          status: "completed",
          participants: ["reviewer_a", "reviewer_b"],
          messages: [
            {
              event_id: "e3",
              message_id: "m3",
              actor: "reviewer_b",
              display_name: "Agente Critic",
              text: "La proposta è corretta ed efficiente.",
              timestamp: "2026-12-21T10:24:02Z",
              is_demo: true,
            },
          ],
        },
      ],
      verification: null,
      judge_decision: {
        verdict: "approved",
        summary: "Usare la BFS per trovare il cammino più breve.",
        issues: [],
        suggested_action: "Procedi con BFS.",
        timestamp: "2026-12-21T10:24:02Z",
      },
      final_response: "Applica la BFS esplorando il grafo per livelli.",
      patch: null,
      patches: [],
      last_event_seq: 12,
    });

    render(
      <MemoryRouter initialEntries={["/debates/run_1"]}>
        <Routes>
          <Route path="/debates/:runId" element={<DebateDetailPage health={null} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByTestId("initial-proposal-block")).toHaveTextContent(
        "Propongo BFS con deque."
      );
    });

    expect(screen.getByText(/Round 1 — Valutazioni indipendenti/i)).toBeInTheDocument();
    expect(screen.getByText(/Round 2 — Validazione e convergenza/i)).toBeInTheDocument();
    expect(screen.getByText("Torna a Esperimenti")).toBeInTheDocument();
    expect(screen.getByText(/PASS · Test unitari \(Pass@1\)/i)).toBeInTheDocument();
    expect(screen.getByTestId("judge-verdict-card")).toHaveTextContent("Soluzione approvata");
    expect(screen.getByTestId("final-answer-card")).toHaveTextContent(
      "Applica la BFS esplorando il grafo per livelli."
    );
    expect(screen.queryByText(/Confidenza/i)).not.toBeInTheDocument();
    expect(screen.queryByText("96%")).not.toBeInTheDocument();
  });
});
