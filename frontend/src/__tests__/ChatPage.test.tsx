import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api } from "../api/client";
import { ChatPage } from "../pages/ChatPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ChatPage integration", () => {
  it("renders Chat multi-agente header, debate mode selector, Sessione & Agenti panels and demo scenarios", async () => {
    vi.spyOn(api, "listConversations").mockResolvedValue([]);
    vi.spyOn(api, "getProjects").mockResolvedValue([
      {
        id: "proj_demo-auth-service",
        name: "demo-auth-service",
        description: "Demo auth",
        files_count: 3,
        has_tests: true,
        allowed: true,
      },
    ]);

    render(
      <MemoryRouter initialEntries={["/chat"]}>
        <Routes>
          <Route path="/chat" element={<ChatPage health={null} />} />
        </Routes>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Chat multi-agente")).toBeInTheDocument();
    });

    expect(screen.getByText("Sessione")).toBeInTheDocument();
    expect(screen.getAllByText("Agente Code").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Agente Research").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Agente Critic").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Agente Judge").length).toBeGreaterThan(0);

    // Switch debate mode Auto -> Mai updates header pill
    const user = userEvent.setup();
    await user.click(screen.getByRole("radio", { name: "Mai" }));
    expect(screen.getByText("Dibattito disattivato")).toBeInTheDocument();

    // Verify no hardcoded screenshot placeholders
    expect(screen.queryByText(/7\.200/)).not.toBeInTheDocument();
    expect(screen.queryByText(/≈\s*18\s*s/i)).not.toBeInTheDocument();
  });
});
