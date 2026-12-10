import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileText,
  LoaderCircle,
  Play,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import {
  securityWorkflowApi,
  type AutonomyPolicy,
  type SecurityApproval,
  type SecurityReport,
  type SecurityScope,
  type SecurityWorkflow,
  type WorkflowStep,
  type WorkflowSuggestion,
} from "../lib/api";

const ST_STYLE: Record<string, string> = {
  completed: "text-emerald-300", running: "text-sky-300",
  pending: "text-neutral-400", queued: "text-sky-300",
  awaiting_approval: "text-amber-300", blocked: "text-orange-300",
  failed: "text-red-300", partial: "text-amber-300",
  cancelled: "text-neutral-400", skipped: "text-neutral-500",
  approved: "text-emerald-300", rejected: "text-red-300",
  expired: "text-neutral-500",
};
function St({ v }: { v: string }) {
  return <span className={`text-[10px] uppercase ${ST_STYLE[v] ?? "text-neutral-400"}`}>{v?.replace(/_/g, " ")}</span>;
}
function ts(v?: string | null) {
  return v ? v.slice(0, 19).replace("T", " ") : "—";
}

const ALL_STEPS = [
  "discovery", "vuln_scan", "config_assessment", "threat_sync",
  "risk_sync", "monitor", "report",
];
const STEP_LABELS: Record<string, string> = {
  discovery: "Asset discovery", vuln_scan: "Vulnerability intel",
  config_assessment: "Config assessment", threat_sync: "Threat correlation",
  risk_sync: "Risk scoring", monitor: "Change monitor",
  report: "Security report",
};

// ── autonomy policy ───────────────────────────────────────────────────────

function AutonomyCard({ pid, onChanged }: { pid: string; onChanged: () => void }) {
  const [pol, setPol] = useState<AutonomyPolicy | null>(null);
  const [sug, setSug] = useState<WorkflowSuggestion | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setPol(await securityWorkflowApi.autonomy(pid)); setErr(null); }
    catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);

  const suggest = async () => {
    setBusy(true);
    try { setSug(await securityWorkflowApi.suggest(pid)); }
    catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  const setLevel = async (level: string) => {
    setBusy(true);
    try {
      await securityWorkflowApi.setAutonomy(pid, { level });
      await load(); onChanged();
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  if (err) return <div className="text-[11px] text-red-400">{err}</div>;
  if (!pol) return <div className="text-[11px] text-neutral-500">Loading…</div>;
  return (
    <div className="border border-neutral-800 rounded-lg p-3 flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <div className="text-[11px] font-semibold text-white flex items-center gap-1.5">
          <ShieldCheck size={13} className="text-sky-400" /> Autonomy level
        </div>
        <div className="flex gap-1">
          {pol.levels.map((l) => (
            <button key={l} onClick={() => void setLevel(l)} disabled={busy}
              className={`px-2 py-0.5 text-[10px] rounded border ${pol.level === l
                ? "border-sky-500/50 bg-sky-500/15 text-sky-200"
                : "border-neutral-700 text-neutral-400 hover:text-neutral-200"}`}>
              {l.replace(/_/g, " ")}
            </button>
          ))}
        </div>
      </div>
      <div className="text-[10px] text-neutral-500">
        {pol.level === "manual" && "Every assessment is started by an authorized user."}
        {pol.level === "assisted" && "UGA recommends the next defensive operation; a human still starts it."}
        {pol.level === "pre_authorized" && "UGA may run explicitly permitted, bounded, non-invasive checks unattended."}
        {pol.allowed_steps && <span> · allowed steps: {pol.allowed_steps.join(", ")}</span>}
      </div>
      <div className="flex items-center gap-2">
        <button onClick={() => void suggest()} disabled={busy}
          className="px-2.5 py-1 text-[10px] bg-neutral-800 hover:bg-neutral-700 border border-neutral-700 rounded text-neutral-200">
          {busy ? "…" : "Suggest next operation"}
        </button>
        {sug && (
          <span className="text-[10px] text-neutral-400">
            → {String(sug.action ?? "").replace(/_/g, " ")}
            {sug.reason ? ` — ${String(sug.reason)}` : ""}
          </span>
        )}
      </div>
    </div>
  );
}

// ── approvals ─────────────────────────────────────────────────────────────

function ApprovalsCard({ pid, onChanged }: { pid: string; onChanged: () => void }) {
  const [items, setItems] = useState<SecurityApproval[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [atype, setAtype] = useState("scope_expansion");
  const [summary, setSummary] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setItems((await securityWorkflowApi.listApprovals(pid, "pending")).items); setErr(null); }
    catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);

  const decide = async (id: string, decision: "approved" | "rejected") => {
    const reason = decision === "rejected" ? window.prompt("Rejection reason (optional):") ?? undefined : undefined;
    setBusy(true);
    try { await securityWorkflowApi.decideApproval(pid, id, decision, reason); await load(); onChanged(); }
    catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  const create = async () => {
    if (!summary.trim()) return;
    setBusy(true);
    try {
      await securityWorkflowApi.createApproval(pid, { approval_type: atype, summary: summary.trim() });
      setSummary(""); await load(); onChanged();
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  return (
    <div className="border border-neutral-800 rounded-lg p-3 flex flex-col gap-2">
      <div className="text-[11px] font-semibold text-white">Pending approvals ({items.length})</div>
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      {items.map((a) => (
        <div key={a.id} className="border border-amber-500/20 bg-amber-500/5 rounded p-2 flex flex-col gap-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10px] text-amber-200">{a.approval_type.replace(/_/g, " ")}</span>
            <span className="text-[9px] text-neutral-500">exp {ts(a.expires_at)}</span>
          </div>
          <div className="text-[11px] text-neutral-300">{a.summary}</div>
          <div className="text-[9px] text-neutral-500">by {a.requested_by ?? "—"} · {ts(a.created_at)}</div>
          <div className="flex gap-1.5">
            <button onClick={() => void decide(a.id, "approved")} disabled={busy}
              className="px-2 py-0.5 text-[10px] bg-emerald-600/80 hover:bg-emerald-500 text-white rounded flex items-center gap-1">
              <CheckCircle2 size={10} /> Approve
            </button>
            <button onClick={() => void decide(a.id, "rejected")} disabled={busy}
              className="px-2 py-0.5 text-[10px] bg-rose-600/80 hover:bg-rose-500 text-white rounded flex items-center gap-1">
              <XCircle size={10} /> Reject
            </button>
          </div>
        </div>
      ))}
      <div className="flex gap-1.5 items-center pt-1">
        <select value={atype} onChange={(e) => setAtype(e.target.value)}
          className="bg-neutral-900 border border-neutral-700 rounded px-1.5 py-1 text-[10px] text-white">
          {["scope_expansion", "new_method", "limit_increase", "risk_acceptance", "intrusive_action", "external_change"].map((t) =>
            <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}
        </select>
        <input value={summary} onChange={(e) => setSummary(e.target.value)}
          placeholder="Approval request summary…"
          className="flex-1 bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[10px] text-white" />
        <button onClick={() => void create()} disabled={busy || !summary.trim()}
          className="px-2 py-1 text-[10px] bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white rounded">Request</button>
      </div>
    </div>
  );
}

// ── workflows ─────────────────────────────────────────────────────────────

function WorkflowDetail({ pid, id, onChanged }: { pid: string; id: string; onChanged: () => void }) {
  const [data, setData] = useState<{ workflow: SecurityWorkflow; steps: WorkflowStep[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    securityWorkflowApi.getWorkflow(pid, id)
      .then(setData).catch((e) => setErr(String(e)));
  }, [pid, id]);
  if (err) return <div className="text-[11px] text-red-400 py-2">{err}</div>;
  if (!data) return <div className="text-[11px] text-neutral-500 py-2">Loading…</div>;
  const w = data.workflow;
  return (
    <div className="border border-neutral-800 rounded p-2 flex flex-col gap-1.5 ml-4">
      <div className="text-[10px] text-neutral-500">
        scope {w.scope_id ? w.scope_id.slice(0, 8) : "none"} · autonomy {w.autonomy_level ?? "—"} ·
        job {w.job_id ? w.job_id.slice(0, 8) : "—"} · report {w.report_id ? w.report_id.slice(0, 8) : "—"}
      </div>
      {Object.keys(w.stats ?? {}).length > 0 && (
        <pre className="text-[9px] text-neutral-500 overflow-auto max-h-24 bg-neutral-950/60 rounded p-1.5">
          {JSON.stringify(w.stats, null, 1)}
        </pre>
      )}
      <div className="flex flex-col gap-1">
        {data.steps.map((s) => (
          <div key={s.id} className="flex items-center gap-2 text-[10px]">
            <span className="text-neutral-600 w-4">{s.seq}.</span>
            <span className="text-neutral-300 w-32">{STEP_LABELS[s.step] ?? s.step}</span>
            <St v={s.status} />
            {s.run_type && <span className="text-neutral-600">{s.run_type}</span>}
            {s.error && <span className="text-red-400 truncate">{s.error}</span>}
            <span className="text-neutral-600 ml-auto">{ts(s.finished_at ?? s.started_at)}</span>
          </div>
        ))}
      </div>
      <div className="flex gap-1.5">
        {["awaiting_approval", "pending", "failed", "partial"].includes(w.status) && (
          <button onClick={() => void securityWorkflowApi.resumeWorkflow(pid, w.id).then(onChanged).catch(() => {})}
            className="px-2 py-0.5 text-[10px] bg-sky-600/80 hover:bg-sky-500 text-white rounded">Resume</button>
        )}
        {["pending", "running", "awaiting_approval", "partial"].includes(w.status) && (
          <button onClick={() => void securityWorkflowApi.cancelWorkflow(pid, w.id).then(onChanged).catch(() => {})}
            className="px-2 py-0.5 text-[10px] bg-rose-600/80 hover:bg-rose-500 text-white rounded">Cancel</button>
        )}
      </div>
    </div>
  );
}

function WorkflowsCard({ pid, scopes, onChanged }: { pid: string; scopes: SecurityScope[]; onChanged: () => void }) {
  const [items, setItems] = useState<SecurityWorkflow[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [selSteps, setSelSteps] = useState<Set<string>>(new Set(ALL_STEPS));
  const [scopeId, setScopeId] = useState("");
  const [level, setLevel] = useState("");

  const load = useCallback(async () => {
    try { setItems((await securityWorkflowApi.listWorkflows(pid)).items); setErr(null); }
    catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, [load]);

  const toggleStep = (s: string) => {
    setSelSteps((prev) => {
      const n = new Set(prev);
      if (n.has(s)) n.delete(s); else n.add(s);
      return n;
    });
  };
  const create = async () => {
    setBusy(true);
    try {
      await securityWorkflowApi.createWorkflow(pid, {
        scope_id: scopeId || undefined,
        steps: [...selSteps],
        autonomy_level: level || undefined,
      });
      await load(); onChanged();
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  return (
    <div className="border border-neutral-800 rounded-lg p-3 flex flex-col gap-2">
      <div className="text-[11px] font-semibold text-white">Defensive workflows ({items.length})</div>
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      <div className="flex flex-wrap items-center gap-1.5">
        <select value={scopeId} onChange={(e) => setScopeId(e.target.value)}
          className="bg-neutral-900 border border-neutral-700 rounded px-1.5 py-1 text-[10px] text-white">
          <option value="">No scope (read-only intel steps only)</option>
          {scopes.filter((s) => s.status === "active").map((s) =>
            <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <select value={level} onChange={(e) => setLevel(e.target.value)}
          className="bg-neutral-900 border border-neutral-700 rounded px-1.5 py-1 text-[10px] text-white">
          <option value="">Policy default</option>
          <option value="manual">manual</option>
          <option value="assisted">assisted</option>
          <option value="pre_authorized">pre-authorized</option>
        </select>
        {ALL_STEPS.map((s) => (
          <button key={s} onClick={() => toggleStep(s)}
            className={`px-1.5 py-0.5 text-[9px] rounded border ${selSteps.has(s)
              ? "border-sky-500/50 bg-sky-500/15 text-sky-200"
              : "border-neutral-700 text-neutral-500"}`}>
            {STEP_LABELS[s]}
          </button>
        ))}
        <button onClick={() => void create()} disabled={busy || selSteps.size === 0}
          className="px-2.5 py-1 text-[10px] bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white rounded flex items-center gap-1 ml-auto">
          {busy ? <LoaderCircle size={10} className="spin" /> : <Play size={10} />} Run workflow
        </button>
      </div>
      {items.map((w) => (
        <div key={w.id} className="border border-neutral-800 rounded">
          <button onClick={() => setOpenId(openId === w.id ? null : w.id)}
            className="w-full flex items-center gap-2 px-2 py-1.5 text-left hover:bg-neutral-900/50">
            {openId === w.id ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
            <span className="text-[10px] text-neutral-500">{ts(w.created_at)}</span>
            <span className="text-[11px] text-neutral-200 flex-1 truncate">{w.name}</span>
            <span className="text-[9px] text-neutral-500">{(w.steps ?? []).length} steps</span>
            <St v={w.status} />
          </button>
          {openId === w.id && <WorkflowDetail pid={pid} id={w.id} onChanged={() => { void load(); onChanged(); }} />}
        </div>
      ))}
      {items.length === 0 && <div className="text-[11px] text-neutral-500 py-2">No workflows yet.</div>}
    </div>
  );
}

// ── reports ───────────────────────────────────────────────────────────────

function ReportView({ pid, id, onClose }: { pid: string; id: string; onClose: () => void }) {
  const [data, setData] = useState<{ report: SecurityReport; report_json: Record<string, unknown> } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    securityWorkflowApi.getReport(pid, id).then(setData).catch((e) => setErr(String(e)));
  }, [pid, id]);
  if (err) return <div className="text-[11px] text-red-400 py-2">{err}</div>;
  if (!data) return <div className="text-[11px] text-neutral-500 py-2">Loading…</div>;
  const rj = data.report_json;
  const Section = ({ title, children }: { title: string; children: React.ReactNode }) => (
    <div className="border border-neutral-800 rounded p-2">
      <div className="text-[10px] font-semibold text-neutral-300 mb-1">{title}</div>
      {children}
    </div>
  );
  const kv = (o: Record<string, unknown> | undefined) =>
    o ? <pre className="text-[9px] text-neutral-400 overflow-auto max-h-40 bg-neutral-950/60 rounded p-1.5">{JSON.stringify(o, null, 1)}</pre> : null;
  return (
    <div className="border border-neutral-800 rounded p-2 flex flex-col gap-2 ml-4">
      <div className="flex items-center justify-between">
        <span className="text-[11px] text-white">{data.report.title}</span>
        <div className="flex gap-1.5">
          <a href={`/api/v1/projects/${pid}/security/reports/${id}/export`}
            className="px-2 py-0.5 text-[10px] bg-neutral-800 hover:bg-neutral-700 border border-neutral-700 rounded text-neutral-200 flex items-center gap-1">
            <FileText size={10} /> Export .md
          </a>
          <button onClick={onClose} className="px-2 py-0.5 text-[10px] text-neutral-500 hover:text-neutral-300">Close</button>
        </div>
      </div>
      {Array.isArray(rj.limitations) && rj.limitations.length > 0 && (
        <div className="text-[10px] text-amber-300 border border-amber-500/20 bg-amber-500/5 rounded p-1.5">
          Limitations: {(rj.limitations as string[]).join("; ")}
        </div>
      )}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
        <Section title="Scope & authorization">{kv(rj.scope as Record<string, unknown>)}</Section>
        <Section title="Coverage">{kv(rj.coverage as Record<string, unknown>)}</Section>
        <Section title="Verified findings">{kv(rj.verified as Record<string, unknown>)}</Section>
        <Section title="Potential / unverified">{kv(rj.potential as Record<string, unknown>)}</Section>
        <Section title="Risk priorities">{kv(rj.risk_priorities as Record<string, unknown>)}</Section>
        <Section title="Remediation">{kv(rj.remediation as Record<string, unknown>)}</Section>
      </div>
    </div>
  );
}

function ReportsCard({ pid, onChanged }: { pid: string; onChanged: () => void }) {
  const [items, setItems] = useState<SecurityReport[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setItems((await securityWorkflowApi.listReports(pid)).items); setErr(null); }
    catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);

  const generate = async () => {
    setBusy(true);
    try { await securityWorkflowApi.createReport(pid, {}); await load(); onChanged(); }
    catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  return (
    <div className="border border-neutral-800 rounded-lg p-3 flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <div className="text-[11px] font-semibold text-white">Security reports ({items.length})</div>
        <button onClick={() => void generate()} disabled={busy}
          className="px-2.5 py-1 text-[10px] bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white rounded flex items-center gap-1">
          {busy ? <LoaderCircle size={10} className="spin" /> : <FileText size={10} />} Generate report
        </button>
      </div>
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      {items.map((r) => (
        <div key={r.id} className="border border-neutral-800 rounded">
          <button onClick={() => setOpenId(openId === r.id ? null : r.id)}
            className="w-full flex items-center gap-2 px-2 py-1.5 text-left hover:bg-neutral-900/50">
            {openId === r.id ? <ChevronDown size={11} /> : <ChevronRight size={11} />}
            <span className="text-[10px] text-neutral-500">{ts(r.created_at)}</span>
            <span className="text-[11px] text-neutral-200 flex-1 truncate">{r.title}</span>
            <span className="text-[9px] text-neutral-500">by {r.generated_by ?? "—"}</span>
            <St v={r.status} />
          </button>
          {openId === r.id && <ReportView pid={pid} id={r.id} onClose={() => setOpenId(null)} />}
        </div>
      ))}
      {items.length === 0 && <div className="text-[11px] text-neutral-500 py-2">No reports yet.</div>}
    </div>
  );
}

// ── panel ─────────────────────────────────────────────────────────────────

export function SecurityWorkflowPanel({ pid, scopes }: { pid: string; scopes: SecurityScope[] }) {
  const noop = useCallback(() => {}, []);
  return (
    <div className="flex flex-col gap-3">
      <AutonomyCard pid={pid} onChanged={noop} />
      <ApprovalsCard pid={pid} onChanged={noop} />
      <WorkflowsCard pid={pid} scopes={scopes} onChanged={noop} />
      <ReportsCard pid={pid} onChanged={noop} />
      <div className="text-[9px] text-neutral-600">
        Autonomous operations stay inside registered scope, revalidate authorization at execution time, honor kill switches and never perform intrusive or destructive actions.
      </div>
    </div>
  );
}
