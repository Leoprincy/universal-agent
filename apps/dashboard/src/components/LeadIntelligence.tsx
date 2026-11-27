import { useCallback, useEffect, useState } from "react";
import { createDiscoveryRun, createTargetProfile, deleteTargetProfile, getProspect, listDiscoveryRuns, listProspects, listTargetProfiles, prospectsCsvUrl, reviewProspect, setProfileActive } from "../lib/api";
import type {
  DiscoveryRun, Prospect, TargetProfile,
} from "../types";

interface Props {
  projects: { id: string; name: string }[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
}

const QUAL_STATUSES = ["discovered", "under_review", "qualified", "disqualified", "archived"];
const VERIF_STATUSES = ["unverified", "partially_verified", "verified", "verification_failed"];

export function LeadIntelligence({ projects, activeProjectId, onSelectProject }: Props) {
  const projectId = activeProjectId || projects[0]?.id || "";
  const [profiles, setProfiles] = useState<TargetProfile[]>([]);
  const [runs, setRuns] = useState<DiscoveryRun[]>([]);
  const [prospects, setProspects] = useState<Prospect[]>([]);
  const [total, setTotal] = useState(0);
  const [filters, setFilters] = useState<Record<string, string>>({ sort: "score" });
  const [selected, setSelected] = useState<Prospect | null>(null);
  const [showProfileForm, setShowProfileForm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pf, setPf] = useState({ name: "", target_type: "organization", industries: "", geography: "", keywords: "", business_needs: "", excluded_industries: "" });

  const refresh = useCallback(async () => {
    if (!projectId) return;
    try {
      const [pr, rn, ps] = await Promise.all([
        listTargetProfiles(projectId), listDiscoveryRuns(projectId),
        listProspects(projectId, filters),
      ]);
      setProfiles(pr.items); setRuns(rn.items);
      setProspects(ps.items); setTotal(ps.total); setError(null);
    } catch (e) { setError(String(e)); }
  }, [projectId, filters]);

  useEffect(() => { void refresh(); }, [refresh]);

  async function createProfile() {
    if (!pf.name.trim() || !projectId) return;
    setBusy(true);
    try {
      await createTargetProfile(projectId, {
        name: pf.name, target_type: pf.target_type,
        industries: pf.industries.split(",").map(s => s.trim()).filter(Boolean),
        geography: pf.geography || undefined,
        keywords: pf.keywords.split(",").map(s => s.trim()).filter(Boolean),
        business_needs: pf.business_needs || undefined,
        excluded_industries: pf.excluded_industries.split(",").map(s => s.trim()).filter(Boolean),
      });
      setShowProfileForm(false);
      setPf({ name: "", target_type: "organization", industries: "", geography: "", keywords: "", business_needs: "", excluded_industries: "" });
      await refresh();
    } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }

  async function startDiscovery(profileId: string) {
    if (!projectId) return;
    setBusy(true);
    try {
      await createDiscoveryRun(projectId, {
        target_profile_id: profileId, max_queries: 4,
        results_per_query: 10, max_pages: 6, max_candidates: 15,
      });
      await refresh();
    } catch (e) { setError(String(e)); } finally { setBusy(false); }
  }

  async function openProspect(id: string) {
    try { setSelected(await getProspect(projectId, id)); }
    catch (e) { setError(String(e)); }
  }

  async function setStatus(id: string, qualification_status: string) {
    try {
      await reviewProspect(projectId, id, { qualification_status });
      await refresh();
      if (selected?.id === id) setSelected(await getProspect(projectId, id));
    } catch (e) { setError(String(e)); }
  }

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-neutral-100">Lead Intelligence</h1>
        <div className="flex items-center gap-2">
          {projects.length > 1 && (
            <select aria-label="Project" className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-sm text-neutral-200"
              value={projectId} onChange={e => onSelectProject(e.target.value)}>
              {projects.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          )}
          <a className="rounded border border-neutral-700 px-3 py-1 text-sm text-neutral-300 hover:bg-neutral-800"
            href={prospectsCsvUrl(projectId)} download>Export CSV</a>
        </div>
      </div>
      {error && <div className="rounded border border-red-500/30 bg-red-500/10 px-3 py-2 text-sm text-red-300">{error}</div>}

      <section className="rounded-lg border border-neutral-800 bg-neutral-900/60 p-4">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-medium text-neutral-200">Target profiles</h2>
          <button className="rounded bg-violet-600 px-3 py-1 text-sm text-white hover:bg-violet-500"
            onClick={() => setShowProfileForm(v => !v)}>
            {showProfileForm ? "Close" : "New profile"}
          </button>
        </div>
        {showProfileForm && (
          <div className="mb-3 grid gap-2 sm:grid-cols-2">
            <input className="rounded border border-neutral-700 bg-neutral-950 px-2 py-1 text-sm" placeholder="Profile name *"
              value={pf.name} onChange={e => setPf({ ...pf, name: e.target.value })} />
            <select className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-sm"
              value={pf.target_type} onChange={e => setPf({ ...pf, target_type: e.target.value })}>
              {["organization", "business", "employer", "partner", "customer_prospect", "other"].map(t => <option key={t}>{t}</option>)}
            </select>
            <input className="rounded border border-neutral-700 bg-neutral-950 px-2 py-1 text-sm" placeholder="Industries (comma separated)"
              value={pf.industries} onChange={e => setPf({ ...pf, industries: e.target.value })} />
            <input className="rounded border border-neutral-700 bg-neutral-950 px-2 py-1 text-sm" placeholder="Geography"
              value={pf.geography} onChange={e => setPf({ ...pf, geography: e.target.value })} />
            <input className="rounded border border-neutral-700 bg-neutral-950 px-2 py-1 text-sm" placeholder="Keywords (comma separated)"
              value={pf.keywords} onChange={e => setPf({ ...pf, keywords: e.target.value })} />
            <input className="rounded border border-neutral-700 bg-neutral-950 px-2 py-1 text-sm" placeholder="Business needs"
              value={pf.business_needs} onChange={e => setPf({ ...pf, business_needs: e.target.value })} />
            <input className="rounded border border-neutral-700 bg-neutral-950 px-2 py-1 text-sm sm:col-span-2" placeholder="Excluded industries (comma separated)"
              value={pf.excluded_industries} onChange={e => setPf({ ...pf, excluded_industries: e.target.value })} />
            <button className="rounded bg-emerald-600 px-3 py-1 text-sm text-white disabled:opacity-50" disabled={busy || !pf.name.trim()}
              onClick={() => void createProfile()}>Save profile</button>
          </div>
        )}
        <div className="space-y-1">
          {profiles.map(p => (
            <div key={p.id} className="flex items-center gap-3 rounded border border-neutral-800 px-3 py-2 text-sm">
              <span className="font-medium text-neutral-200">{p.name}</span>
              <span className="text-[11px] text-neutral-500">{p.target_type} · {p.is_active ? "active" : "inactive"}</span>
              <span className="ml-auto flex gap-2">
                <button className="text-xs text-violet-300 hover:underline" disabled={busy}
                  onClick={() => void startDiscovery(p.id)}>Run discovery</button>
                <button className="text-xs text-neutral-400 hover:underline"
                  onClick={() => void setProfileActive(projectId, p.id, !p.is_active).then(refresh)}>
                  {p.is_active ? "Deactivate" : "Activate"}
                </button>
                <button className="text-xs text-red-400 hover:underline"
                  onClick={() => void deleteTargetProfile(projectId, p.id).then(refresh)}>Delete</button>
              </span>
            </div>
          ))}
          {profiles.length === 0 && <div className="text-sm text-neutral-500">No target profiles yet.</div>}
        </div>
      </section>

      <section className="rounded-lg border border-neutral-800 bg-neutral-900/60 p-4">
        <h2 className="mb-2 text-sm font-medium text-neutral-200">Discovery runs</h2>
        <div className="space-y-1">
          {runs.map(r => {
            const st = r.stats_json as Record<string, unknown> | null;
            return (
              <div key={r.id} className="rounded border border-neutral-800 px-3 py-2 text-sm">
                <div className="flex items-center gap-2">
                  <span className={`rounded-full border px-2 py-0.5 text-[11px] ${r.status === "completed" ? "border-emerald-500/40 text-emerald-300" : r.status === "failed" ? "border-red-500/40 text-red-300" : "border-amber-500/40 text-amber-300"}`}>{r.status}</span>
                  <span className="text-neutral-400">{r.created_at?.slice(0, 16).replace("T", " ")}</span>
                  {st && <span className="text-[11px] text-neutral-500">
                    {String(st.results ?? 0)} results · {String(st.new_prospects ?? 0)} new · {String(st.updated_prospects ?? 0)} updated · {String(st.duplicates ?? 0)} dup · {String(st.evidence_records ?? 0)} evidence
                  </span>}
                </div>
                {r.error && <div className="mt-1 text-[11px] text-red-400">{r.error}</div>}
              </div>
            );
          })}
          {runs.length === 0 && <div className="text-sm text-neutral-500">No discovery runs yet.</div>}
        </div>
      </section>

      <section className="rounded-lg border border-neutral-800 bg-neutral-900/60 p-4">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-medium text-neutral-200">Prospects ({total})</h2>
          <select className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs" value={filters.qualification_status ?? ""}
            onChange={e => setFilters({ ...filters, qualification_status: e.target.value })}>
            <option value="">All statuses</option>
            {QUAL_STATUSES.map(s => <option key={s}>{s}</option>)}
          </select>
          <select className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs" value={filters.verification_status ?? ""}
            onChange={e => setFilters({ ...filters, verification_status: e.target.value })}>
            <option value="">All verification</option>
            {VERIF_STATUSES.map(s => <option key={s}>{s}</option>)}
          </select>
          <input className="rounded border border-neutral-700 bg-neutral-950 px-2 py-1 text-xs" placeholder="Search…"
            value={filters.q ?? ""} onChange={e => setFilters({ ...filters, q: e.target.value })} />
          <select className="rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs" value={filters.sort ?? "score"}
            onChange={e => setFilters({ ...filters, sort: e.target.value })}>
            <option value="score">Sort: score</option>
            <option value="discovered">Sort: discovered</option>
            <option value="verified">Sort: verified</option>
            <option value="name">Sort: name</option>
          </select>
        </div>
        <div className="space-y-1">
          {prospects.map(p => (
            <button key={p.id} className="flex w-full items-center gap-3 rounded border border-neutral-800 px-3 py-2 text-left text-sm hover:bg-neutral-800/50"
              onClick={() => void openProspect(p.id)}>
              <span className="font-medium text-neutral-200">{p.name}</span>
              <span className="text-[11px] text-neutral-500">{p.prospect_type}{p.industry ? ` · ${p.industry}` : ""}{p.geography ? ` · ${p.geography}` : ""}</span>
              <span className="ml-auto flex items-center gap-2">
                {p.qualification_score != null && <span className="rounded border border-violet-500/40 px-1.5 py-0.5 text-[10px] font-medium text-violet-300">{Number(p.qualification_score).toFixed(0)}</span>}
                <span className="text-[10px] text-neutral-500">{p.qualification_status}</span>
                {(() => { const e = (p.metadata as Record<string, unknown> | null | undefined)?.entity as Record<string, unknown> | undefined; return e?.classification ? <span className="rounded border border-sky-500/30 px-1 py-0.5 text-[9px] text-sky-400">{String(e.classification ?? "").replace(/_/g," ")}</span> : null; })()}
                <span className="text-[10px] text-neutral-600">{p.verification_status}</span>
              </span>
            </button>
          ))}
          {prospects.length === 0 && <div className="text-sm text-neutral-500">No prospects found.</div>}
        </div>
      </section>

      {selected && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={() => setSelected(null)}>
          <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto rounded-lg border border-neutral-700 bg-neutral-900 p-5" onClick={e => e.stopPropagation()}>
            <div className="mb-3 flex items-start justify-between">
              <div>
                <h3 className="text-lg font-semibold text-neutral-100">{selected.name}</h3>
                <div className="text-xs text-neutral-500">{selected.prospect_type} · {selected.industry ?? "industry unknown"} · {selected.geography ?? "geo unknown"}</div>
              </div>
              <button className="text-neutral-500 hover:text-neutral-200" onClick={() => setSelected(null)}>✕</button>
            </div>
            {selected.website && <a className="text-sm text-sky-400 hover:underline" href={selected.website} target="_blank" rel="noreferrer">{selected.website}</a>}
            {selected.description && <p className="mt-2 text-sm text-neutral-300">{selected.description.slice(0, 800)}</p>}
            {(() => { const e = (selected.metadata as Record<string, unknown> | null | undefined)?.entity as Record<string, unknown> | undefined; if (!e) return null; return (
              <div className="mt-2 rounded border border-sky-500/20 bg-sky-500/5 px-3 py-2 text-xs text-sky-200">
                Entity: {String(e.classification ?? "unknown").replace(/_/g," ")} · source: {String(e.source_type ?? "unknown").replace(/_/g," ")} · confidence {Math.round(Number(e.confidence ?? 0)*100)}% · name via {String(e.name_source ?? "?").replace(/_/g," ")}
              </div>); })()}
            {typeof selected.metadata?.ranking === "object" && selected.metadata?.ranking != null && (
              <div className="mt-3 rounded border border-neutral-800 p-3">
                <div className="text-xs font-medium uppercase tracking-wide text-neutral-500">Qualification score</div>
                <div className="text-xl font-semibold text-violet-300">{Number((selected.metadata.ranking as { score?: number }).score ?? 0).toFixed(1)}/100</div>
                <div className="mt-1 space-y-1">
                  {Object.entries(((selected.metadata.ranking as { breakdown?: Record<string, { subscore?: number; weight?: number; contribution?: number }> }).breakdown) ?? {}).map(([k, v]) => (
                    <div key={k} className="flex items-center gap-2 text-[11px] text-neutral-400">
                      <span className="w-40">{k.replace(/_/g, " ")}</span>
                      <div className="h-1.5 flex-1 rounded bg-neutral-800"><div className="h-1.5 rounded bg-violet-500" style={{ width: `${Math.round((v.subscore ?? 0) * 100)}%` }} /></div>
                      <span className="w-16 text-right">{(v.subscore ?? 0).toFixed(2)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
            <div className="mt-3">
              <div className="mb-1 text-xs font-medium uppercase tracking-wide text-neutral-500">Evidence ({selected.evidence?.length ?? 0})</div>
              <div className="space-y-1">
                {(selected.evidence ?? []).map(e => (
                  <div key={e.id} className="rounded border border-neutral-800 px-3 py-2 text-sm">
                    <a className="text-sky-400 hover:underline" href={e.source_url ?? "#"} target="_blank" rel="noreferrer">{e.source_title ?? e.source_url}</a>
                    <span className="ml-2 text-[10px] text-neutral-600">{e.source_provider} · {e.evidence_type} · {e.verification_status}</span>
                    {e.evidence_text && <div className="mt-1 text-xs text-neutral-400">{e.evidence_text.slice(0, 300)}</div>}
                  </div>
                ))}
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-2">
              {QUAL_STATUSES.map(s => (
                <button key={s} className={`rounded border px-2 py-1 text-xs ${selected.qualification_status === s ? "border-violet-500 text-violet-300" : "border-neutral-700 text-neutral-400 hover:bg-neutral-800"}`}
                  onClick={() => void setStatus(selected.id, s)}>{s.replace(/_/g, " ")}</button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
