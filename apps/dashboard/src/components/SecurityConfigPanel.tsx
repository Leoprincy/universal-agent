import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  LoaderCircle,
  OctagonX,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  ShieldX,
  XCircle,
} from "lucide-react";
import { securityConfigApi, securityInventoryApi } from "../lib/api";
import type {
  ConfigAssessmentRun,
  ConfigCheck,
  ConfigFinding,
  ConfigPostureItem,
  InventoryAsset,
  SecurityScope,
} from "../lib/api";

const RESULT_STYLES: Record<string, string> = {
  passed: "text-emerald-300",
  failed: "text-rose-300",
  warning: "text-amber-300",
  not_applicable: "text-neutral-500",
  unable_to_verify: "text-fuchsia-300",
};
const SEV_STYLES: Record<string, string> = {
  critical: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  high: "bg-orange-500/15 text-orange-300 border-orange-500/30",
  medium: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  low: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  info: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
};
const STATUS_STYLES: Record<string, string> = {
  open: "bg-emerald-500/10 text-emerald-300 border-emerald-500/20",
  acknowledged: "bg-sky-500/10 text-sky-300 border-sky-500/20",
  resolved: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
  false_positive: "bg-fuchsia-500/10 text-fuchsia-300 border-fuchsia-500/20",
};

function SevBadge({ s }: { s: string }) {
  return <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${SEV_STYLES[s] ?? SEV_STYLES.info}`}>{s}</span>;
}

function ResultBadge({ r }: { r: string }) {
  const Icon = r === "passed" ? CheckCircle2
    : r === "failed" ? XCircle
    : r === "warning" ? ShieldX : ShieldCheck;
  return (
    <span className={`inline-flex items-center gap-1 text-[10px] uppercase font-medium ${RESULT_STYLES[r] ?? "text-neutral-400"}`}>
      <Icon size={11} /> {r.replace(/_/g, " ")}
    </span>
  );
}

function FindingRow({ f, pid, onChanged }: {
  f: ConfigFinding; pid: string; onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fpReason, setFpReason] = useState("");

  const setStatus = async (status: string) => {
    setBusy(true);
    try {
      await securityConfigApi.setFindingStatus(pid, f.id, {
        status,
        ...(status === "false_positive" ? { suppression_reason: fpReason } : {}),
      });
      onChanged();
    } catch { /* ignore */ } finally { setBusy(false); }
  };

  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.02]">
      <button className="w-full text-left px-3 py-2 flex items-center gap-2.5 hover:bg-white/[0.03]"
        onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={12} className="text-neutral-600" /> : <ChevronRight size={12} className="text-neutral-600" />}
        <ResultBadge r={f.result} />
        <SevBadge s={f.severity} />
        <span className="text-[10px] font-mono text-neutral-300">{f.check_id}</span>
        {f.check_title && <span className="text-[10px] text-neutral-500 hidden md:inline">{f.check_title}</span>}
        <span className="text-[10px] text-neutral-500 flex-1 truncate">{f.detail ?? ""}</span>
        <span className="text-[9px] text-neutral-600">{f.asset_identifier ?? ""}</span>
        <span className={`text-[9px] uppercase px-1.5 py-0.5 rounded border ${STATUS_STYLES[f.status] ?? STATUS_STYLES.open}`}>{f.status.replace(/_/g, " ")}</span>
      </button>
      {open && (
        <div className="px-3 pb-3 border-t border-white/5 text-[11px] flex flex-col gap-2">
          <div className="pt-2 grid grid-cols-2 gap-x-4 text-neutral-400">
            <div>confidence: <span className="text-neutral-200">{f.confidence}</span></div>
            <div>method: <span className="text-neutral-200 font-mono">{f.method ?? "—"}</span></div>
            <div>checked: <span className="text-neutral-200">{f.checked_at?.slice(0, 19).replace("T", " ") ?? "—"}</span></div>
            <div>run: <span className="text-neutral-200 font-mono">{f.run_id?.slice(0, 8) ?? "—"}</span></div>
          </div>
          {f.evidence && Object.keys(f.evidence).length > 0 && (
            <div>
              <div className="text-neutral-500 mb-1">evidence</div>
              <pre className="text-[10px] text-neutral-400 bg-black/30 rounded p-2 overflow-auto max-h-40">{JSON.stringify(f.evidence, null, 1)}</pre>
            </div>
          )}
          {f.remediation && (
            <div>
              <div className="text-neutral-500 mb-1">remediation</div>
              <div className="text-neutral-300">{f.remediation}</div>
            </div>
          )}
          {f.status === "open" && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button className="button !px-2 !py-1 text-[10px]" disabled={busy} onClick={() => void setStatus("acknowledged")}>Acknowledge</button>
              <button className="button !px-2 !py-1 text-[10px]" disabled={busy} onClick={() => void setStatus("resolved")}>Resolve</button>
              <input className="form-input !w-56 !py-1 text-[10px]" placeholder="false-positive reason (required)"
                value={fpReason} onChange={(e) => setFpReason(e.target.value)} />
              <button className="button !px-2 !py-1 text-[10px]" disabled={busy || !fpReason.trim()}
                onClick={() => void setStatus("false_positive")}>False positive</button>
            </div>
          )}
          {f.suppression_reason && (
            <div className="text-[10px] text-neutral-500">note: {f.suppression_reason}</div>
          )}
        </div>
      )}
    </div>
  );
}

function PostureView({ pid }: { pid: string }) {
  const [items, setItems] = useState<ConfigPostureItem[]>([]);
  const [loading, setLoading] = useState(false);
  const load = useCallback(async () => {
    setLoading(true);
    try { setItems((await securityConfigApi.posture(pid)).items); }
    catch { /* ignore */ } finally { setLoading(false); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);
  if (loading && items.length === 0)
    return <div className="text-[11px] text-neutral-500 py-6 text-center"><LoaderCircle size={12} className="spin inline" /> loading posture…</div>;
  if (items.length === 0)
    return <div className="text-[11px] text-neutral-500 py-6 text-center">No assessment findings yet — run a configuration assessment.</div>;
  return (
    <div className="flex flex-col gap-2">
      {items.map((a) => (
        <div key={a.asset_id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2.5">
          <div className="flex items-center gap-2.5 text-[11px]">
            <span className="text-neutral-200 font-medium">{a.asset_identifier ?? a.asset_id.slice(0, 8)}</span>
            <span className="text-[9px] uppercase text-neutral-500">{a.asset_type}</span>
            <span className="flex-1" />
            <span className="text-[10px]"><span className="text-rose-300">{a.failed} failed</span></span>
            <span className="text-[10px]"><span className="text-amber-300">{a.warning} warn</span></span>
            <span className="text-[10px]"><span className="text-fuchsia-300">{a.unable} n/v</span></span>
            <span className="text-[10px]"><span className="text-emerald-300">{a.passed} pass</span></span>
            <span className="text-[10px]"><span className="text-neutral-500">{a.not_applicable} n/a</span></span>
          </div>
          <div className="mt-2 flex flex-wrap gap-1">
            {Object.entries(a.checks).map(([cid, c]) => (
              <span key={cid} title={`${cid}: ${c.result}`}
                className={`text-[9px] px-1.5 py-0.5 rounded border ${
                  c.result === "failed" ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
                  : c.result === "warning" ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
                  : c.result === "unable_to_verify" ? "bg-fuchsia-500/15 text-fuchsia-300 border-fuchsia-500/30"
                  : c.result === "passed" ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/20"
                  : "bg-neutral-700/20 text-neutral-500 border-neutral-600/20"}`}>
                {cid.split(".")[1] ?? cid}
              </span>
            ))}
          </div>
          {a.last_checked_at && (
            <div className="text-[9px] text-neutral-600 mt-1">last checked {a.last_checked_at.slice(0, 19).replace("T", " ")}</div>
          )}
        </div>
      ))}
    </div>
  );
}

function FindingsView({ pid }: { pid: string }) {
  const [items, setItems] = useState<ConfigFinding[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [fResult, setFResult] = useState("");
  const [fSev, setFSev] = useState("");
  const [fStatus, setFStatus] = useState("");
  const [fQ, setFQ] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await securityConfigApi.listFindings(pid, {
        result: fResult || undefined, severity: fSev || undefined,
        status: fStatus || undefined, q: fQ || undefined,
      });
      setItems(res.items); setTotal(res.total);
    } catch { /* ignore */ } finally { setLoading(false); }
  }, [pid, fResult, fSev, fStatus, fQ]);
  useEffect(() => { void load(); }, [load]);

  const doExport = async () => {
    try {
      const data = await securityConfigApi.exportFindings(pid);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `config-findings-${pid.slice(0, 8)}.json`;
      a.click(); URL.revokeObjectURL(url);
    } catch { /* ignore */ }
  };

  const RESULTS = ["passed", "failed", "warning", "not_applicable", "unable_to_verify"];
  const SEVS = ["critical", "high", "medium", "low", "info"];
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[140px]">
          <Search size={12} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-neutral-600" />
          <input className="form-input !pl-7 w-full" placeholder="check / detail…" value={fQ} onChange={(e) => setFQ(e.target.value)} />
        </div>
        <select className="form-select !w-auto" value={fResult} onChange={(e) => setFResult(e.target.value)}>
          <option value="">All results</option>
          {RESULTS.map((s) => <option key={s} value={s} className="bg-neutral-900">{s.replace(/_/g, " ")}</option>)}
        </select>
        <select className="form-select !w-auto" value={fSev} onChange={(e) => setFSev(e.target.value)}>
          <option value="">All severities</option>
          {SEVS.map((s) => <option key={s} value={s} className="bg-neutral-900">{s}</option>)}
        </select>
        <select className="form-select !w-auto" value={fStatus} onChange={(e) => setFStatus(e.target.value)}>
          <option value="">Any status</option>
          {["open", "acknowledged", "resolved", "false_positive"].map((s) =>
            <option key={s} value={s} className="bg-neutral-900">{s.replace(/_/g, " ")}</option>)}
        </select>
        <button className="button !px-2 !py-1" onClick={() => void load()} disabled={loading}>
          {loading ? <LoaderCircle size={12} className="spin" /> : <RefreshCw size={12} />}
        </button>
        <button className="button !px-2 !py-1" onClick={() => void doExport()} title="Export findings"><Download size={12} /></button>
      </div>
      <div className="text-[10px] text-neutral-500">{total} findings</div>
      {items.length === 0 && !loading && <div className="text-[11px] text-neutral-500 py-4 text-center">No findings — run a configuration assessment.</div>}
      {items.map((f) => <FindingRow key={f.id} f={f} pid={pid} onChanged={() => void load()} />)}
    </div>
  );
}

function RunsView({ pid, scopes }: { pid: string; scopes: SecurityScope[] }) {
  const [runs, setRuns] = useState<ConfigAssessmentRun[]>([]);
  const [open, setOpen] = useState(false);
  const [scopeId, setScopeId] = useState("");
  const [assets, setAssets] = useState<InventoryAsset[]>([]);
  const [selAssets, setSelAssets] = useState<Set<string>>(new Set());
  const [checks, setChecks] = useState<ConfigCheck[]>([]);
  const [selChecks, setSelChecks] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setRuns((await securityConfigApi.listAssessments(pid)).items); }
    catch { /* ignore */ }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => ["requested", "authorized", "running"].includes(r.status))) return;
    const t = setInterval(() => { void load(); }, 4000);
    return () => clearInterval(t);
  }, [runs, load]);
  useEffect(() => {
    if (!open) return;
    securityConfigApi.listChecks(pid).then((r) => setChecks(r.items)).catch(() => {});
    securityInventoryApi.list(pid, { state: "active" }).then((r) => setAssets(r.items)).catch(() => {});
  }, [open, pid]);

  const toggle = (set: Set<string>, setter: (s: Set<string>) => void, id: string) => {
    const n = new Set(set);
    if (n.has(id)) n.delete(id); else n.add(id);
    setter(n);
  };

  const submit = async () => {
    if (!scopeId) { setErr("Scope required"); return; }
    setBusy(true); setErr(null);
    try {
      await securityConfigApi.createAssessment(pid, {
        scope_id: scopeId,
        asset_ids: selAssets.size ? [...selAssets] : undefined,
        check_ids: selChecks.size ? [...selChecks] : undefined,
      });
      setOpen(false); setSelAssets(new Set()); setSelChecks(new Set());
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); }
  };

  const cancel = async (r: ConfigAssessmentRun) => {
    try { await securityConfigApi.cancelAssessment(pid, r.id); await load(); }
    catch { /* ignore */ }
  };

  const activeScopes = scopes.filter((s) => s.status === "active");
  return (
    <div className="flex flex-col gap-2">
      {open ? (
        <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
          <div className="text-neutral-300 font-medium">Run configuration assessment</div>
          <select className="form-select" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
            <option value="">Select active scope…</option>
            {activeScopes.map((s) => <option key={s.id} value={s.id} className="bg-neutral-900">{s.name}</option>)}
          </select>
          <div className="text-[10px] text-neutral-500">Assets ({assets.length} active in inventory — none selected = all in-scope assets)</div>
          <div className="max-h-36 overflow-auto rounded border border-white/5 p-2 flex flex-col gap-1">
            {assets.map((a) => (
              <label key={a.id} className="flex items-center gap-2 text-neutral-300 cursor-pointer">
                <input type="checkbox" checked={selAssets.has(a.id)}
                  onChange={() => toggle(selAssets, setSelAssets, a.id)} />
                <span className="font-mono">{a.identifier}</span>
                <span className="text-[9px] text-neutral-500">{a.asset_type}</span>
              </label>
            ))}
            {assets.length === 0 && <span className="text-neutral-600">No active inventory assets.</span>}
          </div>
          <div className="text-[10px] text-neutral-500">Checks ({checks.length} — none selected = all applicable)</div>
          <div className="max-h-36 overflow-auto rounded border border-white/5 p-2 flex flex-col gap-1">
            {checks.map((c) => (
              <label key={c.id} className="flex items-center gap-2 text-neutral-300 cursor-pointer">
                <input type="checkbox" checked={selChecks.has(c.id)}
                  onChange={() => toggle(selChecks, setSelChecks, c.id)} />
                <span className="font-mono text-[10px]">{c.id}</span>
                <span className="text-[10px] text-neutral-500">{c.title}</span>
              </label>
            ))}
          </div>
          <div className="text-[10px] text-neutral-500">Scope must permit <span className="font-mono">security_config_assessment</span>. Non-destructive checks only — GETs, DNS lookups and TLS handshakes to authorized targets.</div>
          {err && <div className="text-rose-300">{err}</div>}
          <div className="flex gap-2">
            <button className="button button-primary" onClick={() => void submit()} disabled={busy || !activeScopes.length}>
              {busy ? <LoaderCircle size={12} className="spin" /> : <Play size={12} />} Start assessment
            </button>
            <button className="button" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <button className="button self-start" onClick={() => setOpen(true)} disabled={!activeScopes.length}
          title={activeScopes.length ? "" : "No active authorization scope"}>
          <Plus size={13} /> New assessment
        </button>
      )}
      {runs.length === 0 && <div className="text-[11px] text-neutral-500 py-4 text-center">No assessments yet.</div>}
      {runs.map((r) => (
        <div key={r.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5">
          <ShieldCheck size={13} className="text-neutral-400" />
          <span className="text-xs text-neutral-200 flex-1">{r.asset_count} assets{r.check_ids ? ` · ${r.check_ids.length} checks` : " · all checks"}</span>
          <span className="text-[10px] text-neutral-500">{r.created_at?.slice(0, 19).replace("T", " ")}</span>
          <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${
            r.status === "completed" ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
            : r.status === "running" || r.status === "authorized" ? "bg-sky-500/15 text-sky-300 border-sky-500/30"
            : r.status === "partial" ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
            : r.status === "blocked" || r.status === "failed" ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
            : "bg-neutral-700/30 text-neutral-400 border-neutral-600/30"}`}>{r.status}</span>
          {["requested", "authorized", "running"].includes(r.status) && (
            <button className="button !px-2 !py-1 text-[10px]" onClick={() => void cancel(r)}><OctagonX size={11} /> Cancel</button>
          )}
          {r.stats && (
            <span className="text-[10px] text-neutral-500">
              {String((r.stats.checks_completed as number) ?? 0)}/{String((r.stats.checks_total as number) ?? 0)} checks
              {r.stats.current ? ` · ${String(r.stats.current).slice(0, 40)}` : ""}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

function ChecksView({ pid }: { pid: string }) {
  const [checks, setChecks] = useState<ConfigCheck[]>([]);
  useEffect(() => {
    securityConfigApi.listChecks(pid).then((r) => setChecks(r.items)).catch(() => {});
  }, [pid]);
  return (
    <div className="flex flex-col gap-2">
      <div className="text-[10px] text-neutral-500">{checks.length} non-destructive checks — each records method, evidence and remediation.</div>
      {checks.map((c) => (
        <div key={c.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2">
          <div className="flex items-center gap-2 text-[11px]">
            <span className="font-mono text-sky-300">{c.id}</span>
            <span className="text-neutral-200">{c.title}</span>
            <span className="flex-1" />
            <SevBadge s={c.severity} />
            <span className="text-[9px] uppercase text-neutral-500">{c.method}</span>
          </div>
          <div className="text-[10px] text-neutral-500 mt-1">{c.description}</div>
          <div className="text-[10px] text-neutral-600 mt-0.5">assets: {c.asset_types.join(", ")}</div>
        </div>
      ))}
    </div>
  );
}

export function SecurityConfigPanel({ pid, scopes }: {
  pid: string; scopes: SecurityScope[];
}) {
  const [sub, setSub] = useState<"posture" | "findings" | "runs" | "checks">("posture");
  const SUBS: [string, string][] = [
    ["posture", "Posture"], ["findings", "Findings"],
    ["runs", "Runs"], ["checks", "Checks"],
  ];
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-1 border-b border-white/5">
        {SUBS.map(([k, label]) => (
          <button key={k} onClick={() => setSub(k as typeof sub)}
            className={`px-3 py-1.5 text-[11px] border-b-2 -mb-px ${sub === k ? "border-sky-400 text-sky-200" : "border-transparent text-neutral-500 hover:text-neutral-300"}`}>
            {label}
          </button>
        ))}
      </div>
      {sub === "posture" && <PostureView pid={pid} />}
      {sub === "findings" && <FindingsView pid={pid} />}
      {sub === "runs" && <RunsView pid={pid} scopes={scopes} />}
      {sub === "checks" && <ChecksView pid={pid} />}
    </div>
  );
}
