import { useCallback, useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  FlaskConical,
  LoaderCircle,
  Play,
  RefreshCw,
  ShieldAlert,
  Target,
} from "lucide-react";
import { decisionApi, decisionRunApi } from "../lib/api";
import type { OpportunityDecision } from "../lib/api";
import type { Project } from "../types";

const DECISION_STYLES: Record<string, string> = {
  pursue: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  run_experiment: "bg-violet-500/15 text-violet-300 border-violet-500/30",
  validate_further: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  research_further: "bg-blue-500/15 text-blue-300 border-blue-500/30",
  defer: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  reject: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  escalate_review: "bg-orange-500/15 text-orange-300 border-orange-500/30",
};

const APPROVAL_STYLES: Record<string, string> = {
  pending: "bg-neutral-500/15 text-neutral-300 border-neutral-500/30",
  approved: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  rejected: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  dismissed: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
};

const FACTOR_LABELS: Record<string, string> = {
  evidence_quality: "Evidence quality",
  validation: "Validation",
  feasibility: "Feasibility",
  impact: "Impact",
  effort: "Effort",
  strategic: "Strategic fit",
  confidence: "Confidence",
  risk: "Risk posture",
};

function Badge({ text, cls }: { text: string; cls: string }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${cls}`}>
      {text.replace(/_/g, " ")}
    </span>
  );
}

export function DecisionsBoard({
  projects,
  activeProjectId,
  onSelectProject,
}: {
  projects: Project[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
}) {
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? projects[0];
  const [items, setItems] = useState<OpportunityDecision[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [decisionFilter, setDecisionFilter] = useState("");
  const [approvalFilter, setApprovalFilter] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [runs, setRuns] = useState<{ id: string; status: string; stats?: Record<string, unknown> | null }[]>([]);
  const [running, setRunning] = useState(false);
  const [acting, setActing] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!activeProject) return;
    setLoading(true);
    setError(null);
    try {
      const res = await decisionApi.list(activeProject.id, {
        decision: decisionFilter || undefined,
        approvalStatus: approvalFilter || undefined,
        status: showHistory ? undefined : "active",
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load decisions");
    } finally {
      setLoading(false);
    }
  }, [activeProject, decisionFilter, approvalFilter, showHistory]);

  const loadRuns = useCallback(async () => {
    if (!activeProject) return;
    try {
      const res = await decisionRunApi.list(activeProject.id);
      setRuns(res.items.slice(0, 5));
    } catch { /* runs optional */ }
  }, [activeProject]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { void loadRuns(); }, [loadRuns]);
  useEffect(() => {
    if (!runs.some((r) => r.status === "pending" || r.status === "running")) return;
    const t = setInterval(() => { void loadRuns(); void load(); }, 5000);
    return () => clearInterval(t);
  }, [runs, loadRuns, load]);

  const startRun = async () => {
    if (!activeProject || running) return;
    setRunning(true);
    setError(null);
    try {
      await decisionRunApi.create(activeProject.id);
      await loadRuns();
      void load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Run failed");
    } finally {
      setRunning(false);
    }
  };

  const setApproval = async (d: OpportunityDecision, status: string) => {
    if (!activeProject || acting) return;
    setActing(d.id);
    setError(null);
    try {
      await decisionApi.setApproval(activeProject.id, d.id, status);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Approval update failed");
    } finally {
      setActing(null);
    }
  };

  if (!activeProject) {
    return <div className="p-8 text-center text-neutral-400">Select a project first.</div>;
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between">
        <div>
          <div className="eyebrow"><span className="eyebrow-line" /> DECISION INTELLIGENCE</div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            Prioritization &amp; Decisions<span className="heading-period">.</span>
          </h1>
          <p className="page-subtitle">
            Ranked opportunities with explainable scores, recommended next actions, and human approval controls. System recommendations never auto-execute.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {projects.length > 1 && (
            <select
              className="bg-white/5 border border-white/10 rounded-lg px-3 py-1.5 text-xs text-white"
              value={activeProject.id}
              onChange={(e) => onSelectProject(e.target.value)}
              aria-label="Project"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id} className="bg-neutral-900 text-white">{p.name}</option>
              ))}
            </select>
          )}
          <select
            className="bg-white/5 border border-white/10 rounded-lg px-3 py-1.5 text-xs text-white"
            value={decisionFilter}
            onChange={(e) => setDecisionFilter(e.target.value)}
            aria-label="Decision filter"
          >
            <option value="" className="bg-neutral-900 text-white">All decisions</option>
            {["pursue", "run_experiment", "validate_further", "research_further", "defer", "reject", "escalate_review"].map((d) => (
              <option key={d} value={d} className="bg-neutral-900 text-white">{d.replace(/_/g, " ")}</option>
            ))}
          </select>
          <select
            className="bg-white/5 border border-white/10 rounded-lg px-3 py-1.5 text-xs text-white"
            value={approvalFilter}
            onChange={(e) => setApprovalFilter(e.target.value)}
            aria-label="Approval filter"
          >
            <option value="" className="bg-neutral-900 text-white">All approvals</option>
            {["pending", "approved", "rejected", "dismissed"].map((a) => (
              <option key={a} value={a} className="bg-neutral-900 text-white">{a}</option>
            ))}
          </select>
          <label className="flex items-center gap-1.5 text-[11px] text-neutral-400 cursor-pointer">
            <input type="checkbox" checked={showHistory} onChange={(e) => setShowHistory(e.target.checked)} className="accent-sky-500" />
            history
          </label>
          <button className="button" onClick={() => { void load(); void loadRuns(); }}>
            <RefreshCw size={14} /> Refresh
          </button>
          <button className="button button-primary" onClick={startRun} disabled={running}>
            {running ? <LoaderCircle size={14} className="spin" /> : <Play size={14} />}
            {running ? "Deciding…" : "Run prioritization"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-300 flex items-center gap-2">
          <ShieldAlert size={14} /> {error}
        </div>
      )}

      {runs.length > 0 && (
        <div className="flex flex-col gap-1">
          {runs.map((r) => (
            <div key={r.id} className="text-[10px] text-neutral-500">
              decision run {r.id.slice(0, 8)} · {r.status}
              {r.stats && typeof r.stats === "object" && "decision_counts" in r.stats
                ? ` · ${JSON.stringify((r.stats as Record<string, unknown>).decision_counts)}`
                : ""}
            </div>
          ))}
        </div>
      )}

      {loading ? (
        <div className="p-8 text-center text-neutral-400 flex items-center justify-center gap-2">
          <LoaderCircle size={16} className="spin" /> Loading decisions…
        </div>
      ) : items.length === 0 ? (
        <div className="p-10 text-center rounded-xl border border-dashed border-white/15 bg-white/[0.02]">
          <Target size={24} className="mx-auto text-neutral-500 mb-2" />
          <p className="text-sm text-neutral-300 mb-1">No decisions yet.</p>
          <p className="text-xs text-neutral-500">Run prioritization to rank this project's opportunities.</p>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          {items.map((d, idx) => {
            const isOpen = expanded === d.id;
            const bd = d.score_breakdown ?? {};
            return (
              <div key={d.id} className="rounded-xl border border-white/10 bg-white/[0.02] overflow-hidden">
                <button
                  className="w-full text-left px-4 py-3 flex items-center gap-3 hover:bg-white/[0.03] transition-colors"
                  onClick={() => setExpanded(isOpen ? null : d.id)}
                >
                  <span className="text-neutral-500 font-mono text-xs w-6">#{idx + 1}</span>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-semibold text-white truncate">
                        {d.opportunity_title ?? d.opportunity_id.slice(0, 8)}
                      </span>
                      <Badge text={d.decision} cls={DECISION_STYLES[d.decision] ?? DECISION_STYLES.defer} />
                      <Badge text={d.approval_status} cls={APPROVAL_STYLES[d.approval_status] ?? APPROVAL_STYLES.pending} />
                      {d.requires_review && (
                        <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30">REVIEW</span>
                      )}
                      {d.metadata?.simulated === true && null}
                      {d.experiment_id && (
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[9px] bg-violet-500/15 text-violet-300 border border-violet-500/30">
                          <FlaskConical size={9} /> experiment {d.experiment_status ?? "draft"}
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-neutral-500 mt-0.5 truncate">{d.reasoning}</div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-lg font-bold text-white font-mono">{d.score != null ? d.score.toFixed(2) : "—"}</div>
                    <div className="text-[9px] text-neutral-500 uppercase">score</div>
                  </div>
                  {isOpen ? <ChevronDown size={16} className="text-neutral-500" /> : <ChevronRight size={16} className="text-neutral-500" />}
                </button>

                {isOpen && (
                  <div className="px-4 pb-4 pt-1 border-t border-white/5 flex flex-col gap-3 text-[11px]">
                    {/* Score breakdown */}
                    <div>
                      <div className="text-[10px] uppercase text-neutral-500 mb-1.5">Score breakdown (why this rank)</div>
                      <div className="grid grid-cols-2 md:grid-cols-4 gap-1.5">
                        {Object.entries(bd).map(([k, f]) => (
                          <div key={k} className="bg-white/[0.03] rounded px-2 py-1.5">
                            <div className="text-neutral-500 text-[9px]">{FACTOR_LABELS[k] ?? k}</div>
                            <div className="flex items-baseline gap-1">
                              <span className="text-neutral-200 font-medium">{f.value.toFixed(2)}</span>
                              <span className="text-neutral-600 text-[9px]">×{f.weight}</span>
                              <span className="text-neutral-400 ml-auto font-mono">{f.contribution.toFixed(3)}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    {/* Risk factors + prerequisites */}
                    {(d.risk_factors?.length ?? 0) > 0 && (
                      <div>
                        <div className="text-[10px] uppercase text-amber-400/80 mb-1">Risk factors</div>
                        <ul className="list-disc list-inside text-neutral-400 space-y-0.5">
                          {d.risk_factors!.map((r, i) => <li key={i}>{r}</li>)}
                        </ul>
                      </div>
                    )}
                    {(d.prerequisites?.length ?? 0) > 0 && (
                      <div>
                        <div className="text-[10px] uppercase text-neutral-500 mb-1">Prerequisites</div>
                        <ul className="list-disc list-inside text-neutral-400 space-y-0.5">
                          {d.prerequisites!.map((p, i) => <li key={i}>{p}</li>)}
                        </ul>
                      </div>
                    )}

                    {/* Next action */}
                    {d.next_action && (
                      <div className="bg-white/[0.03] rounded-lg px-3 py-2 border border-white/5">
                        <div className="text-[10px] uppercase text-sky-400/80 mb-1">
                          Recommended next action{d.next_action.requires_approval ? " (approval required)" : ""}
                        </div>
                        <div className="text-neutral-200 font-medium">{d.next_action.objective}</div>
                        <div className="text-neutral-500 mt-0.5">
                          {d.next_action.action_type} · effort {d.next_action.estimated_effort ?? "unknown"}
                          {d.next_action.expected_output ? ` → ${d.next_action.expected_output}` : ""}
                        </div>
                        {d.next_action.success_criteria && (
                          <div className="text-neutral-500 text-[10px] mt-0.5">success: {d.next_action.success_criteria}</div>
                        )}
                      </div>
                    )}

                    {/* Approval controls — user decision, separate from system recommendation */}
                    {d.approval_status === "pending" ? (
                      <div className="flex items-center gap-2 pt-1">
                        <span className="text-[10px] text-neutral-500">User decision:</span>
                        <button
                          className="text-[11px] px-2.5 py-1 rounded border border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/10 disabled:opacity-50"
                          disabled={acting === d.id}
                          onClick={() => void setApproval(d, "approved")}
                        >
                          Approve
                        </button>
                        <button
                          className="text-[11px] px-2.5 py-1 rounded border border-rose-500/40 text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
                          disabled={acting === d.id}
                          onClick={() => void setApproval(d, "rejected")}
                        >
                          Reject
                        </button>
                        <button
                          className="text-[11px] px-2.5 py-1 rounded border border-neutral-500/40 text-neutral-300 hover:bg-neutral-500/10 disabled:opacity-50"
                          disabled={acting === d.id}
                          onClick={() => void setApproval(d, "dismissed")}
                        >
                          Dismiss
                        </button>
                      </div>
                    ) : (
                      <div className="text-[10px] text-neutral-500 pt-1">
                        Decided by {d.decided_by_user ?? "user"}: <span className="text-neutral-300">{d.approval_status}</span>
                        {d.user_note ? ` — ${d.user_note}` : ""}
                      </div>
                    )}

                    <div className="text-[9px] text-neutral-600 border-t border-white/5 pt-2">
                      System recommendation only — approving does not launch campaigns, spend money, or bypass Stage 12 controls.
                      {d.experiment_id ? ` Experiment ${d.experiment_id.slice(0, 8)} (${d.experiment_status ?? "draft"}) requires separate approval.` : ""}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      <div className="text-[10px] text-neutral-600">{total} decision record(s){total > items.length ? ` · showing ${items.length}` : ""}</div>
    </div>
  );
}
