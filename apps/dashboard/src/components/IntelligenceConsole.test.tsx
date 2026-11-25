import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { IntelligenceConsole } from "./IntelligenceConsole";
import type { IntelligenceRun, Project } from "../types";

vi.mock("../lib/api", () => ({
  listIntelligenceRuns: vi.fn(),
  createIntelligenceRun: vi.fn(),
  getIntelligenceRun: vi.fn(),
  cancelIntelligenceRun: vi.fn(),
  getIntelligenceUsage: vi.fn(),
}));

import {
  getIntelligenceUsage,
  listIntelligenceRuns,
} from "../lib/api";

const project: Project = {
  id: "p1", name: "Proj", slug: "proj", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const run: IntelligenceRun = {
  id: "run-12345678-aaaa", project_id: "p1",
  objective: "Grow weekly active users", autonomy_level: 1,
  provider: "mock", model: "mock-deterministic-v1",
  status: "succeeded", job_id: null, max_model_calls: 6,
  model_calls_used: 3, error: null,
  result_summary: JSON.stringify({ findings: 3, opportunities: 2, strategy_id: "s1" }),
  created_by: "default", created_at: "2026-01-01T00:00:00Z",
  started_at: "2026-01-01T00:00:05Z", finished_at: "2026-01-01T00:01:00Z",
  deadline_at: "2026-01-01T00:10:05Z",
};

const usage = {
  project_id: "p1", total_calls: 3, successful_calls: 3, failed_calls: 0,
  invalid_output_calls: 0, simulated_calls: 3, prompt_tokens: 120,
  completion_tokens: 300, total_tokens: 420, estimated_cost: null,
  currency: null, cost_source: "unpriced", by_provider: {},
};

describe("IntelligenceConsole", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders run rows with provider and result summary", async () => {
    vi.mocked(listIntelligenceRuns).mockResolvedValue({
      items: [run], total: 1, limit: 25, offset: 0,
    });
    vi.mocked(getIntelligenceUsage).mockResolvedValue(usage);
    render(<IntelligenceConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getByText("Grow weekly active users")).toBeInTheDocument());
    expect(screen.getByText("succeeded")).toBeInTheDocument();
    expect(screen.getByText(/mock \/ mock-deterministic-v1/)).toBeInTheDocument();
    expect(screen.getByText(/3 findings/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(/Model usage/i)).toBeInTheDocument());
    expect(screen.getByText(/3 simulated/)).toBeInTheDocument();
  });

  it("shows empty state when no runs exist", async () => {
    vi.mocked(listIntelligenceRuns).mockResolvedValue({
      items: [], total: 0, limit: 25, offset: 0,
    });
    vi.mocked(getIntelligenceUsage).mockResolvedValue(usage);
    render(<IntelligenceConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getByText(/no intelligence runs yet/i)).toBeInTheDocument());
  });

  it("surfaces API errors instead of hiding them", async () => {
    vi.mocked(listIntelligenceRuns).mockRejectedValue(new Error("backend exploded"));
    vi.mocked(getIntelligenceUsage).mockRejectedValue(new Error("usage down"));
    render(<IntelligenceConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getByText(/backend exploded/)).toBeInTheDocument());
  });
});
