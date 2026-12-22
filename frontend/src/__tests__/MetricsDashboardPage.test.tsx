import { describe, expect, it, vi, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { api } from "../api/client";
import { MetricsDashboardPage } from "../pages/MetricsDashboardPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("MetricsDashboardPage honesty & filtering", () => {
  it("shows N/D accuracy and non-fake completion chart when no ground truth exists", async () => {
    vi.spyOn(api, "listDatasets").mockResolvedValue([]);
    vi.spyOn(api, "getMetricsSummary").mockResolvedValue({
      total_runs: 3,
      completed_runs: 3,
      failed_runs: 0,
      cancelled_runs: 0,
      accuracy: null,
      accuracy_sample_size: 0,
      accuracy_definition: "Solo dataset con ground truth",
      avg_cost_usd: null,
      total_cost_usd: null,
      cost_measurement_source: "mock",
      cost_sample_size: 0,
      avg_tokens: 450,
      tokens_measurement_source: "mock",
      avg_latency_ms: 1200,
      datasets_count: 0,
      dataset_items_count: 0,
      recent_experiments: [],
      recent_runs: [],
    });
    vi.spyOn(api, "getMetricsByStrategy").mockResolvedValue({
      has_ground_truth: false,
      metric_unit_note: "Nessun dataset con ground truth eseguito.",
      strategies: [
        {
          strategy: "direct",
          label: "Singolo",
          run_count: 1,
          completed_count: 1,
          completion_rate: 100,
          accuracy: null,
          accuracy_sample_size: 0,
          avg_cost_usd: null,
          total_cost_usd: null,
          cost_measurement_source: "mock",
          avg_tokens: 300,
          avg_latency_ms: 800,
        },
        {
          strategy: "adaptive",
          label: "Adaptiva",
          run_count: 2,
          completed_count: 2,
          completion_rate: 100,
          accuracy: null,
          accuracy_sample_size: 0,
          avg_cost_usd: null,
          total_cost_usd: null,
          cost_measurement_source: "mock",
          avg_tokens: 525,
          avg_latency_ms: 1400,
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
    expect(screen.getByText("Run completate per strategia")).toBeInTheDocument();
    // Mai mostrare cifre finte prese dai mockup
    expect(screen.queryByText("88,4%")).not.toBeInTheDocument();
    expect(screen.queryByText("1.248")).not.toBeInTheDocument();
  });

  it("displays real accuracy chart when ground truth evaluations exist", async () => {
    vi.spyOn(api, "listDatasets").mockResolvedValue([]);
    vi.spyOn(api, "getMetricsSummary").mockResolvedValue({
      total_runs: 5,
      completed_runs: 5,
      failed_runs: 0,
      cancelled_runs: 0,
      accuracy: 80.0,
      accuracy_sample_size: 5,
      accuracy_definition: "Conformità GT",
      avg_cost_usd: null,
      total_cost_usd: null,
      cost_measurement_source: "mock",
      cost_sample_size: 0,
      avg_tokens: 600,
      tokens_measurement_source: "mock",
      avg_latency_ms: 950,
      datasets_count: 1,
      dataset_items_count: 5,
      recent_experiments: [],
      recent_runs: [],
    });
    vi.spyOn(api, "getMetricsByStrategy").mockResolvedValue({
      has_ground_truth: true,
      metric_unit_note: "Accuratezza su 5 task.",
      strategies: [
        {
          strategy: "adaptive",
          label: "Adaptiva",
          run_count: 5,
          completed_count: 5,
          completion_rate: 100,
          accuracy: 80.0,
          accuracy_sample_size: 5,
          avg_cost_usd: null,
          total_cost_usd: null,
          cost_measurement_source: "mock",
          avg_tokens: 600,
          avg_latency_ms: 950,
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
    expect(screen.getByText("Accuratezza per strategia")).toBeInTheDocument();
  });
});
