import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ResearchVault } from "./ResearchVault";
import type { Project, ResearchRecord } from "../types";

vi.mock("../lib/api", () => ({
  listResearchRecords: vi.fn(),
  createResearchRecord: vi.fn(),
  updateResearchRecord: vi.fn(),
  deleteResearchRecord: vi.fn(),
  associateResearchToOpportunity: vi.fn(),
}));

import { deleteResearchRecord, listResearchRecords } from "../lib/api";

const project: Project = {
  id: "p1", name: "Proj", slug: "proj", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const record: ResearchRecord = {
  id: "rr-1", project_id: "p1", title: "Churn interview notes",
  source_type: "user_interview", source_name: "Interview #4",
  observation_summary: "Users churn after week 2 without a reminder",
  collected_at: "2026-01-01T00:00:00Z",
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

function renderVault() {
  return render(
    <ResearchVault projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />,
  );
}

describe("ResearchVault", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders research records", async () => {
    vi.mocked(listResearchRecords).mockResolvedValue({ items: [record], total: 1 });
    renderVault();
    await waitFor(() => expect(screen.getByText("Churn interview notes")).toBeInTheDocument());
    expect(screen.getByText(/Users churn after week 2/)).toBeInTheDocument();
  });

  it("shows empty state", async () => {
    vi.mocked(listResearchRecords).mockResolvedValue({ items: [], total: 0 });
    renderVault();
    await waitFor(() =>
      expect(screen.getByText(/No research records found/)).toBeInTheDocument());
  });

  it("surfaces API errors", async () => {
    vi.mocked(listResearchRecords).mockRejectedValue(new Error("vault backend down"));
    renderVault();
    await waitFor(() =>
      expect(screen.getByText(/vault backend down/)).toBeInTheDocument());
  });

  it("delete requires confirmation and calls API", async () => {
    vi.mocked(listResearchRecords).mockResolvedValue({ items: [record], total: 1 });
    vi.mocked(deleteResearchRecord).mockResolvedValue(undefined);
    vi.spyOn(window, "confirm").mockReturnValue(true);
    renderVault();
    await waitFor(() => expect(screen.getByText("Churn interview notes")).toBeInTheDocument());
    // delete control is an icon button titled "Delete research"
    const del = screen.getByTitle("Delete research");
    await userEvent.click(del);
    await waitFor(() => expect(deleteResearchRecord).toHaveBeenCalledWith("p1", "rr-1"));
    await waitFor(() =>
      expect(screen.queryByText("Churn interview notes")).not.toBeInTheDocument());
  });
});
