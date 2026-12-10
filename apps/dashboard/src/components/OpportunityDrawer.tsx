import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  History,
  Link,
  Plus,
  Sparkles,
  Tag,
  Unlink,
  User,
  X,
} from "lucide-react";
import { feasibilityApi, feasibilityRunApi, getOpportunityHistory, listAssociatedResearch, unlinkResearch, pathwayApi, pathwayAnalysisApi, validationApi, validationRunApi } from "../lib/api";
import type { FeasibilityAssessment, PathwayOption, ValidationAssessment } from "../lib/api";
import type {
  AssociatedResearch,
  Opportunity,
  OpportunityPriority,
  OpportunityStatus,
  OpportunityStatusHistory,
} from "../types";
import { TransitionModal } from "./TransitionModal";

interface OpportunityDrawerProps {
  opportunity: Opportunity | null;
  projectId: string;
  onClose: () => void;
  onOpportunityUpdated: (opp: Opportunity) => void;
  onOpenLinker: () => void;
  onTransition: (opp: Opportunity, targetStatus: OpportunityStatus, reason?: string) => Promise<Opportunity>;
}

const ALLOWED_TARGETS: Record<OpportunityStatus, OpportunityStatus[]> = {
  draft: ["in_review", "archived"],
  in_review: ["approved", "rejected", "draft", "archived"],
  approved: ["archived"],
  rejected: ["draft", "archived"],
  archived: [],
};

export function OpportunityDrawer({
  opportunity,
  projectId,
  onClose,
  onOpportunityUpdated,
  onOpenLinker,
  onTransition,
}: OpportunityDrawerProps) {
  const [history, setHistory] = useState<OpportunityStatusHistory[]>([]);
  const [linkedResearch, setLinkedResearch] = useState<AssociatedResearch[]>([]);
  const [loadingLinks, setLoadingLinks] = useState(false);
  const [pendingTarget, setPendingTarget] = useState<OpportunityStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!opportunity) return;
    let mounted = true;
    setLoadingLinks(true);

    Promise.allSettled([
      getOpportunityHistory(projectId, opportunity.id),
      listAssociatedResearch(projectId, opportunity.id),
    ]).then(([histRes, linksRes]) => {
      if (!mounted) return;
      if (histRes.status === "fulfilled") {
        setHistory(histRes.value.items);
      }
      if (linksRes.status === "fulfilled") {
        setLinkedResearch(linksRes.value);
      }
      setLoadingLinks(false);
    });

    return () => {
      mounted = false;
    };
  }, [opportunity, projectId]);

  if (!opportunity) return null;

  const validTargets = ALLOWED_TARGETS[opportunity.status] || [];

  const handleExecuteTransition = async (target: OpportunityStatus, reason?: string) => {
    const updated = await onTransition(opportunity, target, reason);
    onOpportunityUpdated(updated);
    // Refresh history
    const hist = await getOpportunityHistory(projectId, opportunity.id);
    setHistory(hist.items);
  };

  const handleUnlink = async (researchId: string) => {
    try {
      await unlinkResearch(projectId, opportunity.id, researchId);
      setLinkedResearch((prev) => prev.filter((item) => item.research_id !== researchId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to unlink evidence");
    }
  };

  const getPriorityBadge = (p: OpportunityPriority) => {
    switch (p) {
      case "p0_urgent":
        return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-rose-500/20 text-rose-300 border border-rose-500/30">P0 • Critical (Quick Win)</span>;
      case "p1_high":
        return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-amber-500/20 text-amber-300 border border-amber-500/30">P1 • High Impact</span>;
      case "p2_medium":
        return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-blue-500/20 text-blue-300 border border-blue-500/30">P2 • Medium</span>;
      case "p3_low":
        return <span className="px-2 py-0.5 rounded text-xs font-semibold bg-neutral-500/20 text-neutral-300 border border-neutral-500/30">P3 • Low</span>;
    }
  };

  return (
    <>
      <div className="fixed inset-0 bg-black/60 z-40 backdrop-blur-sm" onClick={onClose} />
      <div className="fixed top-0 right-0 bottom-0 w-full max-w-2xl bg-canvas-elevated border-l border-white/10 z-50 overflow-y-auto flex flex-col">
        {/* Drawer Header */}
        <div className="p-6 border-b border-white/10 flex items-start justify-between bg-surface/50 sticky top-0 backdrop-blur-md z-10">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <span className="badge badge-active">{opportunity.category}</span>
              <span className="badge">{opportunity.status}</span>
              {getPriorityBadge(opportunity.priority)}
            </div>
            <h2 className="text-xl font-bold text-white">{opportunity.title}</h2>
            <div className="text-xs text-neutral-400 mt-1 flex items-center gap-3">
              <span>Slug: <code className="text-violet-300">{opportunity.slug}</code></span>
              <span>Created {new Date(opportunity.created_at).toLocaleDateString()}</span>
            </div>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="Close drawer">
            <X size={18} />
          </button>
        </div>

        {error && (
          <div className="m-4 p-3 bg-rose-500/10 border border-rose-500/20 rounded-lg flex items-center gap-2 text-rose-300 text-xs">
            <AlertCircle size={14} />
            <span>{error}</span>
          </div>
        )}

        <div className="p-6 flex flex-col gap-6 flex-1">
          {/* Lifecycle Action Bar */}
          <div className="p-4 rounded-xl bg-white/5 border border-white/10 flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-neutral-300">LIFECYCLE STATE ACTIONS</span>
              <span className="text-xs text-neutral-400">Current status: <strong className="text-white capitalize">{opportunity.status.replace("_", " ")}</strong></span>
            </div>
            <div className="flex flex-wrap gap-2">
              {validTargets.length === 0 ? (
                <span className="text-xs text-neutral-500 italic">No further transitions permitted (terminal state).</span>
              ) : (
                validTargets.map((target) => (
                  <button
                    key={target}
                    className="button button-secondary text-xs"
                    onClick={() => setPendingTarget(target)}
                  >
                    Transition to {target.replace("_", " ")}
                  </button>
                ))
              )}
            </div>
          </div>

          {/* 4-Part Structured Domain Taxonomy */}
          <div className="grid grid-cols-1 gap-4">
            <div className="p-4 rounded-xl bg-white/[0.03] border border-white/10">
              <div className="text-xs font-semibold text-rose-400 uppercase tracking-wider mb-1 flex items-center gap-1.5">
                <AlertCircle size={13} /> 1. Problem Statement
              </div>
              <p className="text-sm text-neutral-200 leading-relaxed">{opportunity.problem_statement}</p>
            </div>

            <div className="p-4 rounded-xl bg-white/[0.03] border border-white/10">
              <div className="text-xs font-semibold text-violet-400 uppercase tracking-wider mb-1 flex items-center gap-1.5">
                <Sparkles size={13} /> 2. Falsifiable Hypothesis
              </div>
              <p className="text-sm text-neutral-200 leading-relaxed font-mono text-xs bg-black/30 p-2.5 rounded border border-white/5">
                {opportunity.hypothesis}
              </p>
            </div>

            <div className="p-4 rounded-xl bg-white/[0.03] border border-white/10">
              <div className="text-xs font-semibold text-blue-400 uppercase tracking-wider mb-1 flex items-center gap-1.5">
                <Tag size={13} /> 3. Proposed Mechanism
              </div>
              <p className="text-sm text-neutral-200 leading-relaxed">{opportunity.proposed_mechanism}</p>
            </div>

            <div className="p-4 rounded-xl bg-white/[0.03] border border-white/10">
              <div className="text-xs font-semibold text-emerald-400 uppercase tracking-wider mb-1 flex items-center gap-1.5">
                <User size={13} /> 4. Target Audience
              </div>
              <p className="text-sm text-neutral-200 leading-relaxed">{opportunity.target_audience}</p>
            </div>
          </div>

          {/* Impact, Effort & Confidence Metadata */}
          <div className="grid grid-cols-3 gap-3 p-4 rounded-xl bg-white/5 border border-white/10 text-center">
            <div>
              <span className="text-[10px] text-neutral-400 uppercase tracking-wider block">Impact</span>
              <strong className="text-sm text-white capitalize">{opportunity.estimated_impact}</strong>
            </div>
            <div>
              <span className="text-[10px] text-neutral-400 uppercase tracking-wider block">Effort</span>
              <strong className="text-sm text-white capitalize">{opportunity.estimated_effort}</strong>
            </div>
            <div>
              <span className="text-[10px] text-neutral-400 uppercase tracking-wider block">Confidence Score</span>
              <strong className="text-sm text-violet-300">
                {opportunity.confidence_score !== null && opportunity.confidence_score !== undefined
                  ? `${(opportunity.confidence_score * 100).toFixed(0)}%`
                  : "Unscored"}
              </strong>
            </div>
          </div>

          {/* Intelligence score breakdown (deterministic, explainable) */}
          {(() => {
            const meta = opportunity.metadata as Record<string, unknown> | null | undefined;
            const ranking = meta?.ranking as Record<string, unknown> | undefined;
            if (!ranking || typeof ranking.score !== "number") return null;
            const breakdown = (ranking.breakdown ?? {}) as Record<
              string,
              { weight?: number; subscore?: number; contribution?: number }
            >;
            const FACTOR_LABELS: Record<string, string> = {
              potential_impact: "Potential impact",
              evidence_strength: "Evidence strength",
              feasibility: "Feasibility",
              cost_effort: "Cost / effort",
              time_to_validate: "Time to validate",
              risk: "Risk",
            };
            return (
              <div className="p-4 rounded-xl bg-violet-500/[0.06] border border-violet-500/20 flex flex-col gap-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-violet-300 uppercase tracking-wider">
                    Intelligence score
                  </span>
                  <span className="text-lg font-bold text-white">
                    {Number(ranking.score).toFixed(1)}
                    <span className="text-[10px] text-neutral-500 font-normal">/100</span>
                  </span>
                </div>
                <div className="flex flex-col gap-1">
                  {Object.entries(FACTOR_LABELS).map(([key, label]) => {
                    const f = breakdown[key];
                    if (!f) return null;
                    return (
                      <div key={key} className="flex items-center gap-2 text-[11px]">
                        <span className="w-32 text-neutral-400">{label}</span>
                        <div className="flex-1 h-1.5 rounded bg-white/10 overflow-hidden">
                          <div
                            className="h-full bg-violet-500/70"
                            style={{ width: `${Math.round((f.subscore ?? 0) * 100)}%` }}
                          />
                        </div>
                        <span className="w-20 text-right text-neutral-500">
                          {(f.subscore ?? 0).toFixed(2)} × {(f.weight ?? 0).toFixed(2)}
                        </span>
                      </div>
                    );
                  })}
                </div>
                {typeof ranking.formula === "string" && (
                  <p className="text-[10px] text-neutral-500 font-mono">{String(ranking.formula)}</p>
                )}
              </div>
            );
          })()}

          {/* AI-mission metadata: estimates, risks, next action */}
          {(() => {
            const meta = opportunity.metadata as Record<string, unknown> | null | undefined;
            if (!meta) return null;
            const rows: [string, unknown][] = [
              ["Estimated cost", meta.estimated_cost],
              ["Time to validate", meta.time_to_validate],
              ["Validation method", meta.validation_method],
              ["Suggested next action", meta.suggested_next_action],
            ];
            const risks = Array.isArray(meta.risks) ? (meta.risks as string[]) : [];
            const assumptions = Array.isArray(meta.unsupported_assumptions)
              ? (meta.unsupported_assumptions as string[])
              : [];
            const evidenceRefs = Array.isArray(meta.evidence_refs)
              ? (meta.evidence_refs as string[])
              : [];
            const isIndirect = meta.discovery_method === "stage13_2_indirect_opportunity";
            const connection = typeof meta.connection === "string" ? meta.connection : "";
            const relType = typeof meta.relationship_type === "string" ? meta.relationship_type : "";
            const declaredAssumptions = Array.isArray(meta.assumptions)
              ? (meta.assumptions as string[])
              : [];
            const hasContent =
              rows.some(([, v]) => v) || risks.length > 0 ||
              assumptions.length > 0 || evidenceRefs.length > 0 ||
              connection || relType || declaredAssumptions.length > 0 ||
              meta.simulated === true || meta.generated_by;
            if (!hasContent) return null;
            return (
              <div className="p-4 rounded-xl bg-white/[0.03] border border-white/10 flex flex-col gap-2 text-xs">
                <span className="text-[10px] font-semibold text-neutral-400 uppercase tracking-wider">
                  {isIndirect ? "Indirect opportunity (hypothesis)" : "Intelligence analysis"}
                  {meta.simulated ? " (simulated)" : ""}
                  {meta.generated_by ? ` — ${String(meta.generated_by)}` : ""}
                </span>
                {isIndirect && relType && (
                  <div>
                    <span className="text-neutral-500">Relationship type: </span>
                    <span className="text-violet-300 font-mono text-[10px]">{relType.replace(/_/g, " ")}</span>
                  </div>
                )}
                {connection && (
                  <div>
                    <span className="text-neutral-500">Connection: </span>
                    <span className="text-neutral-200">{connection}</span>
                  </div>
                )}
                {declaredAssumptions.length > 0 && (
                  <div>
                    <span className="text-neutral-500">Assumptions: </span>
                    <span className="text-neutral-400 italic">{declaredAssumptions.join("; ")}</span>
                  </div>
                )}
                {rows.map(([label, v]) =>
                  v ? (
                    <div key={label}>
                      <span className="text-neutral-500">{label}: </span>
                      <span className="text-neutral-200">{String(v)}</span>
                    </div>
                  ) : null
                )}
                {risks.length > 0 && (
                  <div>
                    <span className="text-neutral-500">Risks: </span>
                    <span className="text-amber-300/90">{risks.join("; ")}</span>
                  </div>
                )}
                {assumptions.length > 0 && (
                  <div>
                    <span className="text-neutral-500">Unsupported assumptions: </span>
                    <span className="text-neutral-400 italic">{assumptions.join("; ")}</span>
                  </div>
                )}
                {evidenceRefs.length > 0 && (
                  <div>
                    <span className="text-neutral-500">Cited evidence ({evidenceRefs.length}): </span>
                    <span className="text-neutral-400 font-mono text-[10px] break-all">
                      {evidenceRefs.slice(0, 6).join(", ")}
                      {evidenceRefs.length > 6 ? "…" : ""}
                    </span>
                  </div>
                )}
              </div>
            );
          })()}

          {/* Alternative pathway comparison (Stage 13.4) */}
          <PathwayComparison projectId={projectId} opportunityId={opportunity.id} />

          {/* Evidence validation (Stage 13.5) */}
          <ValidationPanel projectId={projectId} opportunityId={opportunity.id} />

          {/* Feasibility & risk (Stage 13.6) */}
          <FeasibilityPanel projectId={projectId} opportunityId={opportunity.id} />

          {/* Evidence / Research Association Section */}
          <div className="flex flex-col gap-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Link size={16} className="text-violet-400" />
                <h3 className="text-sm font-bold text-white uppercase tracking-wider">
                  Supporting Evidence ({linkedResearch.length})
                </h3>
              </div>
              <button className="button button-quiet text-xs" onClick={onOpenLinker}>
                <Plus size={14} /> Link Evidence
              </button>
            </div>

            {loadingLinks ? (
              <div className="p-4 text-center text-xs text-neutral-400">Loading evidence...</div>
            ) : linkedResearch.length === 0 ? (
              <div className="p-6 text-center rounded-xl border border-dashed border-white/15 bg-white/[0.02]">
                <p className="text-xs text-neutral-400 mb-2">No research records linked yet.</p>
                <button className="button button-secondary text-xs" onClick={onOpenLinker}>
                  Attach Evidence from Vault
                </button>
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                {linkedResearch.map((item) => (
                  <div
                    key={item.research_id}
                    className="p-3 rounded-lg bg-white/5 border border-white/10 flex items-start justify-between gap-3 text-xs"
                  >
                    <div>
                      <div className="flex items-center gap-2 mb-1">
                        <span className="badge text-[10px]">{item.research?.source_type ?? "evidence"}</span>
                        <strong className="text-white text-xs">{item.research?.title ?? item.research_id}</strong>
                      </div>
                      {item.notes && (
                        <p className="text-neutral-300 mt-1 italic">
                          "{item.notes}"
                        </p>
                      )}
                      {item.research?.source_quote && (
                        <blockquote className="border-l-2 border-violet-500/50 pl-2 text-neutral-400 mt-1 text-[11px]">
                          {item.research.source_quote}
                        </blockquote>
                      )}
                    </div>
                    <button
                      className="icon-button text-neutral-400 hover:text-rose-400"
                      onClick={() => handleUnlink(item.research_id)}
                      title="Unlink evidence"
                    >
                      <Unlink size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Immutable Audit History Timeline */}
          <div className="flex flex-col gap-3 pt-4 border-t border-white/10">
            <div className="flex items-center gap-2">
              <History size={16} className="text-neutral-400" />
              <h3 className="text-sm font-bold text-white uppercase tracking-wider">
                Immutable Status History ({history.length})
              </h3>
            </div>

            <div className="flex flex-col gap-3 relative before:absolute before:left-3 before:top-2 before:bottom-2 before:w-0.5 before:bg-white/10 pl-6">
              {history.map((entry) => (
                <div key={entry.id} className="relative flex flex-col gap-1 text-xs">
                  <div className="absolute -left-6 top-1 w-2.5 h-2.5 rounded-full bg-violet-500 ring-4 ring-canvas" />
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-white capitalize">
                      {entry.previous_status ? `${entry.previous_status} → ${entry.new_status}` : `Created as ${entry.new_status}`}
                    </span>
                    <span className="text-[11px] text-neutral-400">
                      {new Date(entry.created_at).toLocaleString()}
                    </span>
                  </div>
                  <div className="text-neutral-400 text-[11px] flex items-center gap-2">
                    <span>Actor: <code className="text-neutral-300 font-mono">Workspace ({entry.actor})</code></span>
                  </div>
                  {entry.reason && (
                    <div className="p-2 rounded bg-white/5 border border-white/5 text-neutral-300 mt-0.5 text-xs">
                      {entry.reason}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {pendingTarget && (
        <TransitionModal
          opportunity={opportunity}
          targetStatus={pendingTarget}
          isOpen={Boolean(pendingTarget)}
          onClose={() => setPendingTarget(null)}
          onSubmit={async (status, reason) => {
            await handleExecuteTransition(status, reason);
            setPendingTarget(null);
          }}
        />
      )}
    </>
  );
}

// ─── Stage 13.4: alternative pathway comparison ─────────────────────────────

const DIM_LABELS: [keyof PathwayOption, string][] = [
  ["estimated_cost", "Cost"],
  ["complexity", "Complexity"],
  ["time_to_value", "Time to value"],
  ["scalability", "Scalability"],
  ["risk", "Risk"],
  ["potential_value", "Potential value"],
];

function PathwayComparison({ projectId, opportunityId }: { projectId: string; opportunityId: string }) {
  const [options, setOptions] = useState<PathwayOption[]>([]);
  const [runs, setRuns] = useState<{ id: string; status: string; parameters?: Record<string, unknown> | null }[]>([]);
  const [loading, setLoading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [opts, runList] = await Promise.all([
        pathwayApi.list(projectId, { opportunityId }),
        pathwayAnalysisApi.list(projectId),
      ]);
      setOptions(opts.items);
      setRuns(runList.items.slice(0, 3));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load pathways");
    } finally {
      setLoading(false);
    }
  }, [projectId, opportunityId]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => r.status === "pending" || r.status === "running")) return;
    const t = setInterval(() => void load(), 5000);
    return () => clearInterval(t);
  }, [runs, load]);

  const analyze = async () => {
    setAnalyzing(true);
    setError(null);
    try {
      await pathwayAnalysisApi.create(projectId, { opportunity_id: opportunityId });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Analysis failed");
    } finally {
      setAnalyzing(false);
    }
  };

  if (options.length === 0 && runs.length === 0 && !loading) return null;

  const rec = options.find((o) => o.is_recommended);

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-[10px] font-semibold text-neutral-400 uppercase tracking-wider">
          Alternative pathways{options.length > 0 ? ` (${options.length})` : ""}
        </span>
        <button
          className="text-[11px] px-2 py-1 rounded border border-violet-500/40 text-violet-300 hover:bg-violet-500/10 disabled:opacity-50"
          onClick={() => void analyze()}
          disabled={analyzing}
        >
          {analyzing ? "Analyzing…" : "Compare alternatives"}
        </button>
      </div>

      {runs.map((r) => (
        <div key={r.id} className="text-[10px] text-neutral-500">
          pathway run {r.id.slice(0, 8)} · {r.status}
        </div>
      ))}
      {error && <div className="text-[11px] text-rose-400">{error}</div>}

      {options.length > 0 && (
        <div className="rounded-xl border border-white/10 overflow-hidden">
          {/* Comparison matrix */}
          <table className="w-full text-[11px]">
            <thead>
              <tr className="bg-white/[0.03] text-neutral-500 text-left">
                <th className="px-3 py-2 font-medium">Pathway</th>
                {DIM_LABELS.map(([, label]) => (
                  <th key={label} className="px-2 py-2 font-medium">{label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {options.map((o) => (
                <tr
                  key={o.id}
                  className="border-t border-white/5 cursor-pointer hover:bg-white/[0.02]"
                  onClick={() => setExpanded(expanded === o.id ? null : o.id)}
                >
                  <td className="px-3 py-2">
                    <div className="flex items-center gap-1.5">
                      {o.is_recommended && (
                        <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">RECOMMENDED</span>
                      )}
                      <span className="text-neutral-200 font-medium leading-tight">{o.title}</span>
                    </div>
                    <div className="text-[9px] text-neutral-500 mt-0.5">{o.pathway_type.replace(/_/g, " ")}</div>
                  </td>
                  {DIM_LABELS.map(([key]) => {
                    const v = o[key];
                    return (
                      <td key={key} className="px-2 py-2 text-neutral-400">
                        {v == null || v === "unknown" ? (
                          <span className="italic text-neutral-600">unknown</span>
                        ) : (
                          <span className="capitalize">{String(v)}</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>

          {rec?.recommendation_reasoning && (
            <div className="px-3 py-2 border-t border-white/5 text-[11px] text-neutral-400">
              <span className="text-neutral-500">Why recommended: </span>
              {rec.recommendation_reasoning}
            </div>
          )}

          {options.map((o) => expanded === o.id && (
            <div key={o.id} className="px-3 py-3 border-t border-white/5 flex flex-col gap-2 text-[11px]">
              <p className="text-neutral-300">{o.description}</p>
              <div className="grid grid-cols-2 gap-3">
                {o.advantages && o.advantages.length > 0 && (
                  <div>
                    <div className="text-[10px] uppercase text-emerald-400/80 mb-1">Advantages</div>
                    <ul className="list-disc list-inside text-neutral-400 space-y-0.5">
                      {o.advantages.map((a, i) => <li key={i}>{a}</li>)}
                    </ul>
                  </div>
                )}
                {o.disadvantages && o.disadvantages.length > 0 && (
                  <div>
                    <div className="text-[10px] uppercase text-amber-400/80 mb-1">Disadvantages</div>
                    <ul className="list-disc list-inside text-neutral-400 space-y-0.5">
                      {o.disadvantages.map((a, i) => <li key={i}>{a}</li>)}
                    </ul>
                  </div>
                )}
              </div>
              {o.prerequisites && o.prerequisites.length > 0 && (
                <div><span className="text-neutral-500">Prerequisites: </span>{o.prerequisites.join("; ")}</div>
              )}
              {o.missing_information && o.missing_information.length > 0 && (
                <div><span className="text-amber-300/80">Missing info: </span><span className="text-neutral-400">{o.missing_information.join("; ")}</span></div>
              )}
              {o.dependencies && o.dependencies.length > 0 && (
                <div><span className="text-neutral-500">Dependencies: </span>{o.dependencies.join("; ")}</div>
              )}
              <div className="text-[9px] text-neutral-600">Analysis only — not executed. Costs are qualitative bands, not financial estimates.</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const OUTCOME_STYLE: Record<string, string> = {
  validated: "bg-emerald-500/20 text-emerald-300 border-emerald-500/30",
  partially_validated: "bg-sky-500/20 text-sky-300 border-sky-500/30",
  insufficient_evidence: "bg-neutral-500/20 text-neutral-300 border-neutral-500/30",
  rejected: "bg-rose-500/20 text-rose-300 border-rose-500/30",
  needs_review: "bg-amber-500/20 text-amber-300 border-amber-500/30",
};

function ValidationPanel({ projectId, opportunityId }: { projectId: string; opportunityId: string }) {
  const [items, setItems] = useState<ValidationAssessment[]>([]);
  const [runs, setRuns] = useState<{ id: string; status: string }[]>([]);
  const [loading, setLoading] = useState(false);
  const [validating, setValidating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [assess, runList] = await Promise.all([
        validationApi.list(projectId, { opportunityId, status: "active" }),
        validationRunApi.list(projectId),
      ]);
      setItems(assess.items);
      setRuns(runList.items.slice(0, 3));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load validation");
    } finally {
      setLoading(false);
    }
  }, [projectId, opportunityId]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => r.status === "pending" || r.status === "running")) return;
    const t = setInterval(() => void load(), 5000);
    return () => clearInterval(t);
  }, [runs, load]);

  const validate = async () => {
    setValidating(true);
    setError(null);
    try {
      await validationRunApi.create(projectId, { opportunity_id: opportunityId });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Validation failed");
    } finally {
      setValidating(false);
    }
  };

  if (items.length === 0 && runs.length === 0 && !loading) return null;

  const latest = items[0];
  const assumptionCounts = (latest?.assumptions ?? []).reduce<Record<string, number>>((acc, a) => {
    acc[a.status] = (acc[a.status] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-[10px] font-semibold text-neutral-400 uppercase tracking-wider">
          Evidence validation{latest ? ` (${items.length} active)` : ""}
        </span>
        <button
          className="text-[11px] px-2 py-1 rounded border border-sky-500/40 text-sky-300 hover:bg-sky-500/10 disabled:opacity-50"
          onClick={() => void validate()}
          disabled={validating}
        >
          {validating ? "Validating…" : "Validate evidence"}
        </button>
      </div>

      {runs.map((r) => (
        <div key={r.id} className="text-[10px] text-neutral-500">
          validation run {r.id.slice(0, 8)} · {r.status}
        </div>
      ))}
      {error && <div className="text-[11px] text-rose-400">{error}</div>}

      {latest && (
        <div className="rounded-xl border border-white/10 p-3 flex flex-col gap-2 text-[11px]">
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase tracking-wide ${OUTCOME_STYLE[latest.outcome] ?? OUTCOME_STYLE.needs_review}`}>
              {latest.outcome.replace(/_/g, " ")}
            </span>
            {latest.requires_review && (
              <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30">REVIEW REQUIRED</span>
            )}
            {latest.metadata?.simulated === true && (
              <span className="px-1.5 py-0.5 rounded text-[9px] bg-neutral-500/20 text-neutral-400 border border-neutral-500/30">simulated</span>
            )}
          </div>

          <div className="grid grid-cols-3 gap-2 text-[10px]">
            <div><span className="text-neutral-500">Evidence: </span><span className="text-neutral-300">{latest.evidence_count}</span></div>
            <div><span className="text-neutral-500">Credible: </span><span className="text-neutral-300">{latest.credible_count}</span></div>
            <div><span className="text-neutral-500">Independent: </span><span className="text-neutral-300">{latest.independent_sources}</span></div>
            <div><span className="text-neutral-500">Fresh: </span><span className="text-neutral-300">{latest.fresh_count}</span></div>
            <div><span className="text-neutral-500">Duplicates: </span><span className="text-neutral-300">{latest.duplicate_sources}</span></div>
            <div><span className="text-neutral-500">Contradictions: </span><span className={latest.contradictions > 0 ? "text-amber-300" : "text-neutral-300"}>{latest.contradictions}</span></div>
          </div>
          {latest.evidence_quality != null && (
            <div className="text-[10px] text-neutral-500">
              Evidence quality: <span className="text-neutral-300">{Math.round(latest.evidence_quality * 100)}%</span>
              {" · "}assessed by {latest.assessed_by ?? "deterministic"}
            </div>
          )}

          {(latest.demand_assessment || latest.pain_assessment || latest.market_relevance) && (
            <button className="text-[10px] text-sky-400/80 hover:text-sky-300 text-left" onClick={() => setExpanded(!expanded)}>
              {expanded ? "Hide" : "Show"} demand / pain / relevance assessment
            </button>
          )}
          {expanded && (
            <div className="flex flex-col gap-1.5 text-[11px] text-neutral-400">
              {latest.demand_assessment && <p><span className="text-neutral-500">Demand: </span>{latest.demand_assessment}</p>}
              {latest.pain_assessment && <p><span className="text-neutral-500">Pain: </span>{latest.pain_assessment}</p>}
              {latest.market_relevance && <p><span className="text-neutral-500">Relevance: </span>{latest.market_relevance}</p>}
            </div>
          )}

          {latest.assumptions && latest.assumptions.length > 0 && (
            <div className="flex flex-col gap-1">
              <div className="text-[10px] uppercase text-neutral-500">
                Assumptions ({Object.entries(assumptionCounts).map(([k, v]) => `${v} ${k}`).join(" · ")})
              </div>
              <ul className="list-disc list-inside text-neutral-400 space-y-0.5 max-h-32 overflow-y-auto">
                {latest.assumptions.map((a, i) => (
                  <li key={i}>
                    <span className={a.status === "supported" ? "text-emerald-300" : a.status === "contradicted" || a.status === "invalidated" ? "text-rose-300" : "text-neutral-400"}>
                      [{a.status}]
                    </span>{" "}{a.text}
                    {a.reason && <span className="text-neutral-600"> — {a.reason}</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {latest.reasoning && (
            <p className="text-[10px] text-neutral-500 border-t border-white/5 pt-2">{latest.reasoning}</p>
          )}
        </div>
      )}
    </div>
  );
}

const FEAS_OUTCOME_STYLE: Record<string, string> = {
  feasible: "bg-emerald-500/20 text-emerald-300 border-emerald-500/30",
  feasible_with_conditions: "bg-sky-500/20 text-sky-300 border-sky-500/30",
  high_risk: "bg-amber-500/20 text-amber-300 border-amber-500/30",
  not_feasible: "bg-rose-500/20 text-rose-300 border-rose-500/30",
  insufficient_information: "bg-neutral-500/20 text-neutral-300 border-neutral-500/30",
};
const DIM_LABELS_136: [string, string][] = [
  ["technical", "Technical"], ["operational", "Operational"],
  ["commercial", "Commercial"], ["financial", "Financial"],
  ["legal", "Legal"], ["strategic", "Strategic"],
];
const SEV_STYLE: Record<string, string> = {
  high: "text-rose-300", medium: "text-amber-300", low: "text-emerald-300",
};

function FeasibilityPanel({ projectId, opportunityId }: { projectId: string; opportunityId: string }) {
  const [items, setItems] = useState<FeasibilityAssessment[]>([]);
  const [runs, setRuns] = useState<{ id: string; status: string }[]>([]);
  const [loading, setLoading] = useState(false);
  const [assessing, setAssessing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showScenarios, setShowScenarios] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [assess, runList] = await Promise.all([
        feasibilityApi.list(projectId, { opportunityId, status: "active" }),
        feasibilityRunApi.list(projectId),
      ]);
      setItems(assess.items);
      setRuns(runList.items.slice(0, 3));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load feasibility");
    } finally {
      setLoading(false);
    }
  }, [projectId, opportunityId]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => r.status === "pending" || r.status === "running")) return;
    const t = setInterval(() => void load(), 5000);
    return () => clearInterval(t);
  }, [runs, load]);

  const assess = async () => {
    setAssessing(true);
    setError(null);
    try {
      await feasibilityRunApi.create(projectId, { opportunity_id: opportunityId });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Assessment failed");
    } finally {
      setAssessing(false);
    }
  };

  if (items.length === 0 && runs.length === 0 && !loading) return null;

  const latest = items[0];
  const risks = latest?.risk_register ?? [];
  const scenarios = latest?.scenarios ?? {};

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between">
        <span className="text-[10px] font-semibold text-neutral-400 uppercase tracking-wider">
          Feasibility &amp; risk{latest ? ` (${items.length} active)` : ""}
        </span>
        <button
          className="text-[11px] px-2 py-1 rounded border border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/10 disabled:opacity-50"
          onClick={() => void assess()}
          disabled={assessing}
        >
          {assessing ? "Assessing…" : "Assess feasibility"}
        </button>
      </div>

      {runs.map((r) => (
        <div key={r.id} className="text-[10px] text-neutral-500">
          feasibility run {r.id.slice(0, 8)} · {r.status}
        </div>
      ))}
      {error && <div className="text-[11px] text-rose-400">{error}</div>}

      {latest && (
        <div className="rounded-xl border border-white/10 p-3 flex flex-col gap-2 text-[11px]">
          <div className="flex items-center gap-2 flex-wrap">
            <span className={`px-2 py-0.5 rounded border text-[10px] font-semibold uppercase tracking-wide ${FEAS_OUTCOME_STYLE[latest.outcome] ?? FEAS_OUTCOME_STYLE.insufficient_information}`}>
              {latest.outcome.replace(/_/g, " ")}
            </span>
            {latest.requires_review && (
              <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-500/20 text-amber-300 border border-amber-500/30">REVIEW REQUIRED</span>
            )}
            {latest.metadata?.simulated === true && (
              <span className="px-1.5 py-0.5 rounded text-[9px] bg-neutral-500/20 text-neutral-400 border border-neutral-500/30">simulated</span>
            )}
            {latest.feasibility_score != null && (
              <span className="text-[10px] text-neutral-500">score {Math.round(latest.feasibility_score * 100)}%</span>
            )}
          </div>

          {latest.dimensions && (
            <div className="grid grid-cols-3 gap-1.5">
              {DIM_LABELS_136.map(([key, label]) => {
                const v = latest.dimensions?.[key] ?? "unknown";
                const color = v === "high" ? "text-rose-300" : v === "medium" ? "text-amber-300" : v === "low" ? "text-emerald-300" : "text-neutral-500 italic";
                return (
                  <div key={key} className="text-[10px] bg-white/[0.03] rounded px-2 py-1">
                    <span className="text-neutral-500">{label}: </span>
                    <span className={color}>{v}</span>
                  </div>
                );
              })}
            </div>
          )}

          {risks.length > 0 && (
            <div className="flex flex-col gap-1">
              <div className="text-[10px] uppercase text-neutral-500">Risk register ({risks.length})</div>
              <div className="flex flex-col gap-1 max-h-36 overflow-y-auto">
                {risks.map((r, i) => (
                  <div key={i} className="text-[10px] bg-white/[0.02] rounded px-2 py-1.5 border border-white/5">
                    <div className="flex items-center gap-2">
                      <span className="text-neutral-300 font-medium">{r.title}</span>
                      <span className={`ml-auto font-semibold ${SEV_STYLE[r.severity] ?? ""}`}>{r.severity}</span>
                    </div>
                    <div className="text-neutral-500">
                      {r.category} · likelihood {r.likelihood} · impact {r.impact}
                      {r.mitigation ? ` · mitigate: ${r.mitigation}` : " · ⚠ no mitigation"}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {latest.conditions && latest.conditions.length > 0 && (
            <div className="text-[10px]"><span className="text-neutral-500">Conditions: </span><span className="text-neutral-400">{latest.conditions.join("; ")}</span></div>
          )}

          <button className="text-[10px] text-emerald-400/80 hover:text-emerald-300 text-left" onClick={() => setShowScenarios(!showScenarios)}>
            {showScenarios ? "Hide" : "Show"} scenarios (qualitative)
          </button>
          {showScenarios && (
            <div className="flex flex-col gap-1.5 text-[11px]">
              {(["conservative", "base", "optimistic"] as const).map((k) => {
                const s = scenarios[k];
                if (!s) return null;
                return (
                  <div key={k} className="bg-white/[0.02] rounded px-2 py-1.5 border border-white/5">
                    <span className="text-[10px] uppercase text-neutral-500">{k}: </span>
                    <span className="text-neutral-300">{s.description ?? "unknown"}</span>
                    {s.key_assumptions && s.key_assumptions.length > 0 && (
                      <div className="text-neutral-500 text-[10px] mt-0.5">assumes: {s.key_assumptions.join("; ")}</div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {latest.financial_data_note && (
            <p className="text-[10px] text-neutral-600 border-t border-white/5 pt-2 italic">{latest.financial_data_note}</p>
          )}
          {latest.reasoning && (
            <p className="text-[10px] text-neutral-500">{latest.reasoning}</p>
          )}
        </div>
      )}
    </div>
  );
}
