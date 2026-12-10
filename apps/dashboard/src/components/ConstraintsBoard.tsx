import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  Gavel,
  LoaderCircle,
  Play,
  RefreshCw,
  ShieldAlert,
} from "lucide-react";
import { constraintApi, constraintDiscoveryApi } from "../lib/api";
import type { BusinessConstraint } from "../lib/api";
import type { Project } from "../types";

const TYPE_LABELS: Record<string, string> = {
  regulatory: "Regulatory",
  licensing: "Licensing",
  platform_policy: "Platform policy",
  contractual: "Contractual",
  geographic: "Geographic",
  operational: "Operational",
  commercial: "Commercial",
};

const SEVERITY_STYLES: Record<string, string> = {
  low: "bg-neutral-500/15 text-neutral-300 border-neutral-500/30",
  medium: "bg-blue-500/15 text-blue-300 border-blue-500/30",
  high: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  critical: "bg-rose-500/15 text-rose-300 border-rose-500/30",
};

const EXEMPTION_LABELS: Record<string, string> = {
  none: "No known exemption",
  verified_exception: "Verified exception",
  documented_exemption: "Documented exemption",
  alternative_pathway: "Alternative pathway",
  unverified_interpretation: "Unverified interpretation",
};

const VALIDITY_STYLES: Record<string, string> = {
  current: "text-emerald-300",
  outdated: "text-amber-300",
  unclear: "text-neutral-400",
};

function Badge({ text, cls }: { text: string; cls: string }) {
  return (
    <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${cls}`}>
      {text}
    </span>
  );
}

export function ConstraintsBoard({
  projects,
  activeProjectId,
  onSelectProject,
}: {
  projects: Project[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
}) {
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? projects[0];
  const [items, setItems] = useState<BusinessConstraint[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [reviewOnly, setReviewOnly] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [runs, setRuns] = useState<{ id: string; status: string; stats?: Record<string, unknown> | null; error?: string | null }[]>([]);
  const [discovering, setDiscovering] = useState(false);

  const load = useCallback(async () => {
    if (!activeProject) return;
    setLoading(true);
    setError(null);
    try {
      const res = await constraintApi.list(activeProject.id, {
        type: typeFilter || undefined,
        severity: severityFilter || undefined,
        reviewOnly: reviewOnly || undefined,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load constraints");
    } finally {
      setLoading(false);
    }
  }, [activeProject, typeFilter, severityFilter, reviewOnly]);

  const loadRuns = useCallback(async () => {
    if (!activeProject) return;
    try {
      const res = await constraintDiscoveryApi.list(activeProject.id);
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

  const startDiscovery = async () => {
    if (!activeProject || discovering) return;
    setDiscovering(true);
    setError(null);
    try {
      await constraintDiscoveryApi.create(activeProject.id);
      await loadRuns();
      void load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Discovery failed");
    } finally {
      setDiscovering(false);
    }
  };

  const setStatus = async (c: BusinessConstraint, status: string) => {
    if (!activeProject) return;
    try {
      await constraintApi.setStatus(activeProject.id, c.id, status);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Status update failed");
    }
  };

  if (!activeProject) {
    return <div className="p-8 text-center text-neutral-400">Select a project first.</div>;
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between">
        <div>
          <div className="eyebrow"><span className="eyebrow-line" /> COMPLIANCE INTELLIGENCE</div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            Constraints &amp; Exemptions<span className="heading-period">.</span>
          </h1>
          <p className="page-subtitle">
            Business restrictions with documented exemptions and alternative compliance pathways. Informational only — not legal advice.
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
          <button className="button" onClick={() => { void load(); void loadRuns(); }}>
            <RefreshCw size={14} /> Refresh
          </button>
          <button className="button button-primary" onClick={startDiscovery} disabled={discovering}>
            {discovering ? <LoaderCircle size={14} className="spin" /> : <Play size={14} />}
            {discovering ? "Discovering…" : "Discover constraints"}
          </button>
        </div>
      </div>

      {runs.length > 0 && (
        <div className="text-xs text-neutral-400 space-y-1">
          {runs.map((r) => (
            <div key={r.id}>
              constraint run {r.id.slice(0, 8)} · {r.status}
              {r.error ? ` · ${r.error}` : ""}
              {r.stats ? ` · ${Number((r.stats as Record<string, unknown>).constraints_created ?? 0)} created` : ""}
            </div>
          ))}
        </div>
      )}

      {error && (
        <div className="workspace-alert" role="alert">
          <div className="flex items-center gap-2"><AlertTriangle size={16} /><span>{error}</span></div>
          <button className="icon-button" onClick={() => setError(null)}>×</button>
        </div>
      )}

      {/* Filters */}
      <div className="flex items-center gap-3 p-3 rounded-xl bg-surface border border-white/10">
        <span className="text-xs font-semibold text-neutral-400 uppercase tracking-wider">Filters:</span>
        <select className="bg-canvas border border-white/10 rounded-lg px-3 py-1.5 text-xs text-white" value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)} aria-label="Type filter">
          <option value="">All types</option>
          {Object.entries(TYPE_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
        <select className="bg-canvas border border-white/10 rounded-lg px-3 py-1.5 text-xs text-white" value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)} aria-label="Severity filter">
          <option value="">All severities</option>
          <option value="low">Low</option>
          <option value="medium">Medium</option>
          <option value="high">High</option>
          <option value="critical">Critical</option>
        </select>
        <label className="flex items-center gap-1.5 text-xs text-neutral-400 cursor-pointer select-none">
          <input type="checkbox" checked={reviewOnly} onChange={(e) => setReviewOnly(e.target.checked)} className="accent-violet-500" />
          Needs professional review
        </label>
        <span className="ml-auto text-xs text-neutral-400">{total} constraints</span>
      </div>

      {/* List */}
      {loading ? (
        <div className="p-12 text-center text-neutral-400 flex flex-col items-center gap-3">
          <LoaderCircle size={24} className="spin text-violet-400" />
          <span className="text-xs">Loading constraints…</span>
        </div>
      ) : items.length === 0 ? (
        <div className="p-12 text-center text-neutral-500 rounded-xl border border-dashed border-white/10">
          <Gavel size={28} className="mx-auto mb-3 text-neutral-600" />
          <p className="text-sm">No constraints discovered yet.</p>
          <p className="text-xs mt-1">Run discovery to analyze evidence for business restrictions and exemptions.</p>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {items.map((c) => {
            const open = expanded === c.id;
            const meta = c.metadata as Record<string, unknown> | null | undefined;
            return (
              <div key={c.id} className="rounded-xl bg-surface border border-white/10 overflow-hidden">
                <button
                  className="w-full flex items-center gap-3 p-4 text-left hover:bg-white/[0.02] transition-colors"
                  onClick={() => setExpanded(open ? null : c.id)}
                >
                  {open ? <ChevronDown size={15} className="text-neutral-500" /> : <ChevronRight size={15} className="text-neutral-500" />}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-sm font-semibold text-white truncate">{c.title}</span>
                      {c.requires_professional_review && (
                        <Badge text="review required" cls="bg-rose-500/15 text-rose-300 border-rose-500/30" />
                      )}
                      {meta?.simulated === true && (
                        <Badge text="simulated" cls="bg-neutral-500/15 text-neutral-400 border-neutral-500/30" />
                      )}
                    </div>
                    <div className="flex items-center gap-2 mt-1 text-[11px] text-neutral-500">
                      <span>{TYPE_LABELS[c.constraint_type] ?? c.constraint_type}</span>
                      {c.jurisdiction && <span>· {c.jurisdiction}</span>}
                      {c.confidence != null && <span>· {(c.confidence * 100).toFixed(0)}% conf</span>}
                    </div>
                  </div>
                  <Badge text={c.severity} cls={SEVERITY_STYLES[c.severity] ?? SEVERITY_STYLES.medium} />
                  <Badge text={c.status.replace(/_/g, " ")} cls="bg-white/5 text-neutral-300 border-white/10" />
                </button>

                {open && (
                  <div className="px-4 pb-4 pt-1 border-t border-white/5 flex flex-col gap-3 text-xs">
                    <p className="text-neutral-300 leading-relaxed">{c.description}</p>

                    <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                      <div>
                        <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-0.5">Source</div>
                        <div className="text-neutral-300">{c.source_name ?? "—"}</div>
                        {c.source_url ? (
                          <a href={c.source_url} target="_blank" rel="noreferrer" className="text-violet-300 hover:underline break-all">{c.source_url}</a>
                        ) : (
                          <div className="text-neutral-500 italic">no verified URL</div>
                        )}
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-0.5">Validity</div>
                        <div className={VALIDITY_STYLES[c.validity] ?? "text-neutral-400"}>{c.validity}</div>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-0.5">Exemption</div>
                        <div className="text-neutral-300">{EXEMPTION_LABELS[c.exemption_type] ?? c.exemption_type}</div>
                      </div>
                      <div>
                        <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-0.5">Linked opportunity</div>
                        <div className="text-neutral-400 font-mono text-[10px]">{c.opportunity_id ? c.opportunity_id.slice(0, 8) : "—"}</div>
                      </div>
                    </div>

                    {c.exemption_details && (
                      <div className="p-3 rounded-lg bg-white/[0.03] border border-white/10">
                        <div className="text-[10px] uppercase tracking-wider text-neutral-500 mb-1">Exemption / alternative pathway</div>
                        <p className="text-neutral-300 leading-relaxed">{c.exemption_details}</p>
                      </div>
                    )}

                    {Array.isArray(meta?.risks) && (meta.risks as string[]).length > 0 && (
                      <div>
                        <span className="text-neutral-500">Risks: </span>
                        <span className="text-amber-300/90">{(meta.risks as string[]).join("; ")}</span>
                      </div>
                    )}

                    <div className="flex items-center gap-2 text-[10px] text-neutral-500">
                      <ShieldAlert size={12} />
                      <span>Informational only — not legal advice. Verify with a qualified professional.</span>
                    </div>

                    <div className="flex items-center gap-2 pt-1">
                      {c.status !== "verified" && (
                        <button className="button text-xs" onClick={() => void setStatus(c, "verified")}>Mark verified</button>
                      )}
                      {c.status !== "dismissed" && (
                        <button className="button text-xs" onClick={() => void setStatus(c, "dismissed")}>Dismiss</button>
                      )}
                      {c.status !== "active" && (
                        <button className="button text-xs" onClick={() => void setStatus(c, "active")}>Reactivate</button>
                      )}
                    </div>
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
