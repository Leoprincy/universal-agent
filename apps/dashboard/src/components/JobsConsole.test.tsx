import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { JobsConsole } from "./JobsConsole";
import type { Job, Project } from "../types";

vi.mock("../lib/api", () => ({
  getJobStats: vi.fn(),
  listJobs: vi.fn(),
  listJobSchedules: vi.fn(),
  getOpsOverview: vi.fn(),
  getJobEvents: vi.fn(),
  enqueueJob: vi.fn(),
  cancelJob: vi.fn(),
  createJobSchedule: vi.fn(),
  setJobScheduleEnabled: vi.fn(),
}));

import {
  getJobStats, getOpsOverview, listJobSchedules, listJobs,
} from "../lib/api";

const project: Project = {
  id: "p1", name: "Proj", slug: "proj", category: "mobile_app",
  status: "active", created_at: "2026-01-01T00:00:00Z",
  updated_at: "2026-01-01T00:00:00Z",
};

const job: Job = {
  id: "job-12345678-aaaa", project_id: "p1", job_type: "noop",
  payload_json: { x: 1 }, status: "completed", priority: 0,
  scheduled_at: null, started_at: null, completed_at: "2026-01-01T00:01:00Z",
  attempt_count: 1, max_attempts: 3, last_error: null,
  idempotency_key: null, correlation_id: null, locked_by: null,
  locked_until: null, created_by: "default",
  created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z",
};

const stats = { pending: 1, queued: 0, running: 0, completed: 1, failed: 0, cancelled: 0, with_retries: 0 };
const ops = {
  workers: [], worker_heartbeat_store: "redis", active_workers: 0,
  queue_depth: 0, jobs: {}, outbox: {}, expired_leases: 0,
  retries: {}, schedules: [],
};

describe("JobsConsole", () => {
  beforeEach(() => vi.clearAllMocks());

  it("renders job stats and job rows", async () => {
    vi.mocked(getJobStats).mockResolvedValue(stats);
    vi.mocked(listJobs).mockResolvedValue({ items: [job], total: 1, limit: 20, offset: 0 });
    vi.mocked(listJobSchedules).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(getOpsOverview).mockResolvedValue(ops);
    render(<JobsConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getAllByText("noop").length).toBeGreaterThan(0));
    expect(screen.getAllByText("completed").length).toBeGreaterThan(0);
  });

  it("shows empty state when no jobs exist", async () => {
    vi.mocked(getJobStats).mockResolvedValue(stats);
    vi.mocked(listJobs).mockResolvedValue({ items: [], total: 0, limit: 20, offset: 0 });
    vi.mocked(listJobSchedules).mockResolvedValue({ items: [], total: 0 });
    vi.mocked(getOpsOverview).mockRejectedValue(new Error("ops down"));
    render(<JobsConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getByText(/no jobs/i)).toBeInTheDocument());
    // ops failure is surfaced but does not break the console
    expect(screen.getByText(/operational overview unavailable/i)).toBeInTheDocument();
  });

  it("surfaces API errors instead of hiding them", async () => {
    vi.mocked(getJobStats).mockRejectedValue(new Error("backend exploded"));
    vi.mocked(listJobs).mockRejectedValue(new Error("backend exploded"));
    vi.mocked(listJobSchedules).mockRejectedValue(new Error("backend exploded"));
    vi.mocked(getOpsOverview).mockRejectedValue(new Error("ops down"));
    render(<JobsConsole projects={[project]} activeProjectId="p1" onSelectProject={() => {}} />);
    await waitFor(() => expect(screen.getByText(/backend exploded/)).toBeInTheDocument());
  });
});
