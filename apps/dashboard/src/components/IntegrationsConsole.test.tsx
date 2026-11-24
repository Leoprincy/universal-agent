import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { IntegrationsConsole } from "./IntegrationsConsole";
import type { Project } from "../types";

vi.mock("../lib/api", () => ({
  listIntegrationProviders: vi.fn(),
  listIntegrationActions: vi.fn(),
  createIntegrationProvider: vi.fn(),
  updateIntegrationProvider: vi.fn(),
  setIntegrationCredential: vi.fn(),
  createIntegrationAction: vi.fn(),
  decideIntegrationAction: vi.fn(),
  executeIntegrationAction: vi.fn(),
  getIntegrationActionEvents: vi.fn(),
  getIntegrationActionCalls: vi.fn(),
}));

import { listIntegrationProviders, listIntegrationActions } from "../lib/api";

const project: Project = {
  id: "p1", name: "Proj", slug: "proj", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const provider = {
  id: "prov1", project_id: "p1", name: "SandboxCo", adapter_type: "sandbox",
  enabled: true, sandbox_only: true, rate_limit_per_minute: 30,
  has_credential: true, config: {}, created_at: "", updated_at: "",
};

describe("IntegrationsConsole", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders providers with credential status (never the secret)", async () => {
    vi.mocked(listIntegrationProviders).mockResolvedValue([provider] as never);
    vi.mocked(listIntegrationActions).mockResolvedValue({ items: [], total: 0 } as never);
    render(<IntegrationsConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getByText("SandboxCo")).toBeInTheDocument());
    expect(screen.getByText(/credential set/)).toBeInTheDocument();
    expect(screen.queryByDisplayValue(/secret|token|key/i)).not.toBeInTheDocument();
  });

  it("shows error state when provider fetch fails", async () => {
    vi.mocked(listIntegrationProviders).mockRejectedValue(new Error("401 unauthorized"));
    vi.mocked(listIntegrationActions).mockResolvedValue({ items: [], total: 0 } as never);
    render(<IntegrationsConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getByText(/401 unauthorized/)).toBeInTheDocument());
  });
});
