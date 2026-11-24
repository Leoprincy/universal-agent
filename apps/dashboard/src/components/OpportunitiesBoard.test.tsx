import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { OpportunitiesBoard } from "./OpportunitiesBoard";
import type { Opportunity, Project } from "../types";

vi.mock("../lib/api", () => ({
  listOpportunities: vi.fn(),
  createOpportunity: vi.fn(),
  updateOpportunity: vi.fn(),
  transitionOpportunity: vi.fn(),
  deleteOpportunity: vi.fn(),
  listResearchRecords: vi.fn(),
  associateResearchToOpportunity: vi.fn(),
  getOpportunityHistory: vi.fn(),
  listAssociatedResearch: vi.fn(),
  unlinkResearch: vi.fn(),
}));

import { listOpportunities, transitionOpportunity, getOpportunityHistory, listAssociatedResearch } from "../lib/api";

const project: Project = {
  id: "p1", name: "Proj", slug: "proj", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const opp: Opportunity = {
  id: "op-1", project_id: "p1", title: "Win-back campaign",
  slug: "win-back", problem_statement: "Churned users never return",
  hypothesis: "Discount offers reactivate", proposed_mechanism: "Email + push",
  target_audience: "churned", category: "retention", status: "draft",
  estimated_impact: "high", estimated_effort: "medium",
  priority: "p1_high", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

function renderBoard() {
  return render(
    <OpportunitiesBoard projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />,
  );
}

describe("OpportunitiesBoard", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders opportunities on the board", async () => {
    vi.mocked(listOpportunities).mockResolvedValue({ items: [opp], total: 1 });
    renderBoard();
    await waitFor(() => expect(screen.getAllByText("Win-back campaign").length).toBeGreaterThan(0));
  });

  it("shows count and empty board when none exist", async () => {
    vi.mocked(listOpportunities).mockResolvedValue({ items: [], total: 0 });
    renderBoard();
    await waitFor(() => {
      const el = screen.getByText(/Showing/);
      expect(el.parentElement).toHaveTextContent("0 opportunities");
    });
  });

  it("surfaces API errors", async () => {
    vi.mocked(listOpportunities).mockRejectedValue(new Error("board backend down"));
    renderBoard();
    await waitFor(() =>
      expect(screen.getByText(/board backend down/)).toBeInTheDocument());
  });

  it("status transition calls the API through the drawer + modal", async () => {
    const user = (await import("@testing-library/user-event")).default;
    vi.mocked(listOpportunities).mockResolvedValue({ items: [opp], total: 1 });
    vi.mocked(transitionOpportunity).mockResolvedValue({ ...opp, status: "in_review" });
    vi.mocked(getOpportunityHistory).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(listAssociatedResearch).mockResolvedValue([]);
    renderBoard();
    await waitFor(() => expect(screen.getAllByText("Win-back campaign").length).toBeGreaterThan(0));
    await user.click(screen.getAllByText("Win-back campaign")[0]);
    const target = await screen.findByRole("button", { name: /Transition to in review/i });
    await user.click(target);
    await user.click(await screen.findByRole("button", { name: /Confirm Transition/i }));
    await waitFor(() =>
      expect(transitionOpportunity).toHaveBeenCalledWith(
        "p1", "op-1", expect.objectContaining({ status: "in_review" })));
  });
});
