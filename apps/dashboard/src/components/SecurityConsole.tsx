import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  LoaderCircle,
  OctagonX,
  Play,
  Plus,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { securityApi } from "../lib/api";
import { SecurityInventoryPanel } from "./SecurityInventoryPanel";
import { SecurityVulnPanel } from "./SecurityVulnPanel";
import { SecurityConfigPanel } from "./SecurityConfigPanel";
import { SecurityThreatPanel } from "./SecurityThreatPanel";
import { SecurityRiskPanel } from "./SecurityRiskPanel";
import { SecurityMonitorPanel } from "./SecurityMonitorPanel";
import { SecurityWorkflowPanel } from "./SecurityWorkflowPanel";
import type {
  SecurityAssessment,
  SecurityAsset,
  SecurityAuditEvent,
  SecurityKillSwitch,
  SecurityPolicy,
  SecurityScanProfile,
  SecurityScope,
} from "../lib/api";
import type { Project } from "../types";

const STATUS_STYLES: Record<string, string> = {
  pending: "bg-neutral-500/15 text-neutral-300 border-neutral-500/30",
  active: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  authorized: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  running: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  requested: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  suspended: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  expired: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  blocked: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  revoked: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  cancelled: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
};

function Badge({ status }: { status: string }) {
  return (
    <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${STATUS_STYLES[status] ?? "bg-neutral-700/30 text-neutral-400 border-neutral-600/30"}`}>
      {status.replace(/_/g, " ")}
    </span>
  );
}

function WarningBanner({ scopes }: { scopes: SecurityScope[] }) {
  const warnings = scopes.filter((s) => s.status !== "active");
  if (!warnings.length) return null;
  return (
    <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 flex items-start gap-2">
      <AlertTriangle size={14} className="text-amber-400 mt-0.5 shrink-0" />
      <div className="text-[11px] text-amber-200">
        {warnings.length} authorization scope{warnings.length > 1 ? "s are" : " is"} not active — assessments against {warnings.length > 1 ? "them" : "it"} will be blocked:{" "}
        {warnings.map((s) => `${s.name} (${s.status})`).join(", ")}
      </div>
    </div>
  );
}

function ScopeCard({
  scope, pid, onChanged,
}: { scope: SecurityScope; pid: string; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const act = async (action: "approve" | "suspend" | "resume" | "revoke") => {
    if (busy) return;
    setBusy(true);
    try { await securityApi.scopeAction(pid, scope.id, action); onChanged(); }
    catch { /* surfaced via reload */ }
    finally { setBusy(false); }
  };
  const actions: { label: string; action: "approve" | "suspend" | "resume" | "revoke"; danger?: boolean }[] = [];
  if (scope.status === "pending") actions.push({ label: "Approve", action: "approve" });
  if (scope.status === "active") actions.push({ label: "Suspend", action: "suspend" });
  if (scope.status === "suspended") actions.push({ label: "Resume", action: "resume" });
  if (["pending", "active", "suspended"].includes(scope.status))
    actions.push({ label: "Revoke", action: "revoke", danger: true });
  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.02]">
      <button className="w-full text-left px-3 py-2.5 flex items-center gap-2.5 hover:bg-white/[0.03]" onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={13} className="text-neutral-600" /> : <ChevronRight size={13} className="text-neutral-600" />}
        <ShieldCheck size={14} className="text-neutral-400" />
        <span className="text-xs text-neutral-200 flex-1 font-medium">{scope.name}</span>
        <Badge status={scope.status} />
        {scope.expires_at && scope.status === "active" && (
          <span className="text-[9px] text-neutral-500">expires {scope.expires_at.slice(0, 10)}</span>
        )}
      </button>
      {open && (
        <div className="px-3 pb-3 border-t border-white/5 flex flex-col gap-2 text-[11px]">
          <div className="pt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-neutral-400">
            <div>ref: <span className="text-neutral-200">{scope.authorization_ref ?? "—"}</span></div>
            <div>created by: <span className="text-neutral-200">{scope.created_by}</span></div>
            {scope.approved_by && <div>approved by: <span className="text-neutral-200">{scope.approved_by} {scope.approved_at?.slice(0, 10)}</span></div>}
            {scope.revoked_by && <div>revoked by: <span className="text-rose-300">{scope.revoked_by} {scope.revoked_at?.slice(0, 10)}</span></div>}
            <div>rate: <span className="text-neutral-200">{scope.max_requests_per_minute}/min</span></div>
            <div>concurrency: <span className="text-neutral-200">{scope.max_concurrent_jobs}</span></div>
            <div className="col-span-2">targets: {scope.authorized_targets.map((t) => `${t.type}:${t.value}`).join(", ") || "—"}</div>
            <div className="col-span-2">permitted: {scope.permitted_types.join(", ") || "any"} · prohibited: {scope.prohibited_types.join(", ") || "none"}</div>
            {scope.allowed_windows?.length ? (
              <div className="col-span-2">windows: {scope.allowed_windows.map((w) => `${(w.days ?? []).join("/")} ${w.start}–${w.end}`).join("; ")}</div>
            ) : null}
            {scope.notes && <div className="col-span-2 text-neutral-500">{scope.notes}</div>}
          </div>
          {actions.length > 0 && (
            <div className="flex gap-2 pt-1">
              {actions.map((a) => (
                <button key={a.action} className={`button ${a.danger ? "" : "button-primary"}`} disabled={busy}
                  onClick={() => void act(a.action)}
                  style={a.danger ? { borderColor: "rgba(244,63,94,.4)", color: "#fda4af" } : undefined}>
                  {busy ? <LoaderCircle size={12} className="spin" /> : null}{a.label}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function ScopeForm({ pid, onCreated }: { pid: string; onCreated: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [targets, setTargets] = useState("");
  const [permitted, setPermitted] = useState("port_scan,vuln_scan");
  const [prohibited, setProhibited] = useState("exploit");
  const [ref, setRef] = useState("");
  const [expires, setExpires] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const submit = async () => {
    const targetList = targets.split(",").map((t) => t.trim()).filter(Boolean)
      .map((v) => {
        const [type, ...rest] = v.split(":");
        return rest.length ? { type: type.trim().toLowerCase(), value: rest.join(":").trim() } : { type: "domain", value: v };
      });
    if (!name.trim() || !targetList.length) { setErr("Name and at least one target (domain:value or bare domain) required"); return; }
    setBusy(true); setErr(null);
    try {
      await securityApi.createScope(pid, {
        name: name.trim(),
        authorized_targets: targetList,
        permitted_types: permitted.split(",").map((s) => s.trim()).filter(Boolean),
        prohibited_types: prohibited.split(",").map((s) => s.trim()).filter(Boolean),
        authorization_ref: ref.trim() || undefined,
        expires_at: expires ? new Date(expires).toISOString() : undefined,
      });
      setOpen(false); setName(""); setTargets(""); setRef(""); setExpires("");
      onCreated();
    } catch (e) { setErr(e instanceof Error ? e.message : "Failed to create scope"); }
    finally { setBusy(false); }
  };
  if (!open) return <button className="button" onClick={() => setOpen(true)}><Plus size={13} /> New scope</button>;
  return (
    <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
      <div className="text-neutral-300 font-medium">Register authorization scope</div>
      <input className="form-input" placeholder="Scope name" value={name} onChange={(e) => setName(e.target.value)} />
      <input className="form-input" placeholder="Targets: example.com, ip:10.0.0.0/8, asset:<id>" value={targets} onChange={(e) => setTargets(e.target.value)} />
      <div className="grid grid-cols-2 gap-2">
        <input className="form-input" placeholder="Permitted types (csv)" value={permitted} onChange={(e) => setPermitted(e.target.value)} />
        <input className="form-input" placeholder="Prohibited types (csv)" value={prohibited} onChange={(e) => setProhibited(e.target.value)} />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <input className="form-input" placeholder="Approval reference" value={ref} onChange={(e) => setRef(e.target.value)} />
        <input className="form-input" type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} title="Expires at" />
      </div>
      {err && <div className="text-rose-300">{err}</div>}
      <div className="flex gap-2">
        <button className="button button-primary" onClick={() => void submit()} disabled={busy}>
          {busy ? <LoaderCircle size={12} className="spin" /> : <CheckCircle2 size={12} />} Create (pending)
        </button>
        <button className="button" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </div>
  );
}

function AssessmentRow({ a, pid, onChanged }: { a: SecurityAssessment; pid: string; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const cancel = async () => {
    setBusy(true);
    try { await securityApi.cancelAssessment(pid, a.id); onChanged(); }
    catch { /* ignore */ } finally { setBusy(false); }
  };
  const cancellable = !["completed", "failed", "cancelled", "blocked"].includes(a.status);
  const failedChecks = (a.policy_decision?.checks ?? []).filter((c) => !c.ok);
  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.02]">
      <div className="px-3 py-2 flex items-center gap-2.5">
        <button onClick={() => setOpen(!open)} className="flex items-center gap-1.5 flex-1 text-left">
          {open ? <ChevronDown size={12} className="text-neutral-600" /> : <ChevronRight size={12} className="text-neutral-600" />}
          <span className="text-xs text-neutral-200">{a.assessment_type}</span>
          <span className="text-[10px] text-neutral-500 font-mono">{a.target}</span>
        </button>
        <Badge status={a.status} />
        {cancellable && (
          <button className="button !px-2 !py-1 text-[10px]" disabled={busy} onClick={() => void cancel()}>
            {busy ? <LoaderCircle size={11} className="spin" /> : <OctagonX size={11} />} Cancel
          </button>
        )}
      </div>
      {open && (
        <div className="px-3 pb-3 border-t border-white/5 text-[11px] flex flex-col gap-1.5">
          <div className="pt-2 text-neutral-400">
            requested by <span className="text-neutral-200">{a.requested_by}</span> · {a.created_at.slice(0, 19).replace("T", " ")}
            {a.job_id && <> · job <span className="font-mono text-neutral-500">{a.job_id.slice(0, 8)}</span></>}
          </div>
          {a.error && <div className="text-rose-300">{a.error}</div>}
          {failedChecks.length > 0 && (
            <div className="text-amber-300">
              blocked by: {failedChecks.map((c) => `${c.check} (${c.detail})`).join("; ")}
            </div>
          )}
          {a.result?.note ? <div className="text-neutral-400">{String(a.result.note)}</div> : null}
          {a.finished_at && <div className="text-[9px] text-neutral-600">finished {a.finished_at.slice(0, 19).replace("T", " ")}</div>}
        </div>
      )}
    </div>
  );
}

function AssessmentForm({ pid, scopes, profiles, onCreated }: {
  pid: string; scopes: SecurityScope[]; profiles: SecurityScanProfile[]; onCreated: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [scopeId, setScopeId] = useState("");
  const [atype, setAtype] = useState("port_scan");
  const [targets, setTargets] = useState("");
  const [profileId, setProfileId] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const activeScopes = scopes.filter((s) => s.status === "active");
  const submit = async () => {
    const t = targets.split(",").map((s) => s.trim()).filter(Boolean);
    if (!scopeId || !t.length) { setErr("Scope and at least one target required"); return; }
    setBusy(true); setErr(null);
    try {
      await securityApi.requestAssessment(pid, {
        scope_id: scopeId, assessment_type: atype, targets: t,
        scan_profile_id: profileId || undefined,
      });
      setOpen(false); setTargets(""); onCreated();
    } catch (e) { setErr(e instanceof Error ? e.message : "Request failed"); }
    finally { setBusy(false); }
  };
  if (!open) return (
    <button className="button" onClick={() => setOpen(true)} disabled={!activeScopes.length}
      title={activeScopes.length ? "" : "No active authorization scope"}>
      <Play size={13} /> Request assessment
    </button>
  );
  return (
    <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
      <div className="text-neutral-300 font-medium">Request authorized assessment</div>
      <select className="form-select" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
        <option value="">Select active scope…</option>
        {activeScopes.map((s) => <option key={s.id} value={s.id} className="bg-neutral-900">{s.name}</option>)}
      </select>
      <div className="grid grid-cols-2 gap-2">
        <input className="form-input" placeholder="Assessment type" value={atype} onChange={(e) => setAtype(e.target.value)} />
        <select className="form-select" value={profileId} onChange={(e) => setProfileId(e.target.value)}>
          <option value="">No scan profile</option>
          {profiles.map((p) => <option key={p.id} value={p.id} className="bg-neutral-900">{p.name}</option>)}
        </select>
      </div>
      <input className="form-input" placeholder="Targets (comma-separated, must be in scope)" value={targets} onChange={(e) => setTargets(e.target.value)} />
      {err && <div className="text-rose-300">{err}</div>}
      <div className="flex gap-2">
        <button className="button button-primary" onClick={() => void submit()} disabled={busy}>
          {busy ? <LoaderCircle size={12} className="spin" /> : <Play size={12} />} Submit
        </button>
        <button className="button" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </div>
  );
}

function SimpleListForm({ title, fields, onSubmit, busy, err }: {
  title: string; fields: { key: string; label: string; placeholder?: string }[];
  onSubmit: (v: Record<string, string>) => void; busy: boolean; err: string | null;
}) {
  const [open, setOpen] = useState(false);
  const [vals, setVals] = useState<Record<string, string>>({});
  if (!open) return <button className="button" onClick={() => setOpen(true)}><Plus size={13} /> {title}</button>;
  return (
    <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
      {fields.map((f) => (
        <input key={f.key} className="form-input" placeholder={f.placeholder ?? f.label} value={vals[f.key] ?? ""}
          onChange={(e) => setVals({ ...vals, [f.key]: e.target.value })} />
      ))}
      {err && <div className="text-rose-300">{err}</div>}
      <div className="flex gap-2">
        <button className="button button-primary" disabled={busy} onClick={() => onSubmit(vals)}>
          {busy ? <LoaderCircle size={12} className="spin" /> : <Plus size={12} />} Create
        </button>
        <button className="button" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </div>
  );
}

export function SecurityConsole({
  projects, activeProjectId, onSelectProject,
}: {
  projects: Project[]; activeProjectId: string; onSelectProject: (id: string) => void;
}) {
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? projects[0];
  const pid = activeProject?.id ?? "";
  const [tab, setTab] = useState<"scopes" | "assessments" | "assets" | "policies" | "profiles" | "inventory" | "graph" | "discovery" | "vulns" | "config" | "threats" | "risk" | "monitor" | "workflows" | "audit">("scopes");
  const [scopes, setScopes] = useState<SecurityScope[]>([]);
  const [assessments, setAssessments] = useState<SecurityAssessment[]>([]);
  const [assets, setAssets] = useState<SecurityAsset[]>([]);
  const [policies, setPolicies] = useState<SecurityPolicy[]>([]);
  const [profiles, setProfiles] = useState<SecurityScanProfile[]>([]);
  const [audit, setAudit] = useState<SecurityAuditEvent[]>([]);
  const [ks, setKs] = useState<SecurityKillSwitch | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [formBusy, setFormBusy] = useState(false);
  const [formErr, setFormErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!pid) return;
    setLoading(true); setError(null);
    try {
      const [k, sc, as, ast, pol, prof, au] = await Promise.all([
        securityApi.killswitch(pid),
        securityApi.listScopes(pid),
        securityApi.listAssessments(pid),
        securityApi.listAssets(pid),
        securityApi.listPolicies(pid),
        securityApi.listProfiles(pid),
        securityApi.listAudit(pid, { limit: 200 }),
      ]);
      setKs(k); setScopes(sc.items); setAssessments(as.items);
      setAssets(ast.items); setPolicies(pol.items); setProfiles(prof.items);
      setAudit(au.items);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load security data");
    } finally { setLoading(false); }
  }, [pid]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const active = assessments.some((a) => ["requested", "authorized", "running"].includes(a.status));
    if (!active) return;
    const t = setInterval(() => { void load(); }, 5000);
    return () => clearInterval(t);
  }, [assessments, load]);

  const toggleKill = async () => {
    if (!ks) return;
    setFormBusy(true);
    try { await securityApi.setKillswitch(pid, !ks.project_disabled); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "Kill switch update failed"); }
    finally { setFormBusy(false); }
  };

  const scopeById = useMemo(() => new Map(scopes.map((s) => [s.id, s])), [scopes]);

  if (!activeProject) return <div className="p-8 text-center text-neutral-400">Select a project first.</div>;

  const disabled = ks?.global_env_disabled || ks?.project_disabled;
  const TABS = [
    ["scopes", `Scopes (${scopes.length})`],
    ["assessments", `Assessments (${assessments.length})`],
    ["assets", `Assets (${assets.length})`],
    ["policies", `Policies (${policies.length})`],
    ["profiles", `Profiles (${profiles.length})`],
    ["inventory", "Inventory"],
    ["graph", "Graph"],
    ["discovery", "Discovery"],
    ["vulns", "Vulnerabilities"],
    ["config", "Config Assessment"],
    ["threats", "Threat Intel"],
    ["risk", "Risk & Remediation"],
    ["monitor", "Monitoring"],
    ["workflows", "Workflows & Reports"],
    ["audit", `Audit (${audit.length})`],
  ] as const;

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between">
        <div>
          <div className="eyebrow"><span className="eyebrow-line" /> AUTHORIZED CYBERSECURITY</div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            Security<span className="heading-period">.</span>
          </h1>
          <p className="page-subtitle">
            No assessment runs without an active authorization scope. All checks are enforced server-side; every decision is written to the append-only audit trail.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {projects.length > 1 && (
            <select className="bg-white/5 border border-white/10 rounded-lg px-3 py-1.5 text-xs text-white"
              value={activeProject.id} onChange={(e) => onSelectProject(e.target.value)} aria-label="Project">
              {projects.map((p) => <option key={p.id} value={p.id} className="bg-neutral-900 text-white">{p.name}</option>)}
            </select>
          )}
          <button className="button" onClick={() => void load()} disabled={loading}>
            {loading ? <LoaderCircle size={14} className="spin" /> : <RefreshCw size={14} />} Refresh
          </button>
        </div>
      </div>

      {/* kill switch status */}
      <div className={`rounded-lg border px-3 py-2.5 flex items-center gap-3 ${disabled ? "border-rose-500/40 bg-rose-500/10" : "border-emerald-500/25 bg-emerald-500/5"}`}>
        {disabled ? <Ban size={16} className="text-rose-400 shrink-0" /> : <ShieldCheck size={16} className="text-emerald-400 shrink-0" />}
        <div className="flex-1 text-[11px]">
          {ks?.global_env_disabled && <span className="text-rose-300 font-medium">GLOBAL kill switch active (UGA_SECURITY_DISABLED) — all security work is blocked. </span>}
          {ks?.project_disabled && <span className="text-rose-300 font-medium">PROJECT kill switch active — new assessments blocked. </span>}
          {!disabled && <span className="text-emerald-300">Security engine enabled.</span>}
        </div>
        {!ks?.global_env_disabled && (
          <button className={`button ${ks?.project_disabled ? "" : ""}`} disabled={formBusy} onClick={() => void toggleKill()}
            style={ks?.project_disabled ? undefined : { borderColor: "rgba(244,63,94,.4)", color: "#fda4af" }}>
            {formBusy ? <LoaderCircle size={12} className="spin" /> : ks?.project_disabled ? <ShieldCheck size={12} /> : <Ban size={12} />}
            {ks?.project_disabled ? "Re-enable project" : "Disable project"}
          </button>
        )}
      </div>

      {error && <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-[11px] text-rose-300 flex items-center gap-2"><XCircle size={13} />{error}</div>}
      <WarningBanner scopes={scopes} />

      {/* tabs */}
      <div className="flex gap-1 border-b border-white/10">
        {TABS.map(([key, label]) => (
          <button key={key} onClick={() => setTab(key)}
            className={`px-3 py-1.5 text-[11px] font-medium border-b-2 -mb-px ${tab === key ? "border-sky-400 text-white" : "border-transparent text-neutral-500 hover:text-neutral-300"}`}>
            {label}
          </button>
        ))}
      </div>

      {tab === "scopes" && (
        <div className="flex flex-col gap-2">
          <ScopeForm pid={pid} onCreated={() => void load()} />
          {scopes.length === 0 && <div className="text-[11px] text-neutral-500 py-4 text-center">No authorization scopes registered. Create one to authorize assessments.</div>}
          {scopes.map((s) => <ScopeCard key={s.id} scope={s} pid={pid} onChanged={() => void load()} />)}
        </div>
      )}

      {tab === "assessments" && (
        <div className="flex flex-col gap-2">
          <AssessmentForm pid={pid} scopes={scopes} profiles={profiles} onCreated={() => void load()} />
          {assessments.length === 0 && <div className="text-[11px] text-neutral-500 py-4 text-center">No assessments requested yet.</div>}
          {assessments.map((a) => (
            <AssessmentRow key={a.id} a={{ ...a, policy_decision: a.policy_decision }} pid={pid}
              onChanged={() => void load()} />
          ))}
        </div>
      )}

      {tab === "assets" && (
        <div className="flex flex-col gap-2">
          <SimpleListForm title="Register asset" busy={formBusy} err={formErr}
            fields={[
              { key: "name", label: "Name", placeholder: "Asset name" },
              { key: "asset_type", label: "Type", placeholder: "domain | hostname | ip | ip_range | url" },
              { key: "value", label: "Value", placeholder: "example.com / 10.0.0.0/8 / https://…" },
              { key: "owner_contact", label: "Owner contact", placeholder: "Optional" },
            ]}
            onSubmit={async (v) => {
              if (!v.name || !v.asset_type || !v.value) { setFormErr("Name, type and value required"); return; }
              setFormBusy(true); setFormErr(null);
              try {
                await securityApi.createAsset(pid, {
                  name: v.name, asset_type: v.asset_type.toLowerCase(), value: v.value,
                  owner_contact: v.owner_contact || undefined,
                });
                setFormErr(null); await load();
              } catch (e) { setFormErr(e instanceof Error ? e.message : "Failed"); }
              finally { setFormBusy(false); }
            }} />
          {assets.map((a) => (
            <div key={a.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5 text-[11px]">
              <span className="text-neutral-200 font-medium">{a.name}</span>
              <Badge status={a.asset_type} />
              <span className="text-neutral-400 font-mono">{a.value}</span>
              {a.owner_contact && <span className="text-neutral-600">· {a.owner_contact}</span>}
            </div>
          ))}
        </div>
      )}

      {tab === "policies" && (
        <div className="flex flex-col gap-2">
          <SimpleListForm title="Create policy" busy={formBusy} err={formErr}
            fields={[
              { key: "name", label: "Name", placeholder: "Policy name" },
              { key: "prohibited_types", label: "Prohibited types", placeholder: "csv e.g. exploit,dos" },
              { key: "allowed_types", label: "Allowed types", placeholder: "csv (optional)" },
              { key: "max_targets", label: "Max targets/request", placeholder: "number (optional)" },
            ]}
            onSubmit={async (v) => {
              if (!v.name) { setFormErr("Name required"); return; }
              setFormBusy(true); setFormErr(null);
              try {
                await securityApi.createPolicy(pid, {
                  name: v.name, enabled: true,
                  rules: {
                    prohibited_types: (v.prohibited_types ?? "").split(",").map((s) => s.trim()).filter(Boolean),
                    allowed_types: (v.allowed_types ?? "").split(",").map((s) => s.trim()).filter(Boolean),
                    ...(v.max_targets ? { max_targets_per_request: Number(v.max_targets) } : {}),
                  },
                });
                await load();
              } catch (e) { setFormErr(e instanceof Error ? e.message : "Failed"); }
              finally { setFormBusy(false); }
            }} />
          {policies.map((p) => (
            <div key={p.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5 text-[11px]">
              <span className="text-neutral-200 font-medium">{p.name}</span>
              <Badge status={p.enabled ? "active" : "suspended"} />
              <span className="text-neutral-500 truncate flex-1">{JSON.stringify(p.rules ?? {})}</span>
              <button className="button !px-2 !py-1 text-[10px]" onClick={async () => {
                try { await securityApi.updatePolicy(pid, p.id, { enabled: !p.enabled }); await load(); } catch { /* ignore */ }
              }}>{p.enabled ? "Disable" : "Enable"}</button>
            </div>
          ))}
        </div>
      )}

      {tab === "profiles" && (
        <div className="flex flex-col gap-2">
          <SimpleListForm title="Create scan profile" busy={formBusy} err={formErr}
            fields={[
              { key: "name", label: "Name", placeholder: "Profile name" },
              { key: "assessment_type", label: "Assessment type", placeholder: "port_scan | vuln_scan | …" },
              { key: "timeout_seconds", label: "Timeout (s)", placeholder: "300" },
            ]}
            onSubmit={async (v) => {
              if (!v.name || !v.assessment_type) { setFormErr("Name and assessment type required"); return; }
              setFormBusy(true); setFormErr(null);
              try {
                await securityApi.createProfile(pid, {
                  name: v.name, assessment_type: v.assessment_type.toLowerCase(),
                  timeout_seconds: v.timeout_seconds ? Number(v.timeout_seconds) : 300,
                  scope_id: scopes.find((s) => s.status === "active")?.id ?? undefined,
                });
                await load();
              } catch (e) { setFormErr(e instanceof Error ? e.message : "Failed"); }
              finally { setFormBusy(false); }
            }} />
          {profiles.map((p) => (
            <div key={p.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5 text-[11px]">
              <span className="text-neutral-200 font-medium">{p.name}</span>
              <span className="text-neutral-400">{p.assessment_type}</span>
              <Badge status={p.enabled ? "active" : "suspended"} />
              <span className="text-neutral-600">timeout {p.timeout_seconds}s</span>
              <span className="text-neutral-600 truncate flex-1">scope {scopeById.get(p.scope_id ?? "")?.name ?? "any"}</span>
            </div>
          ))}
        </div>
      )}

      {(tab === "inventory" || tab === "graph" || tab === "discovery") && (
        <SecurityInventoryPanel pid={pid} scopes={scopes}
          view={tab === "inventory" ? "assets" : tab === "graph" ? "graph" : "discovery"}
          onChanged={() => void load()} />
      )}

      {tab === "vulns" && <SecurityVulnPanel pid={pid} scopes={scopes} />}
      {tab === "config" && <SecurityConfigPanel pid={pid} scopes={scopes} />}
      {tab === "threats" && <SecurityThreatPanel pid={pid} />}
      {tab === "risk" && <SecurityRiskPanel pid={pid} />}
      {tab === "monitor" && <SecurityMonitorPanel pid={pid} scopes={scopes} />}
      {tab === "workflows" && <SecurityWorkflowPanel pid={pid} scopes={scopes} />}

      {tab === "audit" && (
        <div className="flex flex-col gap-1">
          {audit.length === 0 && <div className="text-[11px] text-neutral-500 py-4 text-center">No audit events yet.</div>}
          {audit.map((e) => (
            <div key={e.id} className="rounded border border-white/5 bg-white/[0.015] px-3 py-1.5 flex items-center gap-2.5 text-[10px]">
              <span className="text-neutral-500 font-mono w-36 shrink-0">{e.created_at.slice(0, 19).replace("T", " ")}</span>
              <span className="text-sky-300 font-medium w-44 shrink-0">{e.event_type}</span>
              <span className="text-neutral-400 w-20 shrink-0">{e.actor}</span>
              <span className="text-neutral-600 truncate flex-1">{e.scope_id ? `scope ${e.scope_id.slice(0, 8)} ` : ""}{e.assessment_id ? `assessment ${e.assessment_id.slice(0, 8)}` : ""}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
