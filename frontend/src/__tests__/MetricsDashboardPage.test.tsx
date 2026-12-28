import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { api } from "../api/client";
import { MetricsDashboardPage } from "../pages/MetricsDashboardPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const EMPTY_DIST = {
  direct: 0,
  debate_judge: 0,
  debate_judge_verify: 0,
  verification_fallbacks: 0,
};

describe("MetricsDashboardPage honesty, domain filter & Pass@1", () => {
  it("shows N/D accuracy and non-fake completion chart when no ground truth exists", async () => {
    vi.spyOn(api, "listDatasets").mockResolvedValue([]);
    vi.spyOn(api, "getMetricsSummary").mockResolvedValue({
      source_filter: "experiments",
      total_runs: 3,
      experiment_runs: 3,
      chat_runs: 0,
      completed_runs: 3,
      failed_runs: 0,
      cancelled_runs: 0,
      accuracy: null,
      accuracy_sample_size: 0,
      accuracy_method: "none",
      unit_tests_accuracy: null,
      unit_tests_sample_size: 0,
      heuristic_accuracy: null,
      heuristic_sample_size: 0,
      accuracy_definition: "Solo dataset con test unitari o ground truth",
      avg_cost_usd: null,
      total_cost_usd: null,
      cost_measurement_source: "mock",
      cost_sample_size: 0,
      avg_tokens: 450,
      tokens_measurement_source: "mock",
      avg_latency_ms: 1200,
      datasets_count: 0,
      dataset_items_count: 0,
      router_distribution: { direct: 1, debate_judge: 2, debate_judge_verify: 0, verification_fallbacks: 0 },
      recent_experiments: [],
      recent_runs: [],
    });
    vi.spyOn(api, "getMetricsByStrategy").mockResolvedValue({
      source_filter: "experiments",
      has_ground_truth: false,
      accuracy_method: "none",
      metric_unit_note: "Nessun dataset valutato nel filtro corrente.",
      router_distribution: { direct: 1, debate_judge: 2, debate_judge_verify: 0, verification_fallbacks: 0 },
      strategies: [
        {
          strategy: "direct",
          label: "Singolo",
          run_count: 1,
          completed_count: 1,
          completion_rate: 100,
          accuracy: null,
          accuracy_sample_size: 0,
          evaluation_method: "none",
          avg_cost_usd: null,
          total_cost_usd: null,
          cost_measurement_source: "mock",
          avg_tokens: 300,
          avg_latency_ms: 800,
          router_distribution: { ...EMPTY_DIST, direct: 1 },
        },
        {
          strategy: "adaptive",
          label: "Adaptiva",
          run_count: 2,
          completed_count: 2,
          completion_rate: 100,
          accuracy: null,
          accuracy_sample_size: 0,
          evaluation_method: "none",
          avg_cost_usd: null,
          total_cost_usd: null,
          cost_measurement_source: "mock",
          avg_tokens: 525,
          avg_latency_ms: 1400,
          router_distribution: { ...EMPTY_DIST, debate_judge: 2 },
        },
      ],
    });

    render(
      <MemoryRouter>
        <MetricsDashboardPage health={null} />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("N/D")).toBeInTheDocument();
    });
    expect(screen.getByText("N/D (demo)")).toBeInTheDocument();
    expect(screen.getByText("Run completate per strategia configurata")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Esperimenti" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByText("88,4%")).not.toBeInTheDocument();
    expect(screen.queryByText("1.248")).not.toBeInTheDocument();
  });

  it("displays Pass@1 accuracy badge and Router effective distribution separately", async () => {
    vi.spyOn(api, "listDatasets").mockResolvedValue([]);
    vi.spyOn(api, "getMetricsSummary").mockResolvedValue({
      source_filter: "experiments",
      total_runs: 5,
      experiment_runs: 5,
      chat_runs: 0,
      completed_runs: 5,
      failed_runs: 0,
      cancelled_runs: 0,
      accuracy: 80.0,
      accuracy_sample_size: 5,
      accuracy_method: "unit_tests",
      unit_tests_accuracy: 80.0,
      unit_tests_sample_size: 5,
      heuristic_accuracy: null,
      heuristic_sample_size: 0,
      accuracy_definition: "Pass@1 reale su test unitari Python.",
      avg_cost_usd: null,
      total_cost_usd: null,
      cost_measurement_source: "mock",
      cost_sample_size: 0,
      avg_tokens: 600,
      tokens_measurement_source: "mock",
      avg_latency_ms: 950,
      datasets_count: 1,
      dataset_items_count: 5,
      router_distribution: { direct: 2, debate_judge: 3, debate_judge_verify: 0, verification_fallbacks: 1 },
      recent_experiments: [],
      recent_runs: [],
    });
    vi.spyOn(api, "getMetricsByStrategy").mockResolvedValue({
      source_filter: "experiments",
      has_ground_truth: true,
      accuracy_method: "unit_tests",
      metric_unit_note: "Raggruppato per strategia configurata (Pass@1).",
      router_distribution: { direct: 2, debate_judge: 3, debate_judge_verify: 0, verification_fallbacks: 1 },
      strategies: [
        {
          strategy: "adaptive",
          label: "Adaptiva",
          run_count: 5,
          completed_count: 5,
          completion_rate: 100,
          accuracy: 80.0,
          accuracy_sample_size: 5,
          evaluation_method: "unit_tests",
          avg_cost_usd: null,
          total_cost_usd: null,
          cost_measurement_source: "mock",
          avg_tokens: 600,
          avg_latency_ms: 950,
          router_distribution: { direct: 2, debate_judge: 3, debate_judge_verify: 0, verification_fallbacks: 1 },
        },
      ],
    });

    render(
      <MemoryRouter>
        <MetricsDashboardPage health={null} />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("80,0%")).toBeInTheDocument();
    });
    expect(screen.getByText("Pass@1 (Test unitari)")).toBeInTheDocument();
    expect(screen.getByText("Accuratezza per strategia configurata")).toBeInTheDocument();
    expect(screen.getByText("Distribuzione effettiva delle decisioni del Router")).toBeInTheDocument();
  });
});
