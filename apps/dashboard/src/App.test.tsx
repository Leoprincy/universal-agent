import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

vi.mock("./lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./lib/api")>();
  return {
    ...actual,
    getHealth: vi.fn(),
    getSystemInfo: vi.fn(),
    listProjects: vi.fn(),
    createProject: vi.fn(),
    updateProject: vi.fn(),
    deleteProject: vi.fn(),
    getApiBaseUrl: () => "http://test-api",
  };
});

import { getHealth, getSystemInfo, listProjects } from "./lib/api";

const healthy = {
  status: "healthy", application: "running",
  database: { status: "connected", message: "ok" },
  redis: { status: "connected", message: "ok" },
};
const project = {
  id: "p1", name: "Alpha App", slug: "alpha-app", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

describe("App shell", () => {
  afterEach(() => {
    vi.clearAllMocks();
    vi.unstubAllGlobals();
  });

  it("renders navigation and healthy status", async () => {
    vi.mocked(getHealth).mockResolvedValue(healthy as never);
    vi.mocked(getSystemInfo).mockResolvedValue({ name: "UGA", version: "0.1.0", environment: "development" } as never);
    vi.mocked(listProjects).mockResolvedValue({ items: [project], total: 1 } as never);
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })));
    render(<App />);
    await waitFor(() => expect(screen.getByText("All systems operational")).toBeInTheDocument());
    for (const label of ["Admin", "Projects", "Research Vault", "Opportunities", "Jobs", "Integrations", "Settings"]) {
      expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
    }
  });

  it("shows offline state when health check fails", async () => {
    vi.mocked(getHealth).mockRejectedValue(new Error("connection refused"));
    vi.mocked(getSystemInfo).mockRejectedValue(new Error("down"));
    vi.mocked(listProjects).mockRejectedValue(new Error("down"));
    render(<App />);
    await waitFor(() => expect(screen.getByText("API unavailable")).toBeInTheDocument());
  });

  it("navigates between pages via sidebar", async () => {
    vi.mocked(getHealth).mockResolvedValue(healthy as never);
    vi.mocked(getSystemInfo).mockResolvedValue(undefined as never);
    vi.mocked(listProjects).mockResolvedValue({ items: [project], total: 1 } as never);
    vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })));
    const user = userEvent.setup();
    render(<App />);
    await waitFor(() => expect(screen.getByText("All systems operational")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: "Settings" }));
    await waitFor(() => expect(screen.getByText("Settings", { selector: "strong" })).toBeInTheDocument());
  });
});
