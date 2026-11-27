import { useCallback, useEffect, useState } from "react";
import {
  Brain,
  ChevronDown,
  ChevronRight,
  FlaskConical,
  LoaderCircle,
  Play,
  RefreshCw,
  ShieldAlert,
  Square,
  Target,
} from "lucide-react";
import { cancelIntelligenceRun, createIntelligenceRun, getIntelligenceCapabilities, getIntelligenceRun, getIntelligenceUsage, listIntelligenceRuns } from "../lib/api";
import type {
  IntelligenceRun,
  IntelligenceRunDetail,
  KnowledgeItem,
  Project,
  ResearchCapabilities,
  UsageSummaryResponse,
} from "../types";

const STATUS_STYLES: Record<string, string> = {
  queued: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  running: "bg-violet-500/15 text-violet-300 border-violet-500/30",
  succeeded: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  failed: "bg-red-500/15 text-red-300 border-red-500/30",
  cancelled: "bg-neutral-500/15 text-neutral-300 border-neutral-500/30",
  timed_out: "bg-orange-500/15 text-orange-300 border-orange-500/30",
};

const PROVENANCE_STYLES: Record<string, string> = {
  verified: "border-emerald-500/40 text-emerald-300",
  user_provided: "border-sky-500/40 text-sky-300",
  external_observation: "border-cyan-500/40 text-cyan-300",
  model_hypothesis: "border-amber-500/40 text-amber-300",
  mock_simulated: "border-fuchsia-500/40 text-fuchsia-300",
  unverified_assumption: "border-neutral-500/40 text-neutral-400",
};

const AUTONOMY_LABELS: Record<number, string> = {
  0: "Observe — research & findings only",
  1: "Recommend — + ranked opportunities",
  2: "Plan — + strategy draft (approval-gated)",
};

function Badge({ status }: { status: string }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${STATUS_STYLES[status] ?? STATUS_STYLES.cancelled}`}>
      {status}
    </span>
  );
}

function ProvenanceBadge({ provenance }: { provenance: string }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${PROVENANCE_STYLES[provenance] ?? PROVENANCE_STYLES.unverified_assumption}`}>
      {provenance.replace(/_/g, " ")}
    </span>
  );
}

function fmt(iso?: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString();
}

function KnowledgeCard({ item }: { item: KnowledgeItem }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-md border border-neutral-800 bg-neutral-900/50">
      <button
        className="flex w-full items-center gap-2 px-3 py-2 text-left"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
      >
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        <span className="text-xs uppercase tracking-wide text-neutral-500">{item.kind}</span>
        <span className="flex-1 truncate text-sm text-neutral-200">{item.title}</span>
        <ProvenanceBadge provenance={item.provenance} />
        {item.stale && (
          <span className="rounded-full border border-orange-500/40 px-1.5 py-0.5 text-[10px] font-medium text-orange-300">
            stale
          </span>
        )}
        {item.confidence !== null && (
          <span className="text-[11px] text-neutral-500">conf {item.confidence.toFixed(2)}</span>
        )}
      </button>
      {open && (
        <div className="border-t border-neutral-800 px-3 py-2">
          <p className="whitespace-pre-wrap text-sm text-neutral-300">{item.content}</p>
          <div className="mt-1 flex gap-3 text-[11px] text-neutral-500">
            {item.source_ref &&
              (/^https?:\/\//i.test(item.source_ref) ? (
                <a
                  href={item.source_ref}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sky-400 hover:underline truncate max-w-[420px]"
                  onClick={(e) => e.stopPropagation()}
                >
                  source: {item.source_ref}
                </a>
              ) : (
                <span>source: {item.source_ref}</span>
              ))}
            {item.last_verified_at && <span>verified: {fmt(item.last_verified_at)}</span>}
            {item.expires_at && <span>expires: {fmt(item.expires_at)}</span>}
            <span>collected: {fmt(item.created_at)}</span>
          </div>
        </div>
      )}
    </div>
  );
}

export function IntelligenceConsole({
  projects,
  activeProjectId,
  onSelectProject,
}: {
  projects: Project[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
}) {
  const projectId = activeProjectId || projects[0]?.id || "";
  const [runs, setRuns] = useState<IntelligenceRun[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, IntelligenceRunDetail>>({});
  const [objective, setObjective] = useState("");
  const [autonomy, setAutonomy] = useState(1);
  const [sourceUrls, setSourceUrls] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [usage, setUsage] = useState<UsageSummaryResponse | null>(null);
  const [capabilities, setCapabilities] = useState<ResearchCapabilities | null>(null);
  const [showParams, setShowParams] = useState(false);
  const [paramAudience, setParamAudience] = useState("");
  const [paramGeography, setParamGeography] = useState("");
  const [paramMarket, setParamMarket] = useState("");
  const [paramCompetitors, setParamCompetitors] = useState("");
  const [paramConstraints, setParamConstraints] = useState("");

  const refresh = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await listIntelligenceRuns(projectId, { limit: 25 });
      setRuns(res.items);
      setTotal(res.total);
      getIntelligenceUsage(projectId)
        .then(setUsage)
        .catch(() => setUsage(null));
      getIntelligenceCapabilities(projectId)
        .then(setCapabilities)
        .catch(() => setCapabilities(null));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load intelligence runs");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Poll while any run is active so the UI reflects worker progress.
  useEffect(() => {
    const active = runs.some((r) => r.status === "queued" || r.status === "running");
    if (!active) return;
    const t = setInterval(() => void refresh(), 4000);
    return () => clearInterval(t);
  }, [runs, refresh]);

  async function toggleExpand(run: IntelligenceRun) {
    if (expanded === run.id) {
      setExpanded(null);
      return;
    }
    setExpanded(run.id);
    if (!details[run.id]) {
      try {
        const d = await getIntelligenceRun(projectId, run.id);
        setDetails((prev) => ({ ...prev, [run.id]: d }));
      } catch {
        // leave absent; user can retry by collapsing/re-expanding
      }
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!objective.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const urls = sourceUrls
        .split(/\n|,/)
        .map((u) => u.trim())
        .filter(Boolean)
        .slice(0, 3);
      const competitors = paramCompetitors
        .split(/\n|,/)
        .map((c) => c.trim())
        .filter(Boolean)
        .slice(0, 5);
      const parameters = {
        ...(paramAudience.trim() ? { target_audience: paramAudience.trim() } : {}),
        ...(paramGeography.trim() ? { geography: paramGeography.trim() } : {}),
        ...(paramMarket.trim() ? { market_category: paramMarket.trim() } : {}),
        ...(competitors.length ? { competitors } : {}),
        ...(paramConstraints.trim() ? { constraints: paramConstraints.trim() } : {}),
      };
      await createIntelligenceRun(projectId, {
        objective: objective.trim(),
        autonomy_level: autonomy,
        source_urls: urls,
        ...(Object.keys(parameters).length ? { parameters } : {}),
      });
      setObjective("");
      setSourceUrls("");
      setParamAudience("");
      setParamGeography("");
      setParamMarket("");
      setParamCompetitors("");
      setParamConstraints("");
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start run");
    } finally {
      setSubmitting(false);
    }
  }

  async function cancel(run: IntelligenceRun) {
    if (!window.confirm(`Cancel intelligence run ${run.id.slice(0, 8)}?`)) return;
    try {
      await cancelIntelligenceRun(projectId, run.id);
      await refresh();
      if (expanded === run.id) {
        const d = await getIntelligenceRun(projectId, run.id);
        setDetails((prev) => ({ ...prev, [run.id]: d }));
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Cancel failed");
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-neutral-100">Intelligence</h2>
          <p className="text-sm text-neutral-500">
            Bounded research → findings → opportunities → strategy. Plans only — nothing executes without approval.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {projects.length > 1 && (
            <select
              className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-sm text-neutral-200"
              value={projectId}
              onChange={(e) => onSelectProject(e.target.value)}
              aria-label="Project"
            >
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          )}
          <button className="icon-button" onClick={() => void refresh()} disabled={loading} aria-label="Refresh intelligence">
            <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      {capabilities && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-neutral-800 bg-neutral-900/60 px-4 py-2 text-[11px] text-neutral-500">
          <span className="font-medium uppercase tracking-wide text-neutral-600">Providers</span>
          <span>
            Search:{" "}
            <strong className={capabilities.search_configured ? "text-emerald-300" : "text-amber-300"}>
              {capabilities.search_provider}
              {capabilities.search_configured ? "" : capabilities.search_requires_api_key ? " (API key not configured)" : " (not configured)"}
            </strong>
          </span>
          <span>
            Model:{" "}
            <strong className={capabilities.model_simulated ? "text-fuchsia-300" : "text-sky-300"}>
              {capabilities.model_provider}
              {capabilities.model_simulated ? " (simulated)" : capabilities.model_configured ? "" : " (not configured)"}
            </strong>
          </span>
          {!capabilities.search_configured && (
            <span className="text-amber-400/80">
              Runs will use only provided sources — no live web search.
            </span>
          )}
        </div>
      )}

      <form onSubmit={submit} className="rounded-lg border border-neutral-800 bg-neutral-900/60 p-4 space-y-3">
        <div className="flex items-center gap-2 text-sm font-medium text-neutral-200">
          <Brain size={16} className="text-violet-400" /> New intelligence run
        </div>
        <textarea
          className="w-full rounded border border-neutral-700 bg-neutral-950 px-3 py-2 text-sm text-neutral-200 placeholder-neutral-600"
          rows={2}
          placeholder="Objective, e.g. Grow weekly active users for the part-time jobs app"
          value={objective}
          onChange={(e) => setObjective(e.target.value)}
          maxLength={2000}
          required
        />
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-neutral-400">
            Autonomy
            <select
              className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-sm text-neutral-200"
              value={autonomy}
              onChange={(e) => setAutonomy(Number(e.target.value))}
            >
              {[0, 1, 2].map((l) => (
                <option key={l} value={l}>{AUTONOMY_LABELS[l]}</option>
              ))}
            </select>
          </label>
          <input
            className="flex-1 min-w-[220px] rounded border border-neutral-700 bg-neutral-950 px-3 py-1.5 text-sm text-neutral-200 placeholder-neutral-600"
            placeholder="Source URLs (optional, up to 3, comma or newline separated)"
            value={sourceUrls}
            onChange={(e) => setSourceUrls(e.target.value)}
          />
          <button
            type="submit"
            disabled={submitting || !objective.trim()}
            className="inline-flex items-center gap-2 rounded bg-violet-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-violet-500 disabled:opacity-50"
          >
            {submitting ? <LoaderCircle size={14} className="animate-spin" /> : <Play size={14} />}
            Run
          </button>
        </div>
        <div>
          <button
            type="button"
            className="text-xs text-neutral-400 hover:text-neutral-200"
            onClick={() => setShowParams(!showParams)}
            aria-expanded={showParams}
          >
            {showParams ? "▾" : "▸"} Research parameters (optional — audience, geography, market, competitors, constraints)
          </button>
          {showParams && (
            <div className="mt-2 grid gap-2 sm:grid-cols-2">
              <input
                className="rounded border border-neutral-700 bg-neutral-950 px-3 py-1.5 text-sm text-neutral-200 placeholder-neutral-600"
                placeholder="Target audience (e.g. small retailers)"
                value={paramAudience}
                onChange={(e) => setParamAudience(e.target.value)}
                maxLength={500}
              />
              <input
                className="rounded border border-neutral-700 bg-neutral-950 px-3 py-1.5 text-sm text-neutral-200 placeholder-neutral-600"
                placeholder="Geography (e.g. United States)"
                value={paramGeography}
                onChange={(e) => setParamGeography(e.target.value)}
                maxLength={200}
              />
              <input
                className="rounded border border-neutral-700 bg-neutral-950 px-3 py-1.5 text-sm text-neutral-200 placeholder-neutral-600"
                placeholder="Market / category (e.g. part-time staffing)"
                value={paramMarket}
                onChange={(e) => setParamMarket(e.target.value)}
                maxLength={200}
              />
              <input
                className="rounded border border-neutral-700 bg-neutral-950 px-3 py-1.5 text-sm text-neutral-200 placeholder-neutral-600"
                placeholder="Competitors (comma separated, up to 5)"
                value={paramCompetitors}
                onChange={(e) => setParamCompetitors(e.target.value)}
              />
              <input
                className="rounded border border-neutral-700 bg-neutral-950 px-3 py-1.5 text-sm text-neutral-200 placeholder-neutral-600 sm:col-span-2"
                placeholder="Constraints (e.g. no paid channels, bootstrapped)"
                value={paramConstraints}
                onChange={(e) => setParamConstraints(e.target.value)}
                maxLength={1000}
              />
            </div>
          )}
        </div>
        <p className="flex items-center gap-1.5 text-[11px] text-neutral-500">
          <ShieldAlert size={12} />
          Mock provider output is labelled <span className="text-fuchsia-300">mock simulated</span>.
          Real model output is labelled <span className="text-amber-300">model hypothesis</span>.
          Nothing here publishes, spends, or contacts anyone.
        </p>
      </form>

      {error && <div className="rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">{error}</div>}

      {usage && usage.total_calls > 0 && (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border border-neutral-800 bg-neutral-900/60 px-4 py-2 text-[11px] text-neutral-500">
          <span className="font-medium uppercase tracking-wide text-neutral-600">Model usage</span>
          <span>{usage.total_calls} calls ({usage.successful_calls} ok, {usage.failed_calls} failed, {usage.invalid_output_calls} invalid)</span>
          {usage.total_tokens !== null && <span>{usage.total_tokens} tokens</span>}
          {usage.simulated_calls > 0 && <span className="text-fuchsia-400">{usage.simulated_calls} simulated</span>}
          <span>cost: {usage.cost_source === "provider_reported" ? "provider-reported" : "unpriced/local"}</span>
        </div>
      )}

      <div className="text-xs text-neutral-500">{total} run{total === 1 ? "" : "s"}</div>

      {loading && runs.length === 0 ? (
        <div className="flex items-center gap-2 text-sm text-neutral-500"><LoaderCircle size={14} className="animate-spin" /> Loading…</div>
      ) : runs.length === 0 ? (
        <div className="rounded-lg border border-dashed border-neutral-800 p-8 text-center text-sm text-neutral-500">
          No intelligence runs yet. Start one above to research this product.
        </div>
      ) : (
        <div className="space-y-2">
          {runs.map((run) => {
            const detail = details[run.id];
            const isOpen = expanded === run.id;
            const summary = run.result_summary ? safeSummary(run.result_summary) : null;
            return (
              <div key={run.id} className="rounded-lg border border-neutral-800 bg-neutral-900/60">
                <button
                  className="flex w-full items-center gap-3 px-4 py-3 text-left"
                  onClick={() => void toggleExpand(run)}
                  aria-expanded={isOpen}
                >
                  {isOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <Badge status={run.status} />
                      <span className="text-sm font-medium text-neutral-200 truncate">{run.objective}</span>
                    </div>
                    <div className="mt-0.5 flex flex-wrap gap-x-3 text-[11px] text-neutral-500">
                      <span>L{run.autonomy_level}</span>
                      <span>{run.provider}{run.model ? ` / ${run.model}` : ""}</span>
                      <span>{run.model_calls_used}/{run.max_model_calls} model calls</span>
                      <span>{fmt(run.created_at)}</span>
                      {summary && <span className="text-neutral-400">{summary}</span>}
                    </div>
                    {run.error && <div className="mt-1 text-[11px] text-red-400 truncate">{run.error}</div>}
                  </div>
                  {(run.status === "queued" || run.status === "running") && (
                    <span
                      role="button"
                      tabIndex={0}
                      className="rounded border border-red-500/40 px-2 py-1 text-[11px] text-red-300 hover:bg-red-500/10"
                      onClick={(e) => { e.stopPropagation(); void cancel(run); }}
                      onKeyDown={(e) => { if (e.key === "Enter") { e.stopPropagation(); void cancel(run); } }}
                    >
                      <Square size={11} className="mr-1 inline" />Cancel
                    </span>
                  )}
                </button>
                {isOpen && (
                  <div className="border-t border-neutral-800 px-4 py-3 space-y-4">
                    {!detail ? (
                      <div className="flex items-center gap-2 text-sm text-neutral-500"><LoaderCircle size={14} className="animate-spin" /> Loading detail…</div>
                    ) : (
                      <>
                        {run.parameters_json && Object.keys(run.parameters_json).length > 0 && (
                          <div className="flex flex-wrap gap-1.5 text-[11px]">
                            {Object.entries(run.parameters_json).map(([k, v]) => (
                              <span key={k} className="rounded border border-neutral-700 bg-neutral-950 px-2 py-0.5 text-neutral-400">
                                {k.replace(/_/g, " ")}: <span className="text-neutral-200">{Array.isArray(v) ? v.join(", ") : String(v)}</span>
                              </span>
                            ))}
                          </div>
                        )}
                        <div>
                          <div className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-neutral-500">
                            <FlaskConical size={12} /> Steps
                          </div>
                          <div className="space-y-1">
                            {detail.steps.map((st) => (
                              <div key={st.id} className="flex items-center gap-2 text-sm">
                                <Badge status={st.status} />
                                <span className="text-neutral-300">{st.seq}. {st.step}</span>
                                {st.detail_json?.result != null && (
                                  <span className="text-[11px] text-neutral-500">→ {String(st.detail_json.result).slice(0, 80)}</span>
                                )}
                              </div>
                            ))}
                            {detail.steps.length === 0 && <div className="text-sm text-neutral-500">No steps recorded yet.</div>}
                          </div>
                        </div>
                        <div>
                          <div className="mb-2 flex items-center gap-2 text-xs font-medium uppercase tracking-wide text-neutral-500">
                            <Target size={12} /> Findings &amp; knowledge ({detail.knowledge.length})
                          </div>
                          <div className="space-y-1.5">
                            {detail.knowledge.map((k) => <KnowledgeCard key={k.id} item={k} />)}
                            {detail.knowledge.length === 0 && <div className="text-sm text-neutral-500">No knowledge recorded yet.</div>}
                          </div>
                        </div>
                        {(detail.opportunities.length > 0 || detail.strategies.length > 0) && (
                          <div className="grid gap-3 md:grid-cols-2">
                            <div className="rounded-md border border-neutral-800 p-3">
                              <div className="mb-1 text-xs font-medium uppercase tracking-wide text-neutral-500">
                                Opportunities ({detail.opportunities.length})
                              </div>
                              {detail.opportunities.map((o) => {
                                const ranking = (o.metadata_json as Record<string, unknown> | null | undefined)?.ranking as Record<string, unknown> | undefined;
                                const score = typeof ranking?.score === "number" ? ranking.score : null;
                                return (
                                  <div key={String(o.id)} className="text-sm text-neutral-300">
                                    • {String(o.title)}{" "}
                                    <span className="text-[11px] text-neutral-500">[{String(o.category)}/{String(o.priority)}]</span>
                                    {score !== null && (
                                      <span className="ml-1 rounded border border-violet-500/40 px-1 py-0.5 text-[10px] font-medium text-violet-300">
                                        score {score.toFixed(0)}
                                      </span>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                            <div className="rounded-md border border-neutral-800 p-3">
                              <div className="mb-1 text-xs font-medium uppercase tracking-wide text-neutral-500">
                                Strategies ({detail.strategies.length})
                              </div>
                              {detail.strategies.map((s) => (
                                <div key={String(s.id)} className="text-sm text-neutral-300">
                                  • {String(s.name)} <span className="text-[11px] text-neutral-500">[{String(s.status)}]</span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

function safeSummary(raw: string): string | null {
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const parts: string[] = [];
    if (typeof parsed.findings === "number") parts.push(`${parsed.findings} findings`);
    if (typeof parsed.opportunities === "number") parts.push(`${parsed.opportunities} opportunities`);
    if (parsed.strategy_id) parts.push("strategy drafted");
    return parts.length ? parts.join(" · ") : null;
  } catch {
    return null;
  }
}
