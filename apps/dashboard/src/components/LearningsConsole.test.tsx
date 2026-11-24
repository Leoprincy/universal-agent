import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LearningsConsole } from "./LearningsConsole";
import type { LearningRecord, Project } from "../types";

vi.mock("../lib/api", () => ({
  listLearnings: vi.fn(),
  listValidatedLearnings: vi.fn(),
  listStrategies: vi.fn(),
  listExperimentOutcomes: vi.fn(),
  listExperimentEvaluations: vi.fn(),
  createLearning: vi.fn(),
  updateLearning: vi.fn(),
  validateLearning: vi.fn(),
  rejectLearning: vi.fn(),
}));

import {
  listLearnings, listValidatedLearnings, listStrategies, validateLearning,
} from "../lib/api";

const project: Project = {
  id: "p1", name: "Proj", slug: "proj", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const learning: LearningRecord = {
  id: "lr-1", project_id: "p1", title: "Push timing matters",
  insight: "Evening pushes convert better", category: "retention",
  status: "candidate", evidence: null,
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

function renderConsole() {
  return render(
    <LearningsConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />,
  );
}

describe("LearningsConsole", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders learning records with status badges", async () => {
    vi.mocked(listLearnings).mockResolvedValue({ items: [learning], total: 1 });
    vi.mocked(listValidatedLearnings).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(listStrategies).mockResolvedValue({ items: [], total: 0 });
    renderConsole();
    await waitFor(() => expect(screen.getByText("Push timing matters")).toBeInTheDocument());
    expect(screen.getByText("candidate")).toBeInTheDocument();
    expect(screen.getByText(/Evening pushes convert better/)).toBeInTheDocument();
  });

  it("shows empty state when no learnings match", async () => {
    vi.mocked(listLearnings).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(listValidatedLearnings).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(listStrategies).mockResolvedValue({ items: [], total: 0 });
    renderConsole();
    await waitFor(() =>
      expect(screen.getByText(/No learning records match/)).toBeInTheDocument());
  });

  it("surfaces API errors", async () => {
    vi.mocked(listLearnings).mockRejectedValue(new Error("learnings backend down"));
    vi.mocked(listValidatedLearnings).mockRejectedValue(new Error("learnings backend down"));
    vi.mocked(listStrategies).mockRejectedValue(new Error("learnings backend down"));
    renderConsole();
    await waitFor(() =>
      expect(screen.getByText(/learnings backend down/)).toBeInTheDocument());
  });

  it("validate action calls the API and refreshes", async () => {
    vi.mocked(listLearnings).mockResolvedValue({ items: [learning], total: 1 });
    vi.mocked(listValidatedLearnings).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(listStrategies).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(validateLearning).mockResolvedValue({ ...learning, status: "validated" });
    renderConsole();
    await waitFor(() => expect(screen.getByText("Push timing matters")).toBeInTheDocument());
    await userEvent.click(screen.getByText("Push timing matters")); // expand
    const btn = await screen.findByRole("button", { name: /validate/i });
    await userEvent.click(btn);
    await waitFor(() => expect(validateLearning).toHaveBeenCalledWith("p1", "lr-1"));
  });
});
