import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import * as apiClient from "../api/client";
import { ChatPage } from "../pages/ChatPage";
import { ExperimentsPage } from "../pages/ExperimentsPage";
import { ReplayPage } from "../pages/ReplayPage";
import type {
  ConversationOut,
  ExperimentDetailOut,
  ExperimentOut,
  RunSummaryOut,
  TimelineResponse,
} from "../types/api";

afterEach(() => {
  vi.restoreAllMocks();
});

const EMPTY_DIST = {
  direct: 0,
  debate_judge: 0,
  debate_judge_verify: 0,
  simulate_judge: 0,
  verification_fallbacks: 0,
};

function makeRun(overrides: Partial<RunSummaryOut>): RunSummaryOut {
  return {
    id: "run_default",
    origin: "chat",
    is_demo_provider: true,
    conversation_id: null,
    user_message_id: null,
    project_id: null,
    experiment_id: null,
    dataset_id: null,
    dataset_item_id: null,
    task_prompt: "Task di test",
    debate_mode: "never",
    force_verification: false,
    max_refinement_cycles: 0,
    refinement_count: 0,
    configured_strategy: "direct",
    requested_strategy: "direct",
    selected_strategy: "direct",
    fallback_reason: null,
    condition_code: "A",
    router_mode: "hybrid_default",
    status: "completed",
    provider: "mock",
    model: "mock-v1",
    measurement_source: "mock",
    input_tokens: 100,
    output_tokens: 50,
    total_tokens: 150,
    cost_usd: null,
    latency_ms: 120,
    total_rounds: 0,
    ground_truth: null,
    predicted_correctness: null,
    evaluation_method: "none",
    evaluation_details: null,
    error: null,
    started_at: "2026-01-01T10:00:00Z",
    ended_at: "2026-01-01T10:00:01Z",
    ...overrides,
  };
}

describe("Chat vs Experiments UI Isolation Acceptance Flow", () => {
  it("keeps Chat manual history isolated from Experiments batches and surfaces failed batches + Replay origin filters", async () => {
    const user = userEvent.setup();
    const { api } = apiClient;

    Element.prototype.scrollIntoView = vi.fn();
    vi.spyOn(apiClient, "subscribeConversationSSE").mockImplementation(() => () => {});

    let conversations: ConversationOut[] = [];
    const timelines: Record<string, TimelineResponse> = {};
    let experiments: ExperimentOut[] = [
      {
        id: "exp_failed_1",
        comparison_group_id: null,
        name: "Batch fallito provider",
        dataset_id: "ds_1",
        dataset_name: "Demo Coding",
        strategy: "direct",
        condition_code: "A",
        router_mode: "hybrid_default",
        max_items: 2,
        max_refinement_cycles: 0,
        status: "failed",
        provider: "mock",
        is_demo_provider: true,
        model: "mock-v1",
        total_items: 2,
        completed_items: 2,
        succeeded_items: 0,
        failed_items: 2,
        cancelled_items: 0,
        evaluated_items: 0,
        accuracy: null,
        evaluation_method: "none",
        avg_tokens: 0,
        total_cost_usd: null,
        cost_source: "mock",
        avg_latency_ms: 50,
        median_latency_ms: 50,
        p95_latency_ms: 50,
        router_distribution: EMPTY_DIST,
        error: "Tutti i 2 task sono falliti (es. MockProvider error).",
        created_at: "2026-01-01T10:00:00Z",
        ended_at: "2026-01-01T10:00:05Z",
      },
    ];
    const expDetails: Record<string, ExperimentDetailOut> = {
      exp_failed_1: {
        experiment: experiments[0],
        runs: [
          makeRun({
            id: "run_exp_fail_1",
            experiment_id: "exp_failed_1",
            dataset_id: "ds_1",
            dataset_item_id: "item_1",
            origin: "experiment",
            status: "failed",
            error: "Errore simulato",
          }),
        ],
      },
    };

    vi.spyOn(api, "getProjects").mockResolvedValue([]);
    vi.spyOn(api, "listDatasets").mockResolvedValue([
      {
        id: "ds_1",
        name: "Demo Coding",
        description: "Demo",
        source_format: "demo",
        has_ground_truth: true,
        item_count: 5,
        has_executable_tests: true,
        is_demo: true,
        created_at: "2026-01-01T09:00:00Z",
      },
    ]);
    vi.spyOn(api, "listConversations").mockImplementation(async () => [...conversations]);
    vi.spyOn(api, "createConversation").mockImplementation(async (body) => {
      const c: ConversationOut = {
        id: "conv_manual_1",
        project_id: body.project_id ?? null,
        project_name: null,
        title: body.title ?? "Nuova sessione",
        default_debate_mode: body.default_debate_mode ?? "auto",
        last_strategy: null,
        last_run_status: null,
        message_count: 0,
        created_at: "2026-01-01T10:01:00Z",
        updated_at: "2026-01-01T10:01:00Z",
      };
      conversations = [c];
      timelines[c.id] = { conversation: c, events: [], runs: [], last_seq: 0 };
      return c;
    });
    vi.spyOn(api, "getTimeline").mockImplementation(async (id) => timelines[id]);
    vi.spyOn(api, "sendMessage").mockImplementation(async (convId, payload) => {
      const tl = timelines[convId];
      const n = tl.runs.length + 1;
      const runId = `run_chat_${n}`;
      const seqBase = tl.last_seq;
      tl.events.push(
        {
          id: `evt_u_${n}`,
          seq: seqBase + 1,
          conversation_id: convId,
          run_id: runId,
          message_id: `m_u_${n}`,
          type: "user_message",
          actor: "user",
          timestamp: "2026-01-01T10:02:00Z",
          payload: { text: payload.content },
          is_demo: true,
        },
        {
          id: `evt_a_${n}`,
          seq: seqBase + 2,
          conversation_id: convId,
          run_id: runId,
          message_id: `m_a_${n}`,
          type: "final_response",
          actor: "assistant",
          timestamp: "2026-01-01T10:02:01Z",
          payload: { text: `Risposta manuale #${n}` },
          is_demo: true,
        }
      );
      tl.last_seq = seqBase + 2;
      tl.runs.push(
        makeRun({
          id: runId,
          conversation_id: convId,
          experiment_id: null,
          origin: "chat",
          task_prompt: payload.content,
          debate_mode: payload.debate_mode,
        })
      );
      tl.conversation.message_count = tl.runs.length * 2;
      conversations[0].message_count = tl.runs.length * 2;
      return { message_id: `m_u_${n}`, run_id: runId, status: "queued" };
    });
    vi.spyOn(api, "listExperiments").mockImplementation(async () => [...experiments]);
    vi.spyOn(api, "listComparisons").mockResolvedValue([]);
    vi.spyOn(api, "getExperiment").mockImplementation(async (id) => expDetails[id]);
    vi.spyOn(api, "createExperiment").mockImplementation(async (payload) => {
      const exp: ExperimentOut = {
        id: "exp_new_2",
        comparison_group_id: null,
        name: payload.name,
        dataset_id: payload.dataset_id,
        dataset_name: "Demo Coding",
        strategy: payload.strategy,
        condition_code: "D",
        router_mode: payload.router_mode ?? "hybrid_default",
        max_items: 2,
        max_refinement_cycles: 0,
        status: "completed",
        provider: "mock",
        is_demo_provider: true,
        model: "mock-v1",
        total_items: 2,
        completed_items: 2,
        succeeded_items: 2,
        failed_items: 0,
        cancelled_items: 0,
        evaluated_items: 2,
        accuracy: 100,
        evaluation_method: "unit_tests",
        avg_tokens: 300,
        total_cost_usd: null,
        cost_source: "mock",
        avg_latency_ms: 140,
        median_latency_ms: 140,
        p95_latency_ms: 150,
        router_distribution: { ...EMPTY_DIST, direct: 1, debate_judge: 1 },
        error: null,
        created_at: "2026-01-01T10:03:00Z",
        ended_at: "2026-01-01T10:03:05Z",
      };
      experiments = [exp, ...experiments];
      expDetails[exp.id] = {
        experiment: exp,
        runs: [
          makeRun({
            id: "run_exp_ok_1",
            experiment_id: exp.id,
            dataset_id: "ds_1",
            dataset_item_id: "item_a",
            origin: "experiment",
            task_prompt: "Batch task A",
            debate_mode: "auto",
            configured_strategy: "adaptive",
            condition_code: "D",
            selected_strategy: "direct",
            predicted_correctness: true,
            evaluation_method: "unit_tests",
          }),
          makeRun({
            id: "run_exp_ok_2",
            experiment_id: exp.id,
            dataset_id: "ds_1",
            dataset_item_id: "item_b",
            origin: "experiment",
            task_prompt: "Batch task B",
            debate_mode: "auto",
            configured_strategy: "adaptive",
            condition_code: "D",
            selected_strategy: "debate_judge",
            predicted_correctness: true,
            evaluation_method: "unit_tests",
          }),
        ],
      };
      return exp;
    });

    // 1. Apri ChatPage e verifica che non ci siano controlli batch e che lo storico sia pulito
    const chatRender = render(
      <MemoryRouter initialEntries={["/chat"]}>
        <Routes>
          <Route path="/chat" element={<ChatPage health={null} />} />
          <Route path="/chat/:conversationId" element={<ChatPage health={null} />} />
        </Routes>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText("Chat multi-agente")).toBeInTheDocument());
    expect(screen.queryByText("Batch fallito provider")).not.toBeInTheDocument();
    expect(screen.queryByText("Protocollo appaiato")).not.toBeInTheDocument();

    // Invia messaggio manuale in Chat
    const textarea = screen.getByPlaceholderText(/Scrivi un messaggio/i);
    await user.type(textarea, "Scrivi funzione BFS manuale");
    await user.click(screen.getByRole("button", { name: /Invia/i }));
    await waitFor(() => expect(api.sendMessage).toHaveBeenCalledTimes(1));
    chatRender.unmount();

    // 2. Apri ExperimentsPage: mostra batch fallito con errore esplicito e consente lancio nuovo batch
    const expRender = render(
      <MemoryRouter initialEntries={["/experiments/exp_failed_1"]}>
        <Routes>
          <Route path="/experiments" element={<ExperimentsPage health={null} />} />
          <Route path="/experiments/:experimentId" element={<ExperimentsPage health={null} />} />
        </Routes>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getAllByText("Batch fallito provider").length).toBeGreaterThan(0));
    expect(screen.getAllByText(/Tutti i 2 task sono falliti/i).length).toBeGreaterThan(0);
    expect(screen.queryByText("Scrivi funzione BFS manuale")).not.toBeInTheDocument();

    // Lancia un nuovo batch singolo (seleziona tab Singola strategia -> Avvia batch)
    await user.click(screen.getByRole("button", { name: /Singola strategia/i }));
    await user.click(screen.getByRole("button", { name: /Avvia batch/i }));
    await waitFor(() => expect(api.createExperiment).toHaveBeenCalledTimes(1));
    expRender.unmount();

    // 3. Ricarica ChatPage su conv_manual_1: contiene SOLO il turno manuale, zero run batch
    const chatReload = render(
      <MemoryRouter initialEntries={["/chat/conv_manual_1"]}>
        <Routes>
          <Route path="/chat/:conversationId" element={<ChatPage health={null} />} />
        </Routes>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText("Scrivi funzione BFS manuale")).toBeInTheDocument());
    expect(screen.getByText("Risposta manuale #1")).toBeInTheDocument();
    expect(screen.queryByText("run_exp_ok_1")).not.toBeInTheDocument();
    expect(screen.queryByText("Batch fallito provider")).not.toBeInTheDocument();
    chatReload.unmount();

    // 4. Apri ReplayPage: filtra per origine e provider e distingue Chat vs Esperimenti
    vi.spyOn(api, "listRuns").mockResolvedValue([
      ...timelines["conv_manual_1"].runs,
      ...expDetails["exp_new_2"].runs,
    ]);
    vi.spyOn(api, "getRunReplay").mockResolvedValue({
      run: timelines["conv_manual_1"].runs[0],
      origin: "chat",
      conversation_title: "Nuova sessione",
      total_events: 0,
      events: [],
    });

    render(
      <MemoryRouter initialEntries={["/replay"]}>
        <Routes>
          <Route path="/replay" element={<ReplayPage health={null} />} />
        </Routes>
      </MemoryRouter>
    );
    await waitFor(() => expect(screen.getByText(/Replay storico/i)).toBeInTheDocument());
    expect(screen.getByLabelText("Filtra replay per origine")).toBeInTheDocument();
    expect(screen.getByLabelText("Filtra replay per provider")).toBeInTheDocument();
    expect(screen.getAllByText(/\[CHAT\]/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\[EXP\]/i).length).toBeGreaterThan(0);
  });
});
