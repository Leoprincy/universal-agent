import type {
  AssociateResearchResponse,
  AssociatedOpportunityItem,
  AssociatedResearch,
  Experiment,
  ExperimentEvaluation,
  ExperimentListResponse,
  ExperimentOutcome,
  ExperimentStatusHistoryEntry,
  GoalMetricUpdate,
  GoalMetricUpdateInput,
  GoalStatus,
  GoalStatusHistoryListResponse,
  GrowthStrategy,
  GrowthStrategyCreateInput,
  GrowthStrategyListResponse,
  GrowthStrategyTransitionInput,
  GrowthStrategyUpdateInput,
  HealthResponse,
  IntelligenceRun,
  IntelligenceRunDetail,
  IntelligenceRunListResponse,
  Job,
  JobEvent,
  JobListResponse,
  JobSchedule,
  JobScheduleListResponse,
  JobStats,
  KnowledgeListResponse,
  UsageSummaryResponse,
  OpsOverview,
  IntegrationAction,
  IntegrationActionCreateInput,
  IntegrationActionEvent,
  IntegrationActionListResponse,
  IntegrationCallLog,
  IntegrationProvider,
  IntegrationProviderCreateInput,
  IntegrationProviderUpdateInput,
  LearningEvidence,
  LearningListResponse,
  LearningRecord,
  Opportunity,
  OpportunityCreateInput,
  OpportunityListResponse,
  OpportunityStatusHistoryListResponse,
  OpportunityTransitionInput,
  OpportunityUpdateInput,
  Project,
  ProjectCreateInput,
  ProjectListResponse,
  ProjectUpdateInput,
  ResearchCapabilities,
  ResearchParameters,
  ResearchRecord,
  ResearchRecordCreateInput,
  ResearchRecordListResponse,
  ResearchRecordUpdateInput,
  StrategyGoal,
  StrategyGoalCreateInput,
  StrategyGoalUpdateInput,
  StrategyOpportunityAssociateItem,
  StrategyOpportunityAssociationResponse,
  StrategyStatus,
  SuccessCriteria,
  StrategyStatusHistoryListResponse,
  SystemInfo,
} from "../types";

const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
const apiBaseUrl = configuredBaseUrl.replace(/\/$/, "");
// VITE_API_KEY is only honored in dev builds. In production builds it is
// ignored so the secret can never be embedded in the shipped bundle —
// production deployments must inject the key server-side (e.g. reverse
// proxy) or run same-origin without a key in development mode.
const apiKey = import.meta.env.DEV
  ? (import.meta.env.VITE_API_KEY as string | undefined)
  : undefined;

const REQUEST_TIMEOUT_MS = 30_000;

// All API calls carry an abort timeout so a hung backend cannot leave the
// UI waiting forever. Callers may still pass their own signal via init.
function apiFetch(input: string, init?: RequestInit): Promise<Response> {
  return fetch(input, {
    ...init,
    signal: init?.signal ?? AbortSignal.timeout(REQUEST_TIMEOUT_MS),
  });
}

function authHeaders(): Record<string, string> {
  return apiKey ? { "X-API-Key": apiKey } : {};
}

async function getJson<T>(path: string): Promise<T> {
  const response = await apiFetch(`${apiBaseUrl}${path}`, {
    headers: { Accept: "application/json", ...authHeaders() },
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return getJson<HealthResponse>("/api/v1/health");
}

export function getSystemInfo(): Promise<SystemInfo> {
  return getJson<SystemInfo>("/api/v1/system/info");
}

export interface ListProjectsOptions {
  limit?: number;
  offset?: number;
  status?: string;
  category?: string;
}

export function listProjects(options?: ListProjectsOptions): Promise<ProjectListResponse> {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  if (options?.offset !== undefined) params.set("offset", String(options.offset));
  if (options?.status) params.set("status", options.status);
  if (options?.category) params.set("category", options.category);
  const qs = params.toString();
  return getJson<ProjectListResponse>(`/api/v1/projects${qs ? `?${qs}` : ""}`);
}

export async function createProject(data: ProjectCreateInput): Promise<Project> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json", ...authHeaders(),
    },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as Project;
}

export function getProject(idOrSlug: string): Promise<Project> {
  return getJson<Project>(`/api/v1/projects/${idOrSlug}`);
}

export async function updateProject(idOrSlug: string, data: ProjectUpdateInput): Promise<Project> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects/${idOrSlug}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json", ...authHeaders(),
    },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as Project;
}

export async function deleteProject(id: string): Promise<void> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects/${id}`, {
    method: "DELETE",
      headers: authHeaders(),
  });
  if (!response.ok && response.status !== 204) {
    throw new Error(`Failed to delete project: HTTP ${response.status}`);
  }
}

// ─── Research API ─────────────────────────────────────────────────────────────

export interface ListResearchOptions {
  limit?: number;
  offset?: number;
  source_type?: string;
}

export function listResearchRecords(
  projectId: string,
  options?: ListResearchOptions
): Promise<ResearchRecordListResponse> {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  if (options?.offset !== undefined) params.set("offset", String(options.offset));
  if (options?.source_type) params.set("source_type", options.source_type);
  const qs = params.toString();
  return getJson<ResearchRecordListResponse>(
    `/api/v1/projects/${projectId}/research${qs ? `?${qs}` : ""}`
  );
}

export async function createResearchRecord(
  projectId: string,
  data: ResearchRecordCreateInput
): Promise<ResearchRecord> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects/${projectId}/research`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json", ...authHeaders(),
    },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as ResearchRecord;
}

export async function updateResearchRecord(
  projectId: string,
  recordId: string,
  data: ResearchRecordUpdateInput
): Promise<ResearchRecord> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects/${projectId}/research/${recordId}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json", ...authHeaders(),
    },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as ResearchRecord;
}

export async function deleteResearchRecord(projectId: string, recordId: string): Promise<void> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects/${projectId}/research/${recordId}`, {
    method: "DELETE",
      headers: authHeaders(),
  });
  if (!response.ok && response.status !== 204) {
    throw new Error(`Failed to delete research record: HTTP ${response.status}`);
  }
}

// ─── Opportunities API ────────────────────────────────────────────────────────

export interface ListOpportunitiesOptions {
  limit?: number;
  offset?: number;
  status?: string;
  category?: string;
  priority?: string;
  indirect?: boolean;
}

export function listOpportunities(
  projectId: string,
  options?: ListOpportunitiesOptions
): Promise<OpportunityListResponse> {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  if (options?.offset !== undefined) params.set("offset", String(options.offset));
  if (options?.status) params.set("status", options.status);
  if (options?.category) params.set("category", options.category);
  if (options?.priority) params.set("priority", options.priority);
  if (options?.indirect) params.set("indirect", "true");
  const qs = params.toString();
  return getJson<OpportunityListResponse>(
    `/api/v1/projects/${projectId}/opportunities${qs ? `?${qs}` : ""}`
  );
}

export async function createOpportunity(
  projectId: string,
  data: OpportunityCreateInput
): Promise<Opportunity> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects/${projectId}/opportunities`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json", ...authHeaders(),
    },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as Opportunity;
}

export async function updateOpportunity(
  projectId: string,
  idOrSlug: string,
  data: OpportunityUpdateInput
): Promise<Opportunity> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/opportunities/${idOrSlug}`,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json", ...authHeaders(),
      },
      body: JSON.stringify(data),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as Opportunity;
}

export async function deleteOpportunity(projectId: string, idOrSlug: string): Promise<void> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/opportunities/${idOrSlug}`,
    {
      method: "DELETE",
      headers: authHeaders(),
    }
  );
  if (!response.ok && response.status !== 204) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
}

export async function transitionOpportunity(
  projectId: string,
  idOrSlug: string,
  data: OpportunityTransitionInput
): Promise<Opportunity> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/opportunities/${idOrSlug}/transition`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json", ...authHeaders(),
      },
      body: JSON.stringify(data),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as Opportunity;
}

export function getOpportunityHistory(
  projectId: string,
  idOrSlug: string
): Promise<OpportunityStatusHistoryListResponse> {
  return getJson<OpportunityStatusHistoryListResponse>(
    `/api/v1/projects/${projectId}/opportunities/${idOrSlug}/history`
  );
}

export async function associateResearch(
  projectId: string,
  idOrSlug: string,
  items: { research_id: string; notes?: string }[]
): Promise<AssociateResearchResponse> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/opportunities/${idOrSlug}/research`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json", ...authHeaders(),
      },
      body: JSON.stringify({ items }),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as AssociateResearchResponse;
}

export function listAssociatedResearch(
  projectId: string,
  idOrSlug: string
): Promise<AssociatedResearch[]> {
  return getJson<AssociatedResearch[]>(
    `/api/v1/projects/${projectId}/opportunities/${idOrSlug}/research`
  );
}

export async function unlinkResearch(
  projectId: string,
  idOrSlug: string,
  researchId: string
): Promise<void> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/opportunities/${idOrSlug}/research/${researchId}`,
    {
      method: "DELETE",
      headers: authHeaders(),
    }
  );
  if (!response.ok && response.status !== 204) {
    throw new Error(`Failed to unlink research: HTTP ${response.status}`);
  }
}

// ─── Phase 5: Strategy & Goals ──────────────────────────────────────────────

export async function listStrategies(
  projectId: string,
  params?: { status?: StrategyStatus; time_horizon?: string; limit?: number; offset?: number }
): Promise<GrowthStrategyListResponse> {
  const query = new URLSearchParams();
  if (params?.status) query.set("status", params.status);
  if (params?.time_horizon) query.set("time_horizon", params.time_horizon);
  if (params?.limit) query.set("limit", String(params.limit));
  if (params?.offset) query.set("offset", String(params.offset));
  const qs = query.toString() ? `?${query.toString()}` : "";
  return getJson<GrowthStrategyListResponse>(`/api/v1/projects/${projectId}/strategies${qs}`);
}

export async function getStrategy(projectId: string, idOrSlug: string): Promise<GrowthStrategy> {
  return getJson<GrowthStrategy>(`/api/v1/projects/${projectId}/strategies/${idOrSlug}`);
}

export async function createStrategy(
  projectId: string,
  data: GrowthStrategyCreateInput
): Promise<GrowthStrategy> {
  const response = await apiFetch(`${apiBaseUrl}/api/v1/projects/${projectId}/strategies`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json", ...authHeaders() },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as GrowthStrategy;
}

export async function updateStrategy(
  projectId: string,
  idOrSlug: string,
  data: GrowthStrategyUpdateInput
): Promise<GrowthStrategy> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${idOrSlug}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...authHeaders() },
      body: JSON.stringify(data),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as GrowthStrategy;
}

export async function deleteStrategy(projectId: string, idOrSlug: string): Promise<void> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${idOrSlug}`,
    {
      method: "DELETE",
      headers: authHeaders(),
    }
  );
  if (!response.ok && response.status !== 204) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
}

export async function transitionStrategy(
  projectId: string,
  idOrSlug: string,
  data: GrowthStrategyTransitionInput
): Promise<GrowthStrategy> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${idOrSlug}/transition`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...authHeaders() },
      body: JSON.stringify(data),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as GrowthStrategy;
}

export async function getStrategyHistory(
  projectId: string,
  idOrSlug: string
): Promise<StrategyStatusHistoryListResponse> {
  return getJson<StrategyStatusHistoryListResponse>(
    `/api/v1/projects/${projectId}/strategies/${idOrSlug}/history`
  );
}

// ─── Strategic Goals API ────────────────────────────────────────────────────

export async function listGoals(
  projectId: string,
  strategyIdOrSlug: string,
  status?: GoalStatus
): Promise<StrategyGoal[]> {
  const qs = status ? `?status=${status}` : "";
  return getJson<StrategyGoal[]>(
    `/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals${qs}`
  );
}

export async function getGoal(
  projectId: string,
  strategyIdOrSlug: string,
  goalId: string
): Promise<StrategyGoal> {
  return getJson<StrategyGoal>(
    `/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals/${goalId}`
  );
}

export async function createGoal(
  projectId: string,
  strategyIdOrSlug: string,
  data: StrategyGoalCreateInput
): Promise<StrategyGoal> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...authHeaders() },
      body: JSON.stringify(data),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as StrategyGoal;
}

export async function updateGoal(
  projectId: string,
  strategyIdOrSlug: string,
  goalId: string,
  data: StrategyGoalUpdateInput
): Promise<StrategyGoal> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals/${goalId}`,
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...authHeaders() },
      body: JSON.stringify(data),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as StrategyGoal;
}

export async function deleteGoal(
  projectId: string,
  strategyIdOrSlug: string,
  goalId: string
): Promise<void> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals/${goalId}`,
    {
      method: "DELETE",
      headers: authHeaders(),
    }
  );
  if (!response.ok && response.status !== 204) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
}

export async function recordGoalProgress(
  projectId: string,
  strategyIdOrSlug: string,
  goalId: string,
  data: GoalMetricUpdateInput
): Promise<GoalMetricUpdate> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals/${goalId}/progress`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...authHeaders() },
      body: JSON.stringify(data),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as GoalMetricUpdate;
}

export async function getGoalMetricHistory(
  projectId: string,
  strategyIdOrSlug: string,
  goalId: string
): Promise<GoalMetricUpdate[]> {
  return getJson<GoalMetricUpdate[]>(
    `/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals/${goalId}/progress`
  );
}

export async function getGoalStatusHistory(
  projectId: string,
  strategyIdOrSlug: string,
  goalId: string
): Promise<GoalStatusHistoryListResponse> {
  return getJson<GoalStatusHistoryListResponse>(
    `/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/goals/${goalId}/history`
  );
}

// ─── Opportunity Associations API ───────────────────────────────────────────

export async function listAssociatedOpportunities(
  projectId: string,
  strategyIdOrSlug: string
): Promise<AssociatedOpportunityItem[]> {
  return getJson<AssociatedOpportunityItem[]>(
    `/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/opportunities`
  );
}

export async function associateOpportunities(
  projectId: string,
  strategyIdOrSlug: string,
  items: StrategyOpportunityAssociateItem[]
): Promise<StrategyOpportunityAssociationResponse[]> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/opportunities`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json", ...authHeaders() },
      body: JSON.stringify({ items }),
    }
  );
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  return (await response.json()) as StrategyOpportunityAssociationResponse[];
}

export async function unlinkOpportunity(
  projectId: string,
  strategyIdOrSlug: string,
  opportunityId: string
): Promise<void> {
  const response = await apiFetch(
    `${apiBaseUrl}/api/v1/projects/${projectId}/strategies/${strategyIdOrSlug}/opportunities/${opportunityId}`,
    {
      method: "DELETE",
      headers: authHeaders(),
    }
  );
  if (!response.ok && response.status !== 204) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
}

export function getApiBaseUrl(): string {
  return apiBaseUrl;
}

// ─── Phase 6: Integrations API ─────────────────────────────────────────────

async function mutateJson<T>(
  path: string,
  method: string,
  body?: unknown
): Promise<T> {
  const response = await apiFetch(`${apiBaseUrl}${path}`, {
    method,
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json", ...authHeaders(),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok && response.status !== 204) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function listIntegrationProviders(projectId: string): Promise<IntegrationProvider[]> {
  return getJson<IntegrationProvider[]>(
    `/api/v1/projects/${projectId}/integrations/providers`
  );
}

export function createIntegrationProvider(
  projectId: string,
  data: IntegrationProviderCreateInput
): Promise<IntegrationProvider> {
  return mutateJson<IntegrationProvider>(
    `/api/v1/projects/${projectId}/integrations/providers`,
    "POST",
    data
  );
}

export function updateIntegrationProvider(
  projectId: string,
  providerIdOrName: string,
  data: IntegrationProviderUpdateInput
): Promise<IntegrationProvider> {
  return mutateJson<IntegrationProvider>(
    `/api/v1/projects/${projectId}/integrations/providers/${providerIdOrName}`,
    "PATCH",
    data
  );
}

export function deleteIntegrationProvider(
  projectId: string,
  providerIdOrName: string
): Promise<void> {
  return mutateJson<void>(
    `/api/v1/projects/${projectId}/integrations/providers/${providerIdOrName}`,
    "DELETE"
  );
}

export function setIntegrationCredential(
  projectId: string,
  providerIdOrName: string,
  credential: string
): Promise<void> {
  return mutateJson<void>(
    `/api/v1/projects/${projectId}/integrations/providers/${providerIdOrName}/credential`,
    "PUT",
    { credential }
  );
}

export function listIntegrationActions(
  projectId: string,
  providerId?: string,
  status?: string
): Promise<IntegrationActionListResponse> {
  const params = new URLSearchParams();
  if (providerId) params.set("provider_id", providerId);
  if (status) params.set("status", status);
  const qs = params.toString();
  return getJson<IntegrationActionListResponse>(
    `/api/v1/projects/${projectId}/integrations/actions${qs ? `?${qs}` : ""}`
  );
}

export function createIntegrationAction(
  projectId: string,
  providerIdOrName: string,
  data: IntegrationActionCreateInput
): Promise<IntegrationAction> {
  return mutateJson<IntegrationAction>(
    `/api/v1/projects/${projectId}/integrations/providers/${providerIdOrName}/actions`,
    "POST",
    data
  );
}

export function decideIntegrationAction(
  projectId: string,
  actionId: string,
  decision: "approve" | "reject" | "cancel",
  reason?: string
): Promise<IntegrationAction> {
  return mutateJson<IntegrationAction>(
    `/api/v1/projects/${projectId}/integrations/actions/${actionId}/${decision}`,
    "POST",
    reason ? { reason } : undefined
  );
}

export function executeIntegrationAction(
  projectId: string,
  actionId: string
): Promise<IntegrationAction> {
  return mutateJson<IntegrationAction>(
    `/api/v1/projects/${projectId}/integrations/actions/${actionId}/execute`,
    "POST"
  );
}

export function getIntegrationActionEvents(
  projectId: string,
  actionId: string
): Promise<IntegrationActionEvent[]> {
  return getJson<IntegrationActionEvent[]>(
    `/api/v1/projects/${projectId}/integrations/actions/${actionId}/events`
  );
}

export function getIntegrationActionCalls(
  projectId: string,
  actionId: string
): Promise<IntegrationCallLog[]> {
  return getJson<IntegrationCallLog[]>(
    `/api/v1/projects/${projectId}/integrations/actions/${actionId}/calls`
  );
}

// ─── Phase 7: Experiments & Learnings API ─────────────────────────────────

export function listExperiments(
  projectId: string,
  strategyId: string,
  status?: string
): Promise<ExperimentListResponse> {
  const q = status ? `?status=${encodeURIComponent(status)}` : "";
  return getJson<ExperimentListResponse>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments${q}`
  );
}

export function createExperiment(
  projectId: string,
  strategyId: string,
  data: {
    name: string;
    hypothesis?: string;
    goal_id?: string;
    success_criteria?: SuccessCriteria;
    ends_at?: string;
  }
): Promise<Experiment> {
  return mutateJson<Experiment>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments`,
    "POST",
    data
  );
}

export function getExperiment(
  projectId: string,
  strategyId: string,
  experimentId: string
): Promise<Experiment> {
  return getJson<Experiment>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}`
  );
}

export function updateExperiment(
  projectId: string,
  strategyId: string,
  experimentId: string,
  data: Partial<{
    name: string;
    hypothesis: string;
    goal_id: string | null;
    success_criteria: SuccessCriteria | null;
    ends_at: string | null;
  }>
): Promise<Experiment> {
  return mutateJson<Experiment>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}`,
    "PATCH",
    data
  );
}

export function transitionExperiment(
  projectId: string,
  strategyId: string,
  experimentId: string,
  status: string,
  reason?: string
): Promise<Experiment> {
  return mutateJson<Experiment>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}/transition`,
    "POST",
    { status, reason }
  );
}

export function getExperimentHistory(
  projectId: string,
  strategyId: string,
  experimentId: string
): Promise<ExperimentStatusHistoryEntry[]> {
  return getJson<ExperimentStatusHistoryEntry[]>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}/history`
  );
}

export function listExperimentOutcomes(
  projectId: string,
  strategyId: string,
  experimentId: string
): Promise<ExperimentOutcome[]> {
  return getJson<ExperimentOutcome[]>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}/outcomes`
  );
}

export function recordExperimentOutcome(
  projectId: string,
  strategyId: string,
  experimentId: string,
  data: {
    metric_name: string;
    value: number;
    sample_size?: number;
    observed_at: string;
    source?: "manual" | "integration" | "import";
    source_ref?: string;
    notes?: string;
    supersedes_id?: string;
  }
): Promise<ExperimentOutcome> {
  return mutateJson<ExperimentOutcome>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}/outcomes`,
    "POST",
    data
  );
}

export function evaluateExperiment(
  projectId: string,
  strategyId: string,
  experimentId: string
): Promise<ExperimentEvaluation> {
  return mutateJson<ExperimentEvaluation>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}/evaluate`,
    "POST"
  );
}

export function listExperimentEvaluations(
  projectId: string,
  strategyId: string,
  experimentId: string
): Promise<ExperimentEvaluation[]> {
  return getJson<ExperimentEvaluation[]>(
    `/api/v1/projects/${projectId}/strategies/${strategyId}/experiments/${experimentId}/evaluations`
  );
}

export function listLearnings(
  projectId: string,
  filters?: {
    strategy_id?: string;
    experiment_id?: string;
    category?: string;
    status?: string;
  }
): Promise<LearningListResponse> {
  const params = new URLSearchParams();
  if (filters?.strategy_id) params.set("strategy_id", filters.strategy_id);
  if (filters?.experiment_id) params.set("experiment_id", filters.experiment_id);
  if (filters?.category) params.set("category", filters.category);
  if (filters?.status) params.set("status", filters.status);
  const q = params.toString();
  return getJson<LearningListResponse>(
    `/api/v1/projects/${projectId}/learnings${q ? `?${q}` : ""}`
  );
}

export function listValidatedLearnings(
  projectId: string
): Promise<LearningListResponse> {
  return getJson<LearningListResponse>(
    `/api/v1/projects/${projectId}/learnings/validated`
  );
}

export function createLearning(
  projectId: string,
  data: {
    title: string;
    insight: string;
    category?: string;
    strategy_id?: string;
    experiment_id?: string;
    evidence?: LearningEvidence;
  }
): Promise<LearningRecord> {
  return mutateJson<LearningRecord>(
    `/api/v1/projects/${projectId}/learnings`,
    "POST",
    data
  );
}

export function updateLearning(
  projectId: string,
  learningId: string,
  data: Partial<{
    title: string;
    insight: string;
    category: string | null;
    strategy_id: string | null;
    experiment_id: string | null;
    evidence: LearningEvidence | null;
  }>
): Promise<LearningRecord> {
  return mutateJson<LearningRecord>(
    `/api/v1/projects/${projectId}/learnings/${learningId}`,
    "PATCH",
    data
  );
}

export function validateLearning(
  projectId: string,
  learningId: string
): Promise<LearningRecord> {
  return mutateJson<LearningRecord>(
    `/api/v1/projects/${projectId}/learnings/${learningId}/validate`,
    "POST"
  );
}

export function rejectLearning(
  projectId: string,
  learningId: string,
  reason: string
): Promise<LearningRecord> {
  return mutateJson<LearningRecord>(
    `/api/v1/projects/${projectId}/learnings/${learningId}/reject`,
    "POST",
    { reason }
  );
}

// ── Phase 8: Jobs & operations ─────────────────────────────────────────────

export function listJobs(
  projectId: string,
  options?: { status?: string; job_type?: string; limit?: number; offset?: number },
): Promise<JobListResponse> {
  const params = new URLSearchParams();
  if (options?.status) params.set("status", options.status);
  if (options?.job_type) params.set("job_type", options.job_type);
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  if (options?.offset !== undefined) params.set("offset", String(options.offset));
  const qs = params.toString();
  return getJson<JobListResponse>(`/api/v1/projects/${projectId}/jobs${qs ? `?${qs}` : ""}`);
}

export function getJobStats(projectId: string): Promise<JobStats> {
  return getJson<JobStats>(`/api/v1/projects/${projectId}/jobs/stats`);
}

export function getJobEvents(projectId: string, jobId: string): Promise<JobEvent[]> {
  return getJson<JobEvent[]>(`/api/v1/projects/${projectId}/jobs/${jobId}/events`);
}

export function enqueueJob(projectId: string, jobId: string): Promise<Job> {
  return mutateJson<Job>(`/api/v1/projects/${projectId}/jobs/${jobId}/enqueue`, "POST");
}

export function cancelJob(projectId: string, jobId: string): Promise<Job> {
  return mutateJson<Job>(`/api/v1/projects/${projectId}/jobs/${jobId}/cancel`, "POST");
}

export function listJobSchedules(projectId: string): Promise<JobScheduleListResponse> {
  return getJson<JobScheduleListResponse>(`/api/v1/projects/${projectId}/jobs/schedules`);
}

export function createJobSchedule(
  projectId: string,
  data: { name: string; job_type: string; interval_seconds: number; payload?: Record<string, unknown>; next_run_at?: string },
): Promise<JobSchedule> {
  return mutateJson<JobSchedule>(`/api/v1/projects/${projectId}/jobs/schedules`, "POST", data);
}

export function setJobScheduleEnabled(
  projectId: string, scheduleId: string, enabled: boolean,
): Promise<JobSchedule> {
  return mutateJson<JobSchedule>(`/api/v1/projects/${projectId}/jobs/schedules/${scheduleId}/enabled`, "POST", { enabled });
}

export function getOpsOverview(): Promise<OpsOverview> {
  return getJson<OpsOverview>("/api/v1/ops/overview");
}

// ── Stage 6: Intelligence ─────────────────────────────────────────────────

export function listIntelligenceRuns(
  projectId: string,
  options?: { limit?: number; offset?: number },
): Promise<IntelligenceRunListResponse> {
  const params = new URLSearchParams();
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  if (options?.offset !== undefined) params.set("offset", String(options.offset));
  const qs = params.toString();
  return getJson<IntelligenceRunListResponse>(
    `/api/v1/projects/${projectId}/intelligence${qs ? `?${qs}` : ""}`
  );
}

export function createIntelligenceRun(
  projectId: string,
  data: {
    objective: string;
    autonomy_level?: number;
    source_urls?: string[];
    max_model_calls?: number;
    parameters?: ResearchParameters;
  },
): Promise<IntelligenceRun> {
  return mutateJson<IntelligenceRun>(
    `/api/v1/projects/${projectId}/intelligence`, "POST", data
  );
}

export function getIntelligenceCapabilities(
  projectId: string,
): Promise<ResearchCapabilities> {
  return getJson<ResearchCapabilities>(
    `/api/v1/projects/${projectId}/intelligence/capabilities`
  );
}

export function getIntelligenceRun(
  projectId: string, runId: string,
): Promise<IntelligenceRunDetail> {
  return getJson<IntelligenceRunDetail>(
    `/api/v1/projects/${projectId}/intelligence/${runId}`
  );
}

export function cancelIntelligenceRun(
  projectId: string, runId: string,
): Promise<IntelligenceRun> {
  return mutateJson<IntelligenceRun>(
    `/api/v1/projects/${projectId}/intelligence/${runId}/cancel`, "POST"
  );
}

export function listKnowledge(
  projectId: string,
  options?: { kind?: string; provenance?: string; limit?: number; offset?: number },
): Promise<KnowledgeListResponse> {
  const params = new URLSearchParams();
  if (options?.kind) params.set("kind", options.kind);
  if (options?.provenance) params.set("provenance", options.provenance);
  if (options?.limit !== undefined) params.set("limit", String(options.limit));
  if (options?.offset !== undefined) params.set("offset", String(options.offset));
  const qs = params.toString();
  return getJson<KnowledgeListResponse>(
    `/api/v1/projects/${projectId}/intelligence/knowledge${qs ? `?${qs}` : ""}`
  );
}

export function getIntelligenceUsage(
  projectId: string
): Promise<UsageSummaryResponse> {
  return getJson<UsageSummaryResponse>(
    `/api/v1/projects/${projectId}/intelligence/usage`
  );
}

import type {
  TargetProfile, TargetProfileInput, TargetProfileListResponse,
  Prospect, ProspectListResponse,
  DiscoveryRun as ProspectDiscoveryRun,
  DiscoveryRunListResponse as ProspectDiscoveryRunListResponse,
} from "../types";

const pj = (projectId: string) => `/api/v1/projects/${projectId}/prospecting`;

async function prospectJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(`${apiBaseUrl}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
      ...authHeaders(),
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    const errorBody = await response.json().catch(() => null);
    const msg = errorBody?.error?.message ?? `Backend returned HTTP ${response.status}`;
    throw new Error(msg);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function listTargetProfiles(projectId: string): Promise<TargetProfileListResponse> {
  return getJson(`${pj(projectId)}/profiles`);
}
export function createTargetProfile(projectId: string, data: TargetProfileInput): Promise<TargetProfile> {
  return prospectJson(`${pj(projectId)}/profiles`, { method: "POST", body: JSON.stringify(data) });
}
export function updateTargetProfile(projectId: string, id: string, data: Partial<TargetProfileInput>): Promise<TargetProfile> {
  return prospectJson(`${pj(projectId)}/profiles/${id}`, { method: "PATCH", body: JSON.stringify(data) });
}
export function deleteTargetProfile(projectId: string, id: string): Promise<void> {
  return prospectJson(`${pj(projectId)}/profiles/${id}`, { method: "DELETE" });
}
export function setProfileActive(projectId: string, id: string, active: boolean): Promise<TargetProfile> {
  return prospectJson(`${pj(projectId)}/profiles/${id}/${active ? "activate" : "deactivate"}`, { method: "POST" });
}
export function createDiscoveryRun(projectId: string, data: Record<string, unknown>): Promise<ProspectDiscoveryRun> {
  return prospectJson(`${pj(projectId)}/discovery-runs`, { method: "POST", body: JSON.stringify(data) });
}
export function listDiscoveryRuns(projectId: string): Promise<ProspectDiscoveryRunListResponse> {
  return getJson(`${pj(projectId)}/discovery-runs?limit=20`);
}
export function getDiscoveryRun(projectId: string, id: string): Promise<ProspectDiscoveryRun> {
  return getJson(`${pj(projectId)}/discovery-runs/${id}`);
}
export function cancelDiscoveryRun(projectId: string, id: string): Promise<ProspectDiscoveryRun> {
  return prospectJson(`${pj(projectId)}/discovery-runs/${id}/cancel`, { method: "POST" });
}
export function listProspects(projectId: string, params: Record<string, string> = {}): Promise<ProspectListResponse> {
  const qs = new URLSearchParams(params).toString();
  return getJson(`${pj(projectId)}/prospects${qs ? `?${qs}` : ""}`);
}
export function getProspect(projectId: string, id: string): Promise<Prospect> {
  return getJson(`${pj(projectId)}/prospects/${id}`);
}
export function reviewProspect(projectId: string, id: string, data: Record<string, unknown>): Promise<Prospect> {
  return prospectJson(`${pj(projectId)}/prospects/${id}`, { method: "PATCH", body: JSON.stringify(data) });
}
export function prospectsCsvUrl(projectId: string): string {
  return `${apiBaseUrl}${pj(projectId)}/prospects/export.csv`;
}
// ── Stage 9 CRM ──────────────────────────────────────────────────────────
export interface CrmOrg { id:string; project_id:string; prospect_id?:string|null; name:string; website?:string|null; industry?:string|null; org_type:string; geography?:string|null; description?:string|null; identity_confidence?:number|null; verification_status:string; provenance?:string|null; contact_count:number; created_at:string; updated_at:string }
export interface CrmContact { id:string; project_id:string; organization_id?:string|null; prospect_id?:string|null; name:string; role?:string|null; email?:string|null; phone?:string|null; profile_url?:string|null; location?:string|null; source?:string|null; verification_status:string; notes?:string|null; organization_name?:string|null; created_at:string; updated_at:string }
export interface CrmInteraction { id:string; prospect_id?:string|null; organization_id?:string|null; contact_id?:string|null; interaction_type:string; direction:string; occurred_at:string; summary:string; notes?:string|null; outcome?:string|null; next_action?:string|null; source?:string|null; created_by:string; created_at:string }
export interface CrmFollowup { id:string; prospect_id?:string|null; organization_id?:string|null; contact_id?:string|null; action:string; reason?:string|null; priority:string; due_at?:string|null; status:string; source:string; dedup_key?:string|null; created_at:string; updated_at:string }
export interface CrmDraft { id:string; prospect_id?:string|null; organization_id?:string|null; contact_id?:string|null; draft_type:string; subject?:string|null; body:string; generation_source:string; context_refs?:Record<string,unknown>|null; status:string; created_by:string; created_at:string; updated_at:string }
export interface CrmStats { total_prospects:number; by_lifecycle:Record<string,number>; organizations:number; contacts:number; interactions:number; pending_followups:number; overdue_followups:number; drafts:number; conversions:number; losses:number }
export interface RelationshipSummary { prospect_id:string; prospect_name:string; lifecycle_status:string; identity_confidence?:number|null; identity_classification?:string|null; verification_status?:string|null; qualification_score?:number|null; engagement_level:string; last_interaction_at?:string|null; open_followups:number; pending_drafts:number; known_interests:string[]; missing_info:string[]; recommended_action?:string|null; risks:string[]; organization?:string|null; contacts_count:number }

const _compatBase = (p: string) => `/api/v1/projects/${p}`;
// consoles expect an axios-style {data} envelope
const api = {
  get: async <T>(path: string) => ({ data: await getJson<T>(path) }),
  post: async <T>(path: string, body?: unknown) =>
    ({ data: await mutateJson<T>(path, "POST", body ?? {}) }),
  patch: async <T>(path: string, body?: unknown) =>
    ({ data: await mutateJson<T>(path, "PATCH", body ?? {}) }),
  delete: async <T = unknown>(path: string) =>
    ({ data: await mutateJson<T>(path, "DELETE") }),
};
const base = _compatBase;

export const crmApi = {
  stats: (p:string)=>api.get<CrmStats>(`${base(p)}/crm/stats`),
  orgs: (p:string,q?:string)=>api.get<{items:CrmOrg[];total:number}>(`${base(p)}/crm/organizations${q?`?q=${encodeURIComponent(q)}`:''}`),
  createOrg: (p:string,d:Record<string,unknown>)=>api.post<CrmOrg>(`${base(p)}/crm/organizations`,d),
  updateOrg: (p:string,id:string,d:Record<string,unknown>)=>api.patch<CrmOrg>(`${base(p)}/crm/organizations/${id}`,d),
  deleteOrg: (p:string,id:string)=>api.delete(`${base(p)}/crm/organizations/${id}`),
  contacts: (p:string,f?:{org_id?:string;prospect_id?:string;q?:string})=>{const ps=new URLSearchParams();if(f?.org_id)ps.set('org_id',f.org_id);if(f?.prospect_id)ps.set('prospect_id',f.prospect_id);if(f?.q)ps.set('q',f.q);const s=ps.toString();return api.get<{items:CrmContact[];total:number}>(`${base(p)}/crm/contacts${s?`?${s}`:''}`)},
  createContact: (p:string,d:Record<string,unknown>)=>api.post<CrmContact>(`${base(p)}/crm/contacts`,d),
  updateContact: (p:string,id:string,d:Record<string,unknown>)=>api.patch<CrmContact>(`${base(p)}/crm/contacts/${id}`,d),
  deleteContact: (p:string,id:string)=>api.delete(`${base(p)}/crm/contacts/${id}`),
  lifecycle: (p:string,pid:string,to:string,reason?:string)=>api.post<{prospect_id:string;lifecycle_status:string}>(`${base(p)}/crm/prospects/${pid}/lifecycle`,{to_status:to,reason,actor:'user'}),
  lifecycleHistory: (p:string,pid:string)=>api.get<unknown[]>(`${base(p)}/crm/prospects/${pid}/lifecycle/history`),
  interactions: (p:string,f?:{prospect_id?:string;org_id?:string})=>{const ps=new URLSearchParams();if(f?.prospect_id)ps.set('prospect_id',f.prospect_id);if(f?.org_id)ps.set('org_id',f.org_id);const s=ps.toString();return api.get<{items:CrmInteraction[];total:number}>(`${base(p)}/crm/interactions${s?`?${s}`:''}`)},
  createInteraction: (p:string,d:Record<string,unknown>)=>api.post<CrmInteraction>(`${base(p)}/crm/interactions`,d),
  deleteInteraction: (p:string,id:string)=>api.delete(`${base(p)}/crm/interactions/${id}`),
  followups: (p:string,status?:string)=>api.get<{items:CrmFollowup[];total:number}>(`${base(p)}/crm/followups${status?`?status=${status}`:''}`),
  createFollowup: (p:string,d:Record<string,unknown>)=>api.post<CrmFollowup>(`${base(p)}/crm/followups`,d),
  generateFollowups: (p:string,pid?:string)=>api.post<{created:number;skipped_duplicate:number}>(`${base(p)}/crm/followups/generate`,{prospect_id:pid??null,max_per_prospect:3}),
  updateFollowup: (p:string,id:string,d:Record<string,unknown>)=>api.patch<CrmFollowup>(`${base(p)}/crm/followups/${id}`,d),
  drafts: (p:string,pid?:string)=>api.get<{items:CrmDraft[];total:number}>(`${base(p)}/crm/drafts${pid?`?prospect_id=${pid}`:''}`),
  createDraft: (p:string,d:Record<string,unknown>)=>api.post<CrmDraft>(`${base(p)}/crm/drafts`,d),
  generateDraft: (p:string,pid:string,type:string,contactId?:string)=>api.post<CrmDraft>(`${base(p)}/crm/drafts/generate/${pid}?draft_type=${type}${contactId?`&contact_id=${contactId}`:''}`,{}),
  updateDraft: (p:string,id:string,d:Record<string,unknown>)=>api.patch<CrmDraft>(`${base(p)}/crm/drafts/${id}`,d),
  conversions: (p:string)=>api.get<{items:unknown[];total:number}>(`${base(p)}/crm/conversions`),
  createConversion: (p:string,d:Record<string,unknown>)=>api.post(`${base(p)}/crm/conversions`,d),
  relationship: (p:string,pid:string)=>api.get<RelationshipSummary>(`${base(p)}/crm/prospects/${pid}/relationship`),
};
// ── Stage 10 Campaigns ───────────────────────────────────────────────────
export interface Campaign { id:string; name:string; description?:string|null; objective?:string|null; campaign_type:string; channel:string; status:string; scheduled_at?:string|null; started_at?:string|null; completed_at?:string|null; max_recipients:number; max_per_day:number; approval_id?:string|null; created_at:string }
export interface CampaignRecipient { id:string; campaign_id:string; prospect_id?:string|null; contact_id?:string|null; channel_address?:string|null; state:string; attempts:number; last_error?:string|null; eligibility_reason?:string|null; sent_at?:string|null }
export interface CampaignApproval { id:string; campaign_id:string; action:string; channel:string; max_recipients:number; max_per_day:number; expires_at?:string|null; status:string; approver?:string|null; decided_at?:string|null }
export interface CampaignStats { by_state:Record<string,number>; events:Record<string,number> }
export interface ExecStatus { execution_disabled:boolean; channels:{channel:string;configured:boolean;mode:string;note?:string|null}[] }

export const campaignsApi = {
  list: (p:string,status?:string)=>api.get<{items:Campaign[];total:number}>(`${base(p)}/campaigns${status?`?status=${status}`:''}`),
  get: (p:string,id:string)=>api.get<Campaign&{stats:CampaignStats}>(`${base(p)}/campaigns/${id}`),
  create: (p:string,d:Record<string,unknown>)=>api.post<Campaign>(`${base(p)}/campaigns`,d),
  update: (p:string,id:string,d:Record<string,unknown>)=>api.patch<Campaign>(`${base(p)}/campaigns/${id}`,d),
  transition: (p:string,id:string,to:string)=>api.post<Campaign>(`${base(p)}/campaigns/${id}/transition`,{to_status:to,actor:'user'}),
  duplicate: (p:string,id:string)=>api.post<Campaign>(`${base(p)}/campaigns/${id}/duplicate`,{}),
  schedule: (p:string,id:string,at?:string)=>api.post<{job_id:string;status:string}>(`${base(p)}/campaigns/${id}/schedule`,{scheduled_at:at??null}),
  execute: (p:string,id:string)=>api.post<Record<string,number>>(`${base(p)}/campaigns/${id}/execute`,{}),
  recipients: (p:string,id:string,state?:string)=>api.get<{items:CampaignRecipient[];total:number}>(`${base(p)}/campaigns/${id}/recipients${state?`?state=${state}`:''}`),
  buildRecipients: (p:string,id:string)=>api.post<{created:number;excluded:number}>(`${base(p)}/campaigns/${id}/build-recipients`,{}),
  requestApproval: (p:string,id:string,d:Record<string,unknown>)=>api.post<CampaignApproval>(`${base(p)}/campaigns/${id}/approvals`,d),
  decideApproval: (p:string,aid:string,approve:boolean)=>api.post<CampaignApproval>(`${base(p)}/approvals/${aid}/decide?approve=${approve}&approver=user`,{}),
  revokeApproval: (p:string,aid:string)=>api.post<CampaignApproval>(`${base(p)}/approvals/${aid}/revoke`,{}),
  stats: (p:string,id:string)=>api.get<CampaignStats>(`${base(p)}/campaigns/${id}/stats`),
  projectStats: (p:string)=>api.get<{campaigns:Record<string,number>;recipients:Record<string,number>}>(`${base(p)}/stats`),
  channels: (p:string)=>api.get<{items:ExecStatus['channels']}>(`${base(p)}/channels`),
  execStatus: (p:string)=>api.get<ExecStatus>(`${base(p)}/execution/status`),
  killSwitch: (p:string,disabled:boolean)=>api.post<{execution_disabled:boolean}>(`${base(p)}/execution/kill-switch`,{disabled,actor:'user'}),
  suppressions: (p:string)=>api.get<{items:{id:string;channel?:string|null;address:string;reason:string}[]}>(`${base(p)}/suppressions`),
  addSuppression: (p:string,d:{channel?:string;address:string;reason?:string})=>api.post(`${base(p)}/suppressions`,d),
  experiments: (p:string)=>api.get<{items:unknown[];total:number}>(`${base(p)}/experiments`),

  approvals: (p:string)=>api.get<{items:CampaignApproval[];total:number}>(`${base(p)}/approvals`),
  autonomy: (p:string)=>api.get<{level:number;levels:Record<string,number>}>(`${base(p)}/autonomy`),
  setAutonomy: (p:string,level:string)=>api.post<{autonomy_level:string}>(`${base(p)}/autonomy`,{level}),
  budget: (p:string)=>api.get<{budget:Record<string,unknown>;paid_execution_enabled:boolean;frequency_caps:Record<string,unknown>}>(`${base(p)}/budget`),
  setBudget: (p:string,d:Record<string,unknown>)=>api.post(`${base(p)}/budget`,d),
  setFreqCaps: (p:string,d:Record<string,unknown>)=>api.post(`${base(p)}/frequency-caps`,d),
  segmentPreview: (p:string,d:Record<string,unknown>)=>api.post<{eligible:number;excluded:number}>(`${base(p)}/segments/preview`,d),
  plan: (p:string)=>api.get<{recommendations:{type:string;objective:string;audience_size:number;evidence:string;missing:string[];previously_run:boolean}[];learnings:{title:string;insight:string}[];funnel:Record<string,number>}>(`${base(p)}/plan`),
  exportCsvUrl: (p:string,id:string)=>`${base(p)}/campaigns/${id}/export.csv`,
  genContent: (p:string,id:string,d:{draft_type:string;use_llm?:boolean})=>api.post<{subject:string;body:string;source:string}>(`${base(p)}/campaigns/${id}/content`,d),
};


const gb = (p:string)=>`/api/v1/projects/${p}`;

export const growthApi = {
  metrics: (p:string,days=30)=>getJson<Record<string, unknown>>(`${gb(p)}/growth/metrics?days=${days}`),
  attribution: (p:string)=>getJson<Record<string, unknown>>(`${gb(p)}/growth/attribution`),
  optimize: (p:string)=>mutateJson<Record<string, unknown>>(`${gb(p)}/growth/optimize`,'POST',{}),
  opportunities: (p:string)=>getJson<{items:Record<string,unknown>[];total:number}>(`${gb(p)}/growth/opportunities`),
  recommendations: (p:string)=>getJson<{items:Record<string,unknown>[]}>(`${gb(p)}/growth/recommendations`),
  evaluateExperiment: (p:string,eid:string)=>getJson<Record<string, unknown>>(`${gb(p)}/growth/experiments/${eid}/evaluate`),
  schedule: (p:string)=>mutateJson<Record<string, unknown>>(`${gb(p)}/growth/schedule`,'POST',{}),
  getSchedule: (p:string)=>getJson<{items:Record<string,unknown>[]}>(`${gb(p)}/growth/schedule`),
};

export const loopsApi = {
  list: (p:string)=>getJson<{items:Record<string,unknown>[]}>(`${gb(p)}/loops`),
  create: (p:string,d:Record<string,unknown>)=>mutateJson<Record<string, unknown>>(`${gb(p)}/loops`,'POST',d),
  transition: (p:string,id:string,to:string)=>mutateJson<Record<string, unknown>>(`${gb(p)}/loops/${id}/transition?to=${to}`,'POST',{}),
  runCycle: (p:string,id:string)=>mutateJson<Record<string, unknown>>(`${gb(p)}/loops/${id}/cycle`,'POST',{}),
  cycles: (p:string,id:string)=>getJson<{items:Record<string,unknown>[]}>(`${gb(p)}/loops/${id}/cycles`),
};

export const killswitchApi = {
  get: (p:string)=>getJson<{global_env_disabled:boolean;project_disabled:boolean}>(`${gb(p)}/growth-killswitch`),
  set: (p:string,disabled:boolean)=>mutateJson<{project_disabled:boolean}>(`${gb(p)}/growth-killswitch?disabled=${disabled}`,'POST',{}),
};

export interface OppDiscoveryRun { id:string; project_id:string; job_id?:string|null; status:string; parameters?:Record<string,unknown>|null; stats?:Record<string,unknown>|null; error?:string|null; created_by:string; created_at:string; started_at?:string|null; finished_at?:string|null }
export const oppDiscoveryApi = {
  create: (p:string)=>mutateJson<OppDiscoveryRun>(`${gb(p)}/opportunity-discovery-runs`,'POST',{}),
  list: (p:string)=>getJson<{items:OppDiscoveryRun[];total:number}>(`${gb(p)}/opportunity-discovery-runs`),
  get: (p:string,id:string)=>getJson<OppDiscoveryRun>(`${gb(p)}/opportunity-discovery-runs/${id}`),
};

export type IndirectDiscoveryRun = OppDiscoveryRun;
export const indirectDiscoveryApi = {
  create: (p:string)=>mutateJson<IndirectDiscoveryRun>(`${gb(p)}/indirect-opportunity-runs`,'POST',{}),
  list: (p:string)=>getJson<{items:IndirectDiscoveryRun[];total:number}>(`${gb(p)}/indirect-opportunity-runs`),
  get: (p:string,id:string)=>getJson<IndirectDiscoveryRun>(`${gb(p)}/indirect-opportunity-runs/${id}`),
};

export interface BusinessConstraint {
  id: string; project_id: string; run_id?: string | null;
  opportunity_id?: string | null; title: string; description: string;
  constraint_type: string; jurisdiction?: string | null;
  source_name?: string | null; source_url?: string | null;
  severity: string; confidence?: number | null; validity: string;
  exemption_type: string; exemption_details?: string | null;
  requires_professional_review: boolean; status: string;
  metadata?: Record<string, unknown> | null;
  created_at: string; updated_at: string;
}
export const constraintApi = {
  list: (p:string,opts?:{type?:string;severity?:string;status?:string;jurisdiction?:string;reviewOnly?:boolean})=>{
    const q=new URLSearchParams();
    if(opts?.type)q.set('constraint_type',opts.type);
    if(opts?.severity)q.set('severity',opts.severity);
    if(opts?.status)q.set('status',opts.status);
    if(opts?.jurisdiction)q.set('jurisdiction',opts.jurisdiction);
    if(opts?.reviewOnly)q.set('review_only','true');
    const qs=q.toString();
    return getJson<{items:BusinessConstraint[];total:number}>(`${gb(p)}/constraints${qs?`?${qs}`:''}`);
  },
  get: (p:string,id:string)=>getJson<BusinessConstraint>(`${gb(p)}/constraints/${id}`),
  setStatus: (p:string,id:string,status:string)=>mutateJson<BusinessConstraint>(`${gb(p)}/constraints/${id}`,'PATCH',{status}),
};
export const constraintDiscoveryApi = {
  create: (p:string)=>mutateJson<IndirectDiscoveryRun>(`${gb(p)}/constraint-discovery-runs`,'POST',{}),
  list: (p:string)=>getJson<{items:IndirectDiscoveryRun[];total:number}>(`${gb(p)}/constraint-discovery-runs`),
  get: (p:string,id:string)=>getJson<IndirectDiscoveryRun>(`${gb(p)}/constraint-discovery-runs/${id}`),
};

export interface PathwayOption {
  id: string; project_id: string; run_id?: string | null;
  opportunity_id?: string | null; title: string; description: string;
  pathway_type: string;
  estimated_cost?: string | null; complexity?: string | null;
  time_to_value?: string | null; scalability?: string | null;
  risk?: string | null; potential_value?: string | null;
  prerequisites?: string[] | null; missing_information?: string[] | null;
  advantages?: string[] | null; disadvantages?: string[] | null;
  dependencies?: string[] | null;
  is_recommended: boolean; recommendation_reasoning?: string | null;
  confidence?: number | null; status: string;
  metadata?: Record<string, unknown> | null;
  created_at: string; updated_at: string;
}
export const pathwayApi = {
  list: (p:string,opts?:{runId?:string;opportunityId?:string;recommendedOnly?:boolean})=>{
    const q=new URLSearchParams();
    if(opts?.runId)q.set('run_id',opts.runId);
    if(opts?.opportunityId)q.set('opportunity_id',opts.opportunityId);
    if(opts?.recommendedOnly)q.set('recommended_only','true');
    const qs=q.toString();
    return getJson<{items:PathwayOption[];total:number}>(`${gb(p)}/pathway-options${qs?`?${qs}`:''}`);
  },
  setStatus: (p:string,id:string,status:string)=>mutateJson<PathwayOption>(`${gb(p)}/pathway-options/${id}`,'PATCH',{status}),
};
export const pathwayAnalysisApi = {
  create: (p:string,parameters?:Record<string,unknown>)=>mutateJson<IndirectDiscoveryRun>(`${gb(p)}/pathway-analysis-runs`,'POST',{parameters}),
  list: (p:string)=>getJson<{items:IndirectDiscoveryRun[];total:number}>(`${gb(p)}/pathway-analysis-runs`),
};

export interface ValidationAssessment {
  id: string; project_id: string; run_id: string;
  opportunity_id: string; outcome: string; status: string;
  evidence_count: number; credible_count: number; fresh_count: number;
  independent_sources: number; duplicate_sources: number;
  contradictions: number; evidence_quality?: number | null;
  demand_assessment?: string | null; pain_assessment?: string | null;
  market_relevance?: string | null;
  assumptions?: {text:string;status:string;reason?:string|null}[] | null;
  reasoning?: string | null; requires_review: boolean;
  assessed_by?: string | null;
  metadata?: Record<string, unknown> | null;
  created_at: string; updated_at: string;
}
export const validationApi = {
  list: (p:string,opts?:{opportunityId?:string;outcome?:string;status?:string;runId?:string})=>{
    const q=new URLSearchParams();
    if(opts?.opportunityId)q.set('opportunity_id',opts.opportunityId);
    if(opts?.outcome)q.set('outcome',opts.outcome);
    if(opts?.status)q.set('status',opts.status);
    if(opts?.runId)q.set('run_id',opts.runId);
    const qs=q.toString();
    return getJson<{items:ValidationAssessment[];total:number}>(`${gb(p)}/validation-assessments${qs?`?${qs}`:''}`);
  },
  setStatus: (p:string,id:string,status:string)=>mutateJson<ValidationAssessment>(`${gb(p)}/validation-assessments/${id}`,'PATCH',{status}),
};
export const validationRunApi = {
  create: (p:string,parameters?:Record<string,unknown>)=>mutateJson<IndirectDiscoveryRun>(`${gb(p)}/validation-runs`,'POST',{parameters}),
  list: (p:string)=>getJson<{items:IndirectDiscoveryRun[];total:number}>(`${gb(p)}/validation-runs`),
};

export interface FeasibilityAssessment {
  id: string; project_id: string; run_id: string;
  opportunity_id: string; validation_assessment_id?: string | null;
  outcome: string; status: string;
  feasibility_score?: number | null;
  dimensions?: Record<string, string> | null;
  required_resources?: string[] | null;
  dependencies?: string[] | null;
  implementation_difficulties?: string[] | null;
  risk_register?: {title:string;category?:string;likelihood:string;impact:string;severity:string;mitigation?:string|null}[] | null;
  scenarios?: Record<string, {description?:string;key_assumptions?:string[];evidence_basis?:string[]}> | null;
  financial_data_note?: string | null;
  conditions?: string[] | null;
  reasoning?: string | null; requires_review: boolean;
  assessed_by?: string | null;
  metadata?: Record<string, unknown> | null;
  created_at: string; updated_at: string;
}
export const feasibilityApi = {
  list: (p:string,opts?:{opportunityId?:string;outcome?:string;status?:string;runId?:string})=>{
    const q=new URLSearchParams();
    if(opts?.opportunityId)q.set('opportunity_id',opts.opportunityId);
    if(opts?.outcome)q.set('outcome',opts.outcome);
    if(opts?.status)q.set('status',opts.status);
    if(opts?.runId)q.set('run_id',opts.runId);
    const qs=q.toString();
    return getJson<{items:FeasibilityAssessment[];total:number}>(`${gb(p)}/feasibility-assessments${qs?`?${qs}`:''}`);
  },
  setStatus: (p:string,id:string,status:string)=>mutateJson<FeasibilityAssessment>(`${gb(p)}/feasibility-assessments/${id}`,'PATCH',{status}),
};
export const feasibilityRunApi = {
  create: (p:string,parameters?:Record<string,unknown>)=>mutateJson<IndirectDiscoveryRun>(`${gb(p)}/feasibility-runs`,'POST',{parameters}),
  list: (p:string)=>getJson<{items:IndirectDiscoveryRun[];total:number}>(`${gb(p)}/feasibility-runs`),
};

export interface OpportunityDecision {
  id: string; project_id: string; run_id: string;
  opportunity_id: string; opportunity_title?: string | null;
  decision: string; approval_status: string;
  decided_by_user?: string | null; user_note?: string | null;
  score?: number | null;
  score_breakdown?: Record<string, {value:number;weight:number;contribution:number}> | null;
  reasoning?: string | null; risk_factors?: string[] | null;
  prerequisites?: string[] | null;
  next_action?: {action_type?:string;objective?:string;required_inputs?:string[];expected_output?:string;dependencies?:string[];estimated_effort?:string;success_criteria?:string;requires_approval?:boolean;experiment_id?:string} | null;
  confidence?: number | null; requires_review: boolean;
  experiment_id?: string | null; experiment_status?: string | null;
  status: string;
  metadata?: Record<string, unknown> | null;
  created_at: string; updated_at: string;
}
export const decisionApi = {
  list: (p:string,opts?:{opportunityId?:string;decision?:string;approvalStatus?:string;status?:string;runId?:string;minScore?:number})=>{
    const q=new URLSearchParams();
    if(opts?.opportunityId)q.set('opportunity_id',opts.opportunityId);
    if(opts?.decision)q.set('decision',opts.decision);
    if(opts?.approvalStatus)q.set('approval_status',opts.approvalStatus);
    if(opts?.status)q.set('status',opts.status);
    if(opts?.runId)q.set('run_id',opts.runId);
    if(opts?.minScore!=null)q.set('min_score',String(opts.minScore));
    const qs=q.toString();
    return getJson<{items:OpportunityDecision[];total:number}>(`${gb(p)}/opportunity-decisions${qs?`?${qs}`:''}`);
  },
  setApproval: (p:string,id:string,approval_status:string,note?:string)=>mutateJson<OpportunityDecision>(`${gb(p)}/opportunity-decisions/${id}`,'PATCH',{approval_status,note}),
};
export const decisionRunApi = {
  create: (p:string,parameters?:Record<string,unknown>)=>mutateJson<IndirectDiscoveryRun>(`${gb(p)}/decision-runs`,'POST',{parameters}),
  list: (p:string)=>getJson<{items:IndirectDiscoveryRun[];total:number}>(`${gb(p)}/decision-runs`),
};

export interface PipelineStep {
  key: string; label: string; kind: string; status: string;
  run_id?: string | null; sub_status?: string | null;
  stats?: Record<string, unknown> | null; error?: string | null;
  started_at?: string | null; finished_at?: string | null;
}
export interface IntelligencePipelineRun {
  id: string; project_id: string; job_id?: string | null;
  status: string; parameters?: Record<string, unknown> | null;
  steps?: PipelineStep[] | null; stats?: Record<string, unknown> | null;
  error?: string | null; created_by: string;
  created_at: string; started_at?: string | null; finished_at?: string | null;
}
export const pipelineApi = {
  create: (p:string,parameters?:Record<string,unknown>)=>mutateJson<IntelligencePipelineRun>(`${gb(p)}/intelligence-pipeline-runs`,'POST',{parameters}),
  list: (p:string,status?:string)=>{
    const q=status?`?run_status=${status}`:'';
    return getJson<{items:IntelligencePipelineRun[];total:number}>(`${gb(p)}/intelligence-pipeline-runs${q}`);
  },
  get: (p:string,id:string)=>getJson<IntelligencePipelineRun>(`${gb(p)}/intelligence-pipeline-runs/${id}`),
  cancel: (p:string,id:string)=>mutateJson<IntelligencePipelineRun>(`${gb(p)}/intelligence-pipeline-runs/${id}/cancel`,'POST',{}),
};

// ── Stage 14.1: cybersecurity authorization & assessments ─────────────────

export interface SecurityScopeTarget { type: string; value: string }
export interface SecurityScope {
  id: string; project_id: string; name: string;
  status: string; stored_status?: string;
  authorized_targets: SecurityScopeTarget[];
  permitted_types: string[]; prohibited_types: string[];
  authorization_ref?: string | null;
  valid_from?: string | null; expires_at?: string | null;
  max_requests_per_minute: number; max_concurrent_jobs: number;
  allowed_windows?: {days?:number[];start?:string;end?:string}[] | null;
  notes?: string | null; created_by: string;
  approved_by?: string | null; approved_at?: string | null;
  revoked_by?: string | null; revoked_at?: string | null;
  created_at: string; updated_at: string;
}
export interface SecurityAsset {
  id: string; project_id: string; name: string; asset_type: string;
  value: string; owner_contact?: string | null; notes?: string | null;
  metadata?: Record<string, unknown> | null; created_by: string;
  created_at: string; updated_at: string;
}
export interface SecurityPolicy {
  id: string; project_id: string; name: string; enabled: boolean;
  rules?: Record<string, unknown> | null; notes?: string | null;
  created_by: string; created_at: string; updated_at: string;
}
export interface SecurityScanProfile {
  id: string; project_id: string; scope_id?: string | null;
  name: string; assessment_type: string;
  parameters?: Record<string, unknown> | null;
  timeout_seconds: number; enabled: boolean; created_by: string;
  created_at: string; updated_at: string;
}
export interface SecurityAssessment {
  id: string; project_id: string; scope_id: string;
  scan_profile_id?: string | null; assessment_type: string;
  target: string; status: string;
  policy_decision?: {allowed?:boolean;reason?:string;checks?:{check:string;ok:boolean;detail:string}[]} | null;
  job_id?: string | null; requested_by: string; notes?: string | null;
  result?: Record<string, unknown> | null; error?: string | null;
  cancel_requested_at?: string | null; cancel_requested_by?: string | null;
  created_at: string; started_at?: string | null; finished_at?: string | null;
}
export interface SecurityAuditEvent {
  id: string; project_id: string; scope_id?: string | null;
  assessment_id?: string | null; event_type: string; actor: string;
  details?: Record<string, unknown> | null; created_at: string;
}
export interface SecurityKillSwitch { global_env_disabled: boolean; project_disabled: boolean }

export const securityApi = {
  killswitch: (p:string)=>getJson<SecurityKillSwitch>(`${gb(p)}/security/killswitch`),
  setKillswitch: (p:string,disabled:boolean)=>mutateJson<{project_disabled:boolean}>(`${gb(p)}/security/killswitch`,'POST',{disabled}),
  listScopes: (p:string,status?:string)=>{
    const q=status?`?scope_status=${status}`:'';
    return getJson<{items:SecurityScope[];total:number}>(`${gb(p)}/security/scopes${q}`);
  },
  getScope: (p:string,id:string)=>getJson<SecurityScope>(`${gb(p)}/security/scopes/${id}`),
  createScope: (p:string,data:Partial<SecurityScope>&{authorized_targets:SecurityScopeTarget[]})=>mutateJson<SecurityScope>(`${gb(p)}/security/scopes`,'POST',data),
  scopeAction: (p:string,id:string,action:'approve'|'suspend'|'resume'|'revoke')=>mutateJson<SecurityScope>(`${gb(p)}/security/scopes/${id}/${action}`,'POST',{}),
  listAssets: (p:string)=>getJson<{items:SecurityAsset[];total:number}>(`${gb(p)}/security/assets`),
  createAsset: (p:string,data:Partial<SecurityAsset>)=>mutateJson<SecurityAsset>(`${gb(p)}/security/assets`,'POST',data),
  listPolicies: (p:string)=>getJson<{items:SecurityPolicy[];total:number}>(`${gb(p)}/security/policies`),
  createPolicy: (p:string,data:Partial<SecurityPolicy>)=>mutateJson<SecurityPolicy>(`${gb(p)}/security/policies`,'POST',data),
  updatePolicy: (p:string,id:string,data:Partial<SecurityPolicy>)=>mutateJson<SecurityPolicy>(`${gb(p)}/security/policies/${id}`,'PATCH',data),
  listProfiles: (p:string)=>getJson<{items:SecurityScanProfile[];total:number}>(`${gb(p)}/security/scan-profiles`),
  createProfile: (p:string,data:Partial<SecurityScanProfile>)=>mutateJson<SecurityScanProfile>(`${gb(p)}/security/scan-profiles`,'POST',data),
  listAssessments: (p:string,opts?:{status?:string;scopeId?:string})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('assessment_status',opts.status);
    if(opts?.scopeId)q.set('scope_id',opts.scopeId);
    const qs=q.toString();
    return getJson<{items:SecurityAssessment[];total:number}>(`${gb(p)}/security/assessments${qs?`?${qs}`:''}`);
  },
  getAssessment: (p:string,id:string)=>getJson<SecurityAssessment>(`${gb(p)}/security/assessments/${id}`),
  requestAssessment: (p:string,data:{scope_id:string;assessment_type:string;targets:string[];scan_profile_id?:string;notes?:string})=>mutateJson<SecurityAssessment>(`${gb(p)}/security/assessments`,'POST',data),
  cancelAssessment: (p:string,id:string)=>mutateJson<SecurityAssessment>(`${gb(p)}/security/assessments/${id}/cancel`,'POST',{}),
  listAudit: (p:string,opts?:{eventType?:string;scopeId?:string;limit?:number})=>{
    const q=new URLSearchParams();
    if(opts?.eventType)q.set('event_type',opts.eventType);
    if(opts?.scopeId)q.set('scope_id',opts.scopeId);
    if(opts?.limit)q.set('limit',String(opts.limit));
    const qs=q.toString();
    return getJson<{items:SecurityAuditEvent[];total:number}>(`${gb(p)}/security/audit${qs?`?${qs}`:''}`);
  },
};

// ── Stage 14.2: asset discovery & inventory ───────────────────────────────

export interface InventoryAsset {
  id: string; project_id: string; scope_id?: string | null;
  asset_type: string; identifier: string;
  parent_asset_id?: string | null;
  discovery_source: string;
  verification_state: string; state: string; miss_count: number;
  risk_state: string; in_scope: boolean;
  metadata?: Record<string, unknown> | null;
  first_seen_at: string; last_seen_at: string;
  created_by: string; created_at: string; updated_at: string;
}
export interface AssetRelationship {
  id: string; project_id: string;
  source: { id: string; asset_type?: string | null; identifier?: string | null };
  target: { id: string; asset_type?: string | null; identifier?: string | null };
  relationship_type: string;
  evidence?: Record<string, unknown> | null;
  discovery_source: string;
  first_seen_at: string; last_seen_at: string;
}
export interface AssetEvent {
  id: string; project_id: string; asset_id: string;
  run_id?: string | null; event_type: string;
  details?: Record<string, unknown> | null; created_at: string;
}
export interface AssetDetail {
  asset: InventoryAsset;
  relationships: AssetRelationship[];
  events: AssetEvent[];
}
export interface InventoryGraph {
  nodes: { id: string; asset_type: string; identifier: string;
           state: string; verification_state: string;
           scope_id?: string | null }[];
  edges: { id: string; source: string; target: string;
           type: string; evidence?: Record<string, unknown> | null }[];
  total_assets: number;
}
export interface DiscoveryRun {
  id: string; project_id: string; scope_id: string;
  job_id?: string | null; methods: string[]; targets?: string[] | null;
  status: string; stats?: Record<string, unknown> | null;
  error?: string | null; requested_by: string;
  cancel_requested_at?: string | null;
  created_at: string; started_at?: string | null; finished_at?: string | null;
}
export interface InventoryExport {
  project_id: string; exported_at: string; asset_count: number;
  assets: Record<string, unknown>[];
  relationships: Record<string, unknown>[];
}

export const securityInventoryApi = {
  list: (p:string,opts?:{assetType?:string;state?:string;verificationState?:string;scopeId?:string;inScope?:boolean;q?:string})=>{
    const q=new URLSearchParams();
    if(opts?.assetType)q.set('asset_type',opts.assetType);
    if(opts?.state)q.set('state',opts.state);
    if(opts?.verificationState)q.set('verification_state',opts.verificationState);
    if(opts?.scopeId)q.set('scope_id',opts.scopeId);
    if(opts?.inScope!=null)q.set('in_scope',String(opts.inScope));
    if(opts?.q)q.set('q',opts.q);
    const qs=q.toString();
    return getJson<{items:InventoryAsset[];total:number}>(`${gb(p)}/security/inventory${qs?`?${qs}`:''}`);
  },
  export: (p:string)=>getJson<InventoryExport>(`${gb(p)}/security/inventory/export`),
  importAssets: (p:string,assets:{type:string;identifier:string;scope_id?:string;verification_state?:string;risk_state?:string;metadata?:Record<string,unknown>}[])=>
    mutateJson<{items:InventoryAsset[];created:number;duplicates:number}>(`${gb(p)}/security/inventory/assets`,'POST',{assets}),
  detail: (p:string,id:string)=>getJson<AssetDetail>(`${gb(p)}/security/inventory/assets/${id}`),
  events: (p:string,id:string)=>getJson<{items:AssetEvent[];total:number}>(`${gb(p)}/security/inventory/assets/${id}/events`),
  graph: (p:string,opts?:{scopeId?:string})=>{
    const q=opts?.scopeId?`?scope_id=${opts.scopeId}`:'';
    return getJson<InventoryGraph>(`${gb(p)}/security/inventory/graph${q}`);
  },
  createRun: (p:string,data:{scope_id:string;methods:string[];targets?:string[];assets?:Record<string,unknown>[]})=>
    mutateJson<DiscoveryRun>(`${gb(p)}/security/discovery-runs`,'POST',data),
  listRuns: (p:string,opts?:{status?:string;scopeId?:string})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('run_status',opts.status);
    if(opts?.scopeId)q.set('scope_id',opts.scopeId);
    const qs=q.toString();
    return getJson<{items:DiscoveryRun[];total:number}>(`${gb(p)}/security/discovery-runs${qs?`?${qs}`:''}`);
  },
  getRun: (p:string,id:string)=>getJson<DiscoveryRun>(`${gb(p)}/security/discovery-runs/${id}`),
  cancelRun: (p:string,id:string)=>mutateJson<DiscoveryRun>(`${gb(p)}/security/discovery-runs/${id}/cancel`,'POST',{}),
};

// ── Stage 14.3: vulnerability intelligence ───────────────────────────────

export interface SoftwareComponent {
  id: string; project_id: string; asset_id: string;
  asset_identifier?: string | null; asset_type?: string | null;
  vendor?: string | null; product: string;
  component?: string | null; version?: string | null;
  ecosystem?: string | null; version_confidence: string;
  detection_source: string; evidence?: Record<string, unknown> | null;
  created_by: string; created_at?: string | null;
}
export interface VulnFinding {
  id: string; project_id: string; asset_id: string;
  asset_identifier?: string | null; asset_type?: string | null;
  component_id?: string | null; component?: SoftwareComponent | null;
  cve_id: string; vuln_id: string; title?: string | null;
  state: string; confidence: string; status: string;
  suppression_reason?: string | null;
  severity: string; cvss_score?: number | null;
  cisa_kev: boolean; affected_version?: string | null;
  remediation?: { url?: string; tags?: string[] }[] | null;
  evidence?: Record<string, unknown> | null;
  source: string; source_url?: string | null;
  published_at?: string | null; modified_at?: string | null;
  discovered_at?: string | null; last_checked_at?: string | null;
}
export interface VulnOverview {
  project_id: string;
  components: { total: number; with_version: number };
  findings: { total: number; open: number; cisa_kev: number;
              by_severity: Record<string, number>;
              by_state: Record<string, number> };
}
export interface VulnScanRun {
  id: string; project_id: string; scope_id: string;
  job_id?: string | null; component_count: number;
  status: string; stats?: Record<string, unknown> | null;
  error?: string | null; requested_by: string;
  cancel_requested_at?: string | null;
  created_at?: string | null; started_at?: string | null;
  finished_at?: string | null;
}
export interface CveDetail {
  cve_id: string; finding_count: number;
  findings: VulnFinding[];
  feed: { nvd?: Record<string, unknown> | null;
          kev?: Record<string, unknown> | null;
          osv?: Record<string, unknown> | null;
          errors?: Record<string, string> };
}
export interface VulnExport {
  project_id: string; exported_at: string;
  components: Record<string, unknown>[];
  findings: Record<string, unknown>[];
}

export const securityVulnApi = {
  overview: (p:string)=>getJson<VulnOverview>(`${gb(p)}/security/vulnerabilities/overview`),
  listFindings: (p:string,opts?:{assetId?:string;severity?:string;state?:string;status?:string;cveId?:string;kev?:boolean;q?:string})=>{
    const q=new URLSearchParams();
    if(opts?.assetId)q.set('asset_id',opts.assetId);
    if(opts?.severity)q.set('severity',opts.severity);
    if(opts?.state)q.set('state',opts.state);
    if(opts?.status)q.set('status',opts.status);
    if(opts?.cveId)q.set('cve_id',opts.cveId);
    if(opts?.kev!=null)q.set('kev',String(opts.kev));
    if(opts?.q)q.set('q',opts.q);
    const qs=q.toString();
    return getJson<{items:VulnFinding[];total:number}>(`${gb(p)}/security/vulnerabilities/findings${qs?`?${qs}`:''}`);
  },
  getFinding: (p:string,id:string)=>getJson<VulnFinding>(`${gb(p)}/security/vulnerabilities/findings/${id}`),
  setFindingStatus: (p:string,id:string,data:{status:string;suppression_reason?:string})=>
    mutateJson<VulnFinding>(`${gb(p)}/security/vulnerabilities/findings/${id}`,'PATCH',data),
  cveDetail: (p:string,cve:string)=>getJson<CveDetail>(`${gb(p)}/security/vulnerabilities/cves/${encodeURIComponent(cve)}`),
  exportFindings: (p:string)=>getJson<VulnExport>(`${gb(p)}/security/vulnerabilities/export`),
  listComponents: (p:string,opts?:{assetId?:string;product?:string;hasVersion?:boolean})=>{
    const q=new URLSearchParams();
    if(opts?.assetId)q.set('asset_id',opts.assetId);
    if(opts?.product)q.set('product',opts.product);
    if(opts?.hasVersion!=null)q.set('has_version',String(opts.hasVersion));
    const qs=q.toString();
    return getJson<{items:SoftwareComponent[];total:number}>(`${gb(p)}/security/software${qs?`?${qs}`:''}`);
  },
  addComponent: (p:string,data:{asset_id:string;product:string;vendor?:string;component?:string;version?:string;ecosystem?:string;version_confidence?:string;detection_source?:string;evidence?:Record<string,unknown>})=>
    mutateJson<SoftwareComponent>(`${gb(p)}/security/software`,'POST',data),
  createScan: (p:string,data:{scope_id:string;component_ids?:string[]})=>
    mutateJson<VulnScanRun>(`${gb(p)}/security/vuln-scans`,'POST',data),
  listScans: (p:string)=>getJson<{items:VulnScanRun[];total:number}>(`${gb(p)}/security/vuln-scans`),
  getScan: (p:string,id:string)=>getJson<VulnScanRun>(`${gb(p)}/security/vuln-scans/${id}`),
  cancelScan: (p:string,id:string)=>mutateJson<VulnScanRun>(`${gb(p)}/security/vuln-scans/${id}/cancel`,'POST',{}),
};

// ── Stage 14.4: security configuration & exposure assessment ────────────

export interface ConfigCheck {
  id: string; title: string; description: string;
  asset_types: string[]; method: string; severity: string;
  remediation?: string | null;
}
export interface ConfigFinding {
  id: string; project_id: string; asset_id: string;
  asset_identifier?: string | null; asset_type?: string | null;
  run_id?: string | null; check_id: string; check_title?: string | null;
  result: string; severity: string; confidence: string;
  status: string; suppression_reason?: string | null;
  detail?: string | null; evidence?: Record<string, unknown> | null;
  remediation?: string | null; method?: string | null;
  checked_at?: string | null;
  created_at?: string | null; updated_at?: string | null;
}
export interface ConfigAssessmentRun {
  id: string; project_id: string; scope_id: string;
  job_id?: string | null; asset_count: number;
  check_ids?: string[] | null;
  status: string; stats?: Record<string, unknown> | null;
  error?: string | null; requested_by: string;
  cancel_requested_at?: string | null;
  created_at?: string | null; started_at?: string | null;
  finished_at?: string | null;
}
export interface ConfigPostureItem {
  asset_id: string; asset_identifier?: string | null;
  asset_type?: string | null;
  checks: Record<string, { result: string; severity: string;
                          checked_at?: string | null }>;
  failed: number; warning: number; unable: number;
  passed: number; not_applicable: number;
  last_checked_at?: string | null;
}
export interface ConfigExport {
  project_id: string; exported_at: string;
  finding_count: number; findings: ConfigFinding[];
}

export const securityConfigApi = {
  listChecks: (p:string)=>getJson<{items:ConfigCheck[];total:number}>(`${gb(p)}/security/config-checks`),
  createAssessment: (p:string,data:{scope_id:string;asset_ids?:string[];check_ids?:string[]})=>
    mutateJson<ConfigAssessmentRun>(`${gb(p)}/security/config-assessments`,'POST',data),
  listAssessments: (p:string,opts?:{status?:string;scopeId?:string})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('run_status',opts.status);
    if(opts?.scopeId)q.set('scope_id',opts.scopeId);
    const qs=q.toString();
    return getJson<{items:ConfigAssessmentRun[];total:number}>(`${gb(p)}/security/config-assessments${qs?`?${qs}`:''}`);
  },
  getAssessment: (p:string,id:string)=>getJson<ConfigAssessmentRun>(`${gb(p)}/security/config-assessments/${id}`),
  cancelAssessment: (p:string,id:string)=>mutateJson<ConfigAssessmentRun>(`${gb(p)}/security/config-assessments/${id}/cancel`,'POST',{}),
  listFindings: (p:string,opts?:{assetId?:string;checkId?:string;result?:string;severity?:string;status?:string;runId?:string;q?:string})=>{
    const q=new URLSearchParams();
    if(opts?.assetId)q.set('asset_id',opts.assetId);
    if(opts?.checkId)q.set('check_id',opts.checkId);
    if(opts?.result)q.set('result',opts.result);
    if(opts?.severity)q.set('severity',opts.severity);
    if(opts?.status)q.set('status',opts.status);
    if(opts?.runId)q.set('run_id',opts.runId);
    if(opts?.q)q.set('q',opts.q);
    const qs=q.toString();
    return getJson<{items:ConfigFinding[];total:number}>(`${gb(p)}/security/config-findings${qs?`?${qs}`:''}`);
  },
  getFinding: (p:string,id:string)=>getJson<ConfigFinding>(`${gb(p)}/security/config-findings/${id}`),
  setFindingStatus: (p:string,id:string,data:{status:string;suppression_reason?:string})=>
    mutateJson<ConfigFinding>(`${gb(p)}/security/config-findings/${id}`,'PATCH',data),
  exportFindings: (p:string)=>getJson<ConfigExport>(`${gb(p)}/security/config-findings/export`),
  posture: (p:string)=>getJson<{items:ConfigPostureItem[];total:number}>(`${gb(p)}/security/config-posture`),
};

export interface ThreatFeed {
  id: string; title: string; description: string; url: string;
  indicator_types: string[]; cache_ttl_seconds: number;
  indicator_count?: number; last_ok?: string | null;
  last_error?: string | null;
}
export interface ThreatIndicator {
  id: string; project_id: string;
  indicator_type: string; value: string; source: string;
  source_ref?: string | null; confidence: string;
  context?: Record<string, unknown> | null;
  published_at?: string | null; first_seen_at?: string | null;
  last_seen_at?: string | null; expires_at?: string | null;
  status: string; created_at?: string | null;
}
export interface ThreatAlert {
  id: string; project_id: string; indicator_id: string;
  asset_id?: string | null; asset_identifier?: string | null;
  asset_type?: string | null; finding_id?: string | null;
  component_id?: string | null;
  match_type: string; severity: string; confidence: string;
  status: string; suppression_reason?: string | null;
  title: string; detail?: string | null;
  evidence?: Record<string, unknown> | null; source: string;
  run_id?: string | null; acknowledged_by?: string | null;
  acknowledged_at?: string | null;
  created_at?: string | null; updated_at?: string | null;
  indicator?: ThreatIndicator | null;
}
export interface ThreatSyncRun {
  id: string; project_id: string; job_id?: string | null;
  feeds?: string[] | null; status: string;
  stats?: Record<string, unknown> | null; error?: string | null;
  requested_by: string; cancel_requested_at?: string | null;
  created_at?: string | null; started_at?: string | null;
  finished_at?: string | null;
}
export interface ThreatExposure {
  project_id: string; generated_at: string;
  totals: Record<string, number>;
  vuln_findings_by_severity: Record<string, number>;
  config_issues_by_severity: Record<string, number>;
  indicators_by_type: Record<string, number>;
  alerts_by_match_type: Record<string, number>;
  alerts_by_severity: Record<string, number>;
  expiring_certificates: { asset_id: string; check_id: string;
    result: string; days_until_expiry: number;
    detail?: string | null }[];
  asset_exposure: { asset_id: string; identifier: string;
    asset_type: string; vuln_findings: number;
    worst_vuln_severity: string; open_config_issues: number;
    min_cert_days?: number | null;
    open_threat_alerts: number }[];
}
export interface ThreatExport {
  project_id: string; exported_at: string;
  indicator_count: number; alert_count: number;
  indicators: ThreatIndicator[]; alerts: ThreatAlert[];
}

export const securityThreatApi = {
  listFeeds: (p:string)=>getJson<{items:ThreatFeed[]}>(`${gb(p)}/security/threat/feeds`),
  createSync: (p:string,data:{feeds?:string[]})=>
    mutateJson<ThreatSyncRun>(`${gb(p)}/security/threat/syncs`,'POST',data),
  listSyncs: (p:string,opts?:{status?:string})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('run_status',opts.status);
    const qs=q.toString();
    return getJson<{items:ThreatSyncRun[];total:number}>(`${gb(p)}/security/threat/syncs${qs?`?${qs}`:''}`);
  },
  getSync: (p:string,id:string)=>getJson<ThreatSyncRun>(`${gb(p)}/security/threat/syncs/${id}`),
  cancelSync: (p:string,id:string)=>mutateJson<ThreatSyncRun>(`${gb(p)}/security/threat/syncs/${id}/cancel`,'POST',{}),
  listIndicators: (p:string,opts?:{type?:string;source?:string;status?:string;q?:string})=>{
    const q=new URLSearchParams();
    if(opts?.type)q.set('indicator_type',opts.type);
    if(opts?.source)q.set('source',opts.source);
    if(opts?.status)q.set('ind_status',opts.status);
    if(opts?.q)q.set('q',opts.q);
    const qs=q.toString();
    return getJson<{items:ThreatIndicator[];total:number}>(`${gb(p)}/security/threat/indicators${qs?`?${qs}`:''}`);
  },
  listAlerts: (p:string,opts?:{status?:string;severity?:string;matchType?:string;assetId?:string;q?:string})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('alert_status',opts.status);
    if(opts?.severity)q.set('severity',opts.severity);
    if(opts?.matchType)q.set('match_type',opts.matchType);
    if(opts?.assetId)q.set('asset_id',opts.assetId);
    if(opts?.q)q.set('q',opts.q);
    const qs=q.toString();
    return getJson<{items:ThreatAlert[];total:number}>(`${gb(p)}/security/threat/alerts${qs?`?${qs}`:''}`);
  },
  getAlert: (p:string,id:string)=>getJson<ThreatAlert>(`${gb(p)}/security/threat/alerts/${id}`),
  setAlertStatus: (p:string,id:string,data:{status:string;suppression_reason?:string})=>
    mutateJson<ThreatAlert>(`${gb(p)}/security/threat/alerts/${id}`,'PATCH',data),
  exposure: (p:string)=>getJson<ThreatExposure>(`${gb(p)}/security/threat/exposure`),
  exportData: (p:string)=>getJson<ThreatExport>(`${gb(p)}/security/threat/export`),
};

// ── Stage 14.6: risk analysis & remediation ───────────────────────────────

export interface RiskSyncRun {
  id:string; project_id:string; status:string;
  stats?:Record<string,unknown>|null; error?:string|null;
  requested_by?:string;
  created_at?:string|null; started_at?:string|null; finished_at?:string|null;
}
export interface RiskFactors {
  severity?:{points:number;value:string};
  exploitability?:{points:number;evidence:string[]};
  exposure?:{points:number;exposed:boolean|null};
  importance?:{points:number;business_impact:string|null};
  age?:{points:number};
  subtotal?:number; confidence_factor?:number; confidence?:string;
  missing?:string[]; source_ref?:Record<string,unknown>;
}
export interface RiskRecommendation {
  fix?:string; reason?:string; evidence?:Record<string,unknown>;
  priority?:string|null; effort?:string|null; vendor_ref?:string|null;
  validation?:string; dependencies?:unknown[];
}
export interface RiskItem {
  id:string; project_id:string;
  source_type:'vuln_finding'|'config_finding'|'threat_alert';
  source_id:string; asset_id?:string|null;
  asset?:{id:string;identifier:string;asset_type:string}|null;
  title:string; detail?:string|null;
  severity:string; confidence:string;
  business_impact?:string|null;
  score:number; band:string; score_version:string;
  factors?:RiskFactors|null; recommendation?:RiskRecommendation|null;
  status:string; status_reason?:string|null; resolution_ref?:string|null;
  status_changed_by?:string|null; status_changed_at?:string|null;
  first_seen_at?:string|null; last_seen_at?:string|null;
  created_at?:string|null;
  history?:RiskEvent[];
}
export interface RiskEvent {
  id:string; item_id:string; from_status?:string|null;
  to_status:string; actor:string; reason?:string|null;
  evidence?:Record<string,unknown>|null; resolution_ref?:string|null;
  created_at?:string|null;
}
export interface RiskOverview {
  total_items:number; open_items:number;
  by_band:Record<string,number>; by_status:Record<string,number>;
  by_source:Record<string,number>;
  top_items:{id:string;title:string;score:number;band:string;
    severity:string;source_type:string;asset_id?:string|null}[];
  asset_risk?:{asset_id:string|null;asset?:string|null;
    asset_type?:string|null;open_items:number;max_score:number;
    worst_band:string}[];
  score_version:string;
}
export interface RiskExport { score_version:string; total:number; items:RiskItem[] }

const rb=(p:string)=>`/api/v1/projects/${p}`;
export const securityRiskApi = {
  overview: (p:string)=>getJson<RiskOverview>(`${rb(p)}/security/risk/overview`),
  assetRisk: (p:string)=>getJson<{items:NonNullable<RiskOverview['asset_risk']>;total:number}>(`${rb(p)}/security/risk/assets`),
  register: (p:string)=>getJson<{items:RiskItem[];total:number}>(`${rb(p)}/security/risk/register`),
  listSyncs: (p:string)=>getJson<{items:RiskSyncRun[];total:number}>(`${rb(p)}/security/risk/syncs`),
  getSync: (p:string,id:string)=>getJson<RiskSyncRun>(`${rb(p)}/security/risk/syncs/${id}`),
  createSync: (p:string)=>mutateJson<RiskSyncRun>(`${rb(p)}/security/risk/syncs`,'POST',{}),
  cancelSync: (p:string,id:string)=>mutateJson<RiskSyncRun>(`${rb(p)}/security/risk/syncs/${id}/cancel`,'POST',{}),
  listItems: (p:string,opts?:{status?:string;band?:string;sourceType?:string;assetId?:string;q?:string;sort?:string;limit?:number})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('item_status',opts.status);
    if(opts?.band)q.set('band',opts.band);
    if(opts?.sourceType)q.set('source_type',opts.sourceType);
    if(opts?.assetId)q.set('asset_id',opts.assetId);
    if(opts?.q)q.set('q',opts.q);
    if(opts?.sort)q.set('sort',opts.sort);
    if(opts?.limit)q.set('limit',String(opts.limit));
    const qs=q.toString();
    return getJson<{items:RiskItem[];total:number}>(`${rb(p)}/security/risk/items${qs?`?${qs}`:''}`);
  },
  getItem: (p:string,id:string)=>getJson<RiskItem>(`${rb(p)}/security/risk/items/${id}`),
  updateItem: (p:string,id:string,data:{status?:string;status_reason?:string;resolution_ref?:string;business_impact?:string;evidence?:Record<string,unknown>})=>
    mutateJson<RiskItem>(`${rb(p)}/security/risk/items/${id}`,'PATCH',data),
  history: (p:string,itemId?:string)=>getJson<{items:RiskEvent[];total:number}>(`${rb(p)}/security/risk/history${itemId?`?item_id=${itemId}`:''}`),
  exportData: (p:string)=>getJson<RiskExport>(`${rb(p)}/security/risk/export`),
};

// ── Stage 14.7: security monitoring & incidents ───────────────────────────
export interface MonitorRun {
  id:string; project_id:string; status:string; trigger:string;
  schedule_name?:string|null; config?:Record<string,unknown>|null;
  stats?:Record<string,unknown>|null; error?:string|null;
  requested_by?:string;
  cancel_requested_at?:string|null;
  created_at?:string|null; started_at?:string|null; finished_at?:string|null;
}
export interface MonitorSchedule {
  id:string; project_id:string; name:string; job_type:string;
  payload?:Record<string,unknown>|null; interval_seconds:number;
  next_run_at?:string|null; last_run_at?:string|null;
  enabled:boolean; created_by?:string; created_at?:string|null;
}
export interface MonitorEvent {
  id:string; project_id:string; run_id?:string|null;
  event_type:string; severity:string; title:string;
  detail?:string|null; asset_id?:string|null;
  refs?:Record<string,unknown>|null; dedup_key:string;
  status:string; occurrences:number;
  first_seen_at?:string|null; last_seen_at?:string|null;
  acknowledged_by?:string|null; acknowledged_at?:string|null;
  resolved_by?:string|null; resolved_at?:string|null;
  resolution_note?:string|null; created_at?:string|null;
}
export interface IncidentEvent {
  id:string; incident_id:string; kind:string; actor:string;
  detail?:string|null; payload?:Record<string,unknown>|null;
  created_at?:string|null;
}
export interface Incident {
  id:string; project_id:string; title:string; severity:string;
  status:string; owner?:string|null; summary?:string|null;
  evidence?:Record<string,unknown>|null;
  related?:Record<string, unknown[]>|null;
  resolution_notes?:string|null;
  resolved_by?:string|null; resolved_at?:string|null;
  closed_by?:string|null; closed_at?:string|null;
  created_by?:string;
  created_at?:string|null; updated_at?:string|null;
  timeline?:IncidentEvent[];
}
export interface MonitorOverview {
  project_id:string; monitor_version:string;
  last_run?:MonitorRun|null; active_schedules:number;
  events:{by_status:Record<string,number>;
    live_by_severity:Record<string,number>};
  incidents:{by_status:Record<string,number>};
  dimension_health?:Record<string,unknown>|null;
}

export const securityMonitorApi = {
  overview: (p:string)=>getJson<MonitorOverview>(`${rb(p)}/security/monitor/overview`),
  listSchedules: (p:string)=>getJson<{items:MonitorSchedule[];total:number}>(`${rb(p)}/security/monitor/schedules`),
  createSchedule: (p:string,data:{name:string;interval_seconds?:number;scope_id?:string;dimensions?:string[];asset_limit?:number;enabled?:boolean})=>
    mutateJson<MonitorSchedule>(`${rb(p)}/security/monitor/schedules`,'POST',data),
  pauseSchedule: (p:string,id:string)=>mutateJson<MonitorSchedule>(`${rb(p)}/security/monitor/schedules/${id}/pause`,'POST',{}),
  resumeSchedule: (p:string,id:string)=>mutateJson<MonitorSchedule>(`${rb(p)}/security/monitor/schedules/${id}/resume`,'POST',{}),
  listRuns: (p:string,opts?:{status?:string;trigger?:string})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('run_status',opts.status);
    if(opts?.trigger)q.set('trigger',opts.trigger);
    const qs=q.toString();
    return getJson<{items:MonitorRun[];total:number}>(`${rb(p)}/security/monitor/runs${qs?`?${qs}`:''}`);
  },
  getRun: (p:string,id:string)=>getJson<MonitorRun>(`${rb(p)}/security/monitor/runs/${id}`),
  createRun: (p:string,data?:{scope_id?:string;dimensions?:string[];asset_limit?:number})=>
    mutateJson<MonitorRun>(`${rb(p)}/security/monitor/runs`,'POST',data??{}),
  cancelRun: (p:string,id:string)=>mutateJson<MonitorRun>(`${rb(p)}/security/monitor/runs/${id}/cancel`,'POST',{}),
  listEvents: (p:string,opts?:{event_type?:string;severity?:string;status?:string;asset_id?:string;q?:string})=>{
    const q=new URLSearchParams();
    if(opts?.event_type)q.set('event_type',opts.event_type);
    if(opts?.severity)q.set('severity',opts.severity);
    if(opts?.status)q.set('status',opts.status);
    if(opts?.asset_id)q.set('asset_id',opts.asset_id);
    if(opts?.q)q.set('q',opts.q);
    const qs=q.toString();
    return getJson<{items:MonitorEvent[];total:number}>(`${rb(p)}/security/monitor/events${qs?`?${qs}`:''}`);
  },
  getEvent: (p:string,id:string)=>getJson<MonitorEvent>(`${rb(p)}/security/monitor/events/${id}`),
  eventAction: (p:string,id:string,action:string,note?:string)=>
    mutateJson<MonitorEvent>(`${rb(p)}/security/monitor/events/${id}/status`,'POST',{action,note}),
  listIncidents: (p:string,opts?:{status?:string;severity?:string;owner?:string})=>{
    const q=new URLSearchParams();
    if(opts?.status)q.set('status',opts.status);
    if(opts?.severity)q.set('severity',opts.severity);
    if(opts?.owner)q.set('owner',opts.owner);
    const qs=q.toString();
    return getJson<{items:Incident[];total:number}>(`${rb(p)}/security/incidents${qs?`?${qs}`:''}`);
  },
  getIncident: (p:string,id:string)=>getJson<Incident>(`${rb(p)}/security/incidents/${id}`),
  createIncident: (p:string,data:{title:string;severity?:string;owner?:string;summary?:string;evidence?:Record<string,unknown>;related?:Record<string,unknown>})=>
    mutateJson<Incident>(`${rb(p)}/security/incidents`,'POST',data),
  transitionIncident: (p:string,id:string,action:string,note?:string,resolution_notes?:string,owner?:string)=>
    mutateJson<Incident>(`${rb(p)}/security/incidents/${id}/transition`,'POST',{action,note,resolution_notes,owner}),
  incidentNote: (p:string,id:string,note:string)=>
    mutateJson<IncidentEvent>(`${rb(p)}/security/incidents/${id}/notes`,'POST',{note}),
  assignIncident: (p:string,id:string,owner:string)=>
    mutateJson<Incident>(`${rb(p)}/security/incidents/${id}/assign`,'POST',{owner}),
  linkIncident: (p:string,id:string,related:Record<string,unknown>)=>
    mutateJson<Incident>(`${rb(p)}/security/incidents/${id}/links`,'POST',{related}),
};

// ── Stage 14.8: workflows, autonomy, approvals, reports ───────────────────

export interface WorkflowStep {
  id:string; workflow_id:string; seq:number; step:string; status:string;
  run_id?:string|null; run_type?:string|null;
  detail?:Record<string,unknown>|null; error?:string|null;
  started_at?:string|null; finished_at?:string|null;
}
export interface SecurityWorkflow {
  id:string; project_id:string; scope_id?:string|null; name:string;
  autonomy_level?:string|null; steps?:string[]|null;
  params?:Record<string,unknown>|null; status:string;
  current_step?:string|null; stats?:Record<string,unknown>|null;
  report_id?:string|null; job_id?:string|null; requested_by?:string;
  cancel_requested_at?:string|null; started_at?:string|null;
  finished_at?:string|null; created_at?:string|null;
}
export interface AutonomyPolicy {
  project_id:string; level:string; allowed_steps?:string[]|null;
  limits?:Record<string,number>|null; updated_by?:string|null;
  steps:string[]; levels:string[];
}
export interface SecurityApproval {
  id:string; project_id:string; approval_type:string; status:string;
  summary:string; payload?:Record<string,unknown>|null;
  requested_by?:string; decided_by?:string|null;
  decided_at?:string|null; decision_reason?:string|null;
  expires_at?:string|null; created_at?:string|null;
}
export interface SecurityReport {
  id:string; project_id:string; scope_id?:string|null;
  workflow_id?:string|null; title:string; status:string;
  generated_by?:string; created_at?:string|null;
}
export interface WorkflowSuggestion {
  action:string; reason?:string; [k:string]:unknown;
}

export const securityWorkflowApi = {
  autonomy: (p:string)=>getJson<AutonomyPolicy>(`${rb(p)}/security/autonomy`),
  setAutonomy: (p:string,data:{level:string;allowed_steps?:string[];limits?:Record<string,number>})=>
    mutateJson<AutonomyPolicy>(`${rb(p)}/security/autonomy`,'PUT',data),
  suggest: (p:string)=>getJson<WorkflowSuggestion>(`${rb(p)}/security/autonomy/suggest`),
  listApprovals: (p:string,status?:string)=>
    getJson<{items:SecurityApproval[]}>(`${rb(p)}/security/approvals${status?`?approval_status=${status}`:''}`),
  createApproval: (p:string,data:{approval_type:string;summary:string;payload?:Record<string,unknown>;ttl_hours?:number})=>
    mutateJson<SecurityApproval>(`${rb(p)}/security/approvals`,'POST',data),
  decideApproval: (p:string,id:string,decision:string,reason?:string)=>
    mutateJson<SecurityApproval>(`${rb(p)}/security/approvals/${id}/decide`,'POST',{decision,reason}),
  listWorkflows: (p:string,status?:string)=>
    getJson<{items:SecurityWorkflow[]}>(`${rb(p)}/security/workflows${status?`?workflow_status=${status}`:''}`),
  getWorkflow: (p:string,id:string)=>
    getJson<{workflow:SecurityWorkflow;steps:WorkflowStep[]}>(`${rb(p)}/security/workflows/${id}`),
  createWorkflow: (p:string,data:{scope_id?:string;steps?:string[];params?:Record<string,unknown>;name?:string;autonomy_level?:string})=>
    mutateJson<{workflow:SecurityWorkflow;job_id:string}>(`${rb(p)}/security/workflows`,'POST',data),
  cancelWorkflow: (p:string,id:string)=>
    mutateJson<SecurityWorkflow>(`${rb(p)}/security/workflows/${id}/cancel`,'POST',{}),
  resumeWorkflow: (p:string,id:string)=>
    mutateJson<{workflow:SecurityWorkflow;job_id:string}>(`${rb(p)}/security/workflows/${id}/resume`,'POST',{}),
  listReports: (p:string)=>getJson<{items:SecurityReport[]}>(`${rb(p)}/security/reports`),
  getReport: (p:string,id:string)=>
    getJson<{report:SecurityReport;report_json:Record<string,unknown>}>(`${rb(p)}/security/reports/${id}`),
  createReport: (p:string,data:{scope_id?:string;workflow_id?:string;title?:string})=>
    mutateJson<{report:SecurityReport;report_json:Record<string,unknown>}>(`${rb(p)}/security/reports`,'POST',data),
};

// ── Stage 15: portfolio intelligence ────────────────────────────────────

export interface PortfolioOverview {
  projects: Array<Record<string, unknown>>;
  totals: Record<string, unknown>;
}

export function getPortfolioOverview(): Promise<PortfolioOverview> {
  return getJson<PortfolioOverview>("/api/v1/portfolio/overview");
}

export function getPortfolioAssessment(): Promise<Record<string, unknown>> {
  return getJson("/api/v1/portfolio/intel/assessment");
}

export function getPortfolioRecommendations(): Promise<Record<string, unknown>> {
  return getJson("/api/v1/portfolio/intel/recommendations");
}

export function getSharedKnowledge(): Promise<Record<string, unknown>> {
  return getJson("/api/v1/portfolio/knowledge");
}

export function getPortfolioPatterns(): Promise<Record<string, unknown>> {
  return getJson("/api/v1/portfolio/patterns");
}

export function getReusableKnowledge(projectId: string): Promise<Record<string, unknown>> {
  return getJson(`/api/v1/portfolio/projects/${projectId}/knowledge-items`);
}

export function getOrchestrationRuns(): Promise<Record<string, unknown>> {
  return getJson("/api/v1/orchestration/runs");
}

export function getOrchestrationControl(): Promise<Record<string, unknown>> {
  return getJson("/api/v1/orchestration/control");
}

export const conversationsApi = {
  threads: (p:string,status?:string)=>api.get<{threads:Record<string,unknown>[];total:number}>(`${base(p)}/conversations/threads${status?`?status=${status}`:''}`).then(r=>r.data),
  thread: (p:string,id:string)=>api.get<{thread:Record<string,unknown>;messages:Record<string,unknown>[]}>(`${base(p)}/conversations/threads/${id}`).then(r=>r.data),
  unmatched: (p:string)=>api.get<{messages:Record<string,unknown>[];total:number}>(`${base(p)}/conversations/unmatched`).then(r=>r.data),
  drafts: (p:string)=>api.get<{drafts:Record<string,unknown>[];total:number}>(`${base(p)}/conversations/reply-drafts`).then(r=>r.data),
  editDraft: (p:string,id:string,d:{body:string;subject?:string})=>api.patch(`${base(p)}/conversations/reply-drafts/${id}`,d).then(r=>r.data),
  approveDraft: (p:string,id:string)=>api.post(`${base(p)}/conversations/reply-drafts/${id}/approve`,{}).then(r=>r.data),
  rejectDraft: (p:string,id:string)=>api.post(`${base(p)}/conversations/reply-drafts/${id}/reject`,{}).then(r=>r.data),
  settings: (p:string)=>api.get<{settings:Record<string,unknown>}>(`${base(p)}/conversations/settings`).then(r=>r.data),
  setReplyMode: (p:string,mode:string)=>api.patch(`${base(p)}/conversations/settings/reply-mode`,{reply_mode:mode}).then(r=>r.data),
  inbox: (p:string)=>api.get<Record<string,unknown>>(`${base(p)}/conversations/inbox`).then(r=>r.data),
  pollNow: (p:string)=>api.post<{job_id:string;status:string}>(`${base(p)}/conversations/inbox/poll`,{}).then(r=>r.data),
};

export const workspaceApi = {
  conversations: (p:string)=>api.get<{conversations:{id:string;title:string}[]}>(`${base(p)}/workspace/conversations`).then(r=>r.data),
  newConversation: (p:string)=>api.post<{conversation:{id:string;title:string}}>(`${base(p)}/workspace/conversations`,{}).then(r=>r.data),
  messages: (p:string,id:string)=>api.get<{messages:Record<string,unknown>[]}>(`${base(p)}/workspace/conversations/${id}/messages`).then(r=>r.data),
  chat: (p:string,d:{message:string;conversation_id?:string|null})=>api.post<{reply:string;steps:{tool:string;status:string;count?:number;error?:string}[];results:Record<string,unknown>[];conversation_id:string}>(`${base(p)}/workspace/chat`,d).then(r=>r.data),
  memory: (p:string)=>api.get<{memory:{id:string;note:string}[]}>(`${base(p)}/workspace/memory`).then(r=>r.data),
  forgetMemory: (p:string,id:string)=>api.post<{forgotten:number}>(`${base(p)}/workspace/memory/forget`,{memory_id:id}).then(r=>r.data),
};
