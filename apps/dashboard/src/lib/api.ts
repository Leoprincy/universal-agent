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
const apiKey = import.meta.env.VITE_API_KEY as string | undefined;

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
  DiscoveryRun, DiscoveryRunListResponse,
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
export function createDiscoveryRun(projectId: string, data: Record<string, unknown>): Promise<DiscoveryRun> {
  return prospectJson(`${pj(projectId)}/discovery-runs`, { method: "POST", body: JSON.stringify(data) });
}
export function listDiscoveryRuns(projectId: string): Promise<DiscoveryRunListResponse> {
  return getJson(`${pj(projectId)}/discovery-runs?limit=20`);
}
export function getDiscoveryRun(projectId: string, id: string): Promise<DiscoveryRun> {
  return getJson(`${pj(projectId)}/discovery-runs/${id}`);
}
export function cancelDiscoveryRun(projectId: string, id: string): Promise<DiscoveryRun> {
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
