import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StrategyCanvas } from "./StrategyCanvas";
import type { GrowthStrategy, Project } from "../types";

vi.mock("../lib/api", () => ({
  listStrategies: vi.fn(),
  createStrategy: vi.fn(),
  deleteStrategy: vi.fn(),
  transitionStrategy: vi.fn(),
}));

// Keep drawer/modal children out of scope — they have their own coverage.
vi.mock("./StrategyDrawer", () => ({ StrategyDrawer: () => null }));
vi.mock("./StrategyTransitionModal", () => ({ StrategyTransitionModal: () => null }));

import { createStrategy, listStrategies } from "../lib/api";

const project: Project = {
  id: "p1", name: "Proj", slug: "proj", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const strategy: GrowthStrategy = {
  id: "st-1", project_id: "p1", name: "SMB Acquisition",
  slug: "smb-acquisition", description: null,
  strategic_vision: "Become the default tool for SMBs",
  target_audience: "Small business owners",
  strategic_constraints: null, budget_envelope: null,
  currency: "USD", time_horizon: "medium_term",
  status: "active", metadata: null,
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

function renderCanvas() {
  return render(
    <StrategyCanvas projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />,
  );
}

describe("StrategyCanvas", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders strategy cards with status", async () => {
    vi.mocked(listStrategies).mockResolvedValue({ items: [strategy], total: 1 });
    renderCanvas();
    await waitFor(() =>
      expect(screen.getByText("SMB Acquisition")).toBeInTheDocument());
    expect(screen.getAllByText("Active").length).toBeGreaterThan(0);
    expect(screen.getByText(/Small business owners/)).toBeInTheDocument();
  });

  it("shows empty state when the project has no strategies", async () => {
    vi.mocked(listStrategies).mockResolvedValue({ items: [], total: 0 });
    renderCanvas();
    await waitFor(() =>
      expect(screen.getByText(/No strategies yet/)).toBeInTheDocument());
  });

  it("surfaces API errors", async () => {
    vi.mocked(listStrategies).mockRejectedValue(new Error("strategies backend down"));
    renderCanvas();
    await waitFor(() =>
      expect(screen.getByText(/strategies backend down/)).toBeInTheDocument());
  });

  it("filters strategies by status", async () => {
    vi.mocked(listStrategies).mockResolvedValue({ items: [strategy], total: 1 });
    renderCanvas();
    await waitFor(() =>
      expect(screen.getByText("SMB Acquisition")).toBeInTheDocument());
    // click the "Draft" status pill → active strategy disappears
    await userEvent.click(screen.getByRole("button", { name: "Draft" }));
    await waitFor(() =>
      expect(screen.queryByText("SMB Acquisition")).not.toBeInTheDocument());
  });

  it("creates a strategy via the modal form", async () => {
    vi.mocked(listStrategies).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(createStrategy).mockResolvedValue(strategy);
    renderCanvas();
    await waitFor(() =>
      expect(screen.getByText(/No strategies yet/)).toBeInTheDocument());
    await userEvent.click(screen.getAllByRole("button", { name: /New strategy/ })[0]);
    await userEvent.type(screen.getByLabelText(/Strategy name/i), "New Growth Bet");
    await userEvent.type(screen.getByLabelText(/Strategic vision/i), "Win the mid-market");
    await userEvent.type(screen.getByLabelText(/Target audience/i), "Ops leaders");
    const horizon = document.getElementById("cs-horizon") as HTMLSelectElement;
    await userEvent.selectOptions(horizon, "medium_term");
    await userEvent.click(screen.getByRole("button", { name: /Create strategy/ }));
    await waitFor(() =>
      expect(createStrategy).toHaveBeenCalledWith("p1", expect.objectContaining({
        name: "New Growth Bet",
        strategic_vision: "Win the mid-market",
        target_audience: "Ops leaders",
        time_horizon: "medium_term",
      })));
  });
});
