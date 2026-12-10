import { useCallback, useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Download,
  ExternalLink,
  LoaderCircle,
  OctagonX,
  Play,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import { securityVulnApi } from "../lib/api";
import type {
  CveDetail,
  SecurityScope,
  SoftwareComponent,
  VulnFinding,
  VulnOverview,
  VulnScanRun,
} from "../lib/api";

const SEV_STYLES: Record<string, string> = {
  critical: "bg-rose-500/20 text-rose-300 border-rose-500/40",
  high: "bg-orange-500/15 text-orange-300 border-orange-500/30",
  medium: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  low: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  none: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
  unknown: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
};
const STATE_STYLES: Record<string, string> = {
  confirmed: "text-emerald-300",
  probable: "text-sky-300",
  potential: "text-amber-300",
  not_affected: "text-neutral-500",
  needs_verification: "text-fuchsia-300",
};

function SevBadge({ s }: { s: string }) {
  return <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${SEV_STYLES[s] ?? SEV_STYLES.unknown}`}>{s}</span>;
}

function FindingRow({ f, pid, onChanged }: { f: VulnFinding; pid: string; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<CveDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [supReason, setSupReason] = useState("");

  const toggle = async () => {
    if (open) { setOpen(false); return; }
    setOpen(true); setBusy(true);
    try { setDetail(await securityVulnApi.cveDetail(pid, f.cve_id)); }
    catch { /* ignore */ } finally { setBusy(false); }
  };

  const setStatus = async (status: string) => {
    try {
      await securityVulnApi.setFindingStatus(pid, f.id, {
        status,
        ...(status === "suppressed" ? { suppression_reason: supReason } : {}),
      });
      onChanged();
    } catch { /* ignore */ }
  };

  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.02]">
      <button className="w-full text-left px-3 py-2 flex items-center gap-2.5 hover:bg-white/[0.03]" onClick={() => void toggle()}>
        {open ? <ChevronDown size={12} className="text-neutral-600" /> : <ChevronRight size={12} className="text-neutral-600" />}
        <SevBadge s={f.severity} />
        <span className="text-[10px] font-mono text-neutral-400">{f.cve_id !== f.vuln_id ? `${f.vuln_id} ` : ""}{f.cve_id}</span>
        {f.cisa_kev && <span className="text-[9px] uppercase px-1.5 py-0.5 rounded border bg-rose-600/30 text-rose-200 border-rose-500/50">KEV</span>}
        <span className={`text-[10px] uppercase ${STATE_STYLES[f.state] ?? "text-neutral-400"}`}>{f.state.replace(/_/g, " ")}</span>
        <span className="text-[10px] text-neutral-500 flex-1 truncate">{f.title ?? ""}</span>
        <span className="text-[9px] text-neutral-600">{f.asset_identifier ?? ""}</span>
        <span className={`text-[9px] uppercase px-1.5 py-0.5 rounded border ${f.status === "open" ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/20" : "bg-neutral-700/30 text-neutral-400 border-neutral-600/30"}`}>{f.status}</span>
      </button>
      {open && (
        <div className="px-3 pb-3 border-t border-white/5 text-[11px] flex flex-col gap-2">
          {busy && <div className="text-neutral-500 py-1"><LoaderCircle size={12} className="spin inline" /> loading CVE detail…</div>}
          <div className="pt-2 grid grid-cols-2 gap-x-4 text-neutral-400">
            <div>confidence: <span className="text-neutral-200">{f.confidence}</span></div>
            <div>cvss: <span className="text-neutral-200">{f.cvss_score ?? "—"}</span></div>
            <div>affected: <span className="text-neutral-200 font-mono">{f.affected_version ?? "unknown"}</span></div>
            <div>source: <span className="text-neutral-200">{f.source}</span></div>
            <div>discovered: <span className="text-neutral-200">{f.discovered_at?.slice(0, 19).replace("T", " ") ?? "—"}</span></div>
            <div>component: <span className="text-neutral-200 font-mono">{f.component ? `${f.component.vendor ?? ""} ${f.component.product} ${f.component.version ?? "?"}` : "—"}</span></div>
          </div>
          {f.evidence && (
            <div>
              <div className="text-neutral-500 mb-1">evidence</div>
              <pre className="text-[10px] text-neutral-400 bg-black/30 rounded p-2 overflow-auto max-h-28">{JSON.stringify(f.evidence, null, 1)}</pre>
            </div>
          )}
          {f.remediation && f.remediation.length > 0 && (
            <div>
              <div className="text-neutral-500 mb-1">remediation</div>
              {f.remediation.slice(0, 4).map((r, i) => r.url && (
                <a key={i} href={r.url} target="_blank" rel="noreferrer"
                  className="flex items-center gap-1 text-sky-300 hover:underline text-[10px]">
                  <ExternalLink size={10} /> {r.url}
                </a>
              ))}
            </div>
          )}
          {detail?.feed && (detail.feed.nvd || detail.feed.kev) && (
            <div className="text-[10px] text-neutral-500">
              feed: nvd={detail.feed.nvd ? "cached" : "—"} kev={detail.feed.kev ? "exploited" : "—"}
              {detail.feed.errors && Object.keys(detail.feed.errors).length > 0 &&
                <span className="text-amber-400"> errors:{Object.keys(detail.feed.errors).join(",")}</span>}
            </div>
          )}
          {f.status === "open" && (
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <button className="button !px-2 !py-1 text-[10px]" onClick={() => void setStatus("resolved")}>Resolve</button>
              <button className="button !px-2 !py-1 text-[10px]" onClick={() => void setStatus("false_positive")}>False positive</button>
              <input className="form-input !w-56 !py-1 text-[10px]" placeholder="suppression reason (required)"
                value={supReason} onChange={(e) => setSupReason(e.target.value)} />
              <button className="button !px-2 !py-1 text-[10px]" disabled={!supReason.trim()}
                onClick={() => void setStatus("suppressed")}>Suppress</button>
            </div>
          )}
          {f.status !== "open" && f.suppression_reason && (
            <div className="text-[10px] text-neutral-500">suppression: {f.suppression_reason}</div>
          )}
        </div>
      )}
    </div>
  );
}

function OverviewView({ pid, onScan }: { pid: string; onScan: () => void }) {
  const [ov, setOv] = useState<VulnOverview | null>(null);
  useEffect(() => {
    securityVulnApi.overview(pid).then(setOv).catch(() => setOv(null));
  }, [pid]);
  if (!ov) return <div className="text-[11px] text-neutral-500 py-6 text-center">Loading…</div>;
  const sevColors: Record<string, string> = {
    critical: "text-rose-300", high: "text-orange-300",
    medium: "text-amber-300", low: "text-sky-300",
  };
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
        <div className="rounded-lg border border-white/5 bg-white/[0.02] p-3">
          <div className="text-[10px] text-neutral-500">Components</div>
          <div className="text-lg text-neutral-100">{ov.components.total}</div>
          <div className="text-[10px] text-neutral-500">{ov.components.with_version} with version</div>
        </div>
        <div className="rounded-lg border border-white/5 bg-white/[0.02] p-3">
          <div className="text-[10px] text-neutral-500">Findings</div>
          <div className="text-lg text-neutral-100">{ov.findings.total}</div>
          <div className="text-[10px] text-neutral-500">{ov.findings.open} open</div>
        </div>
        <div className="rounded-lg border border-white/5 bg-white/[0.02] p-3">
          <div className="text-[10px] text-neutral-500">CISA KEV</div>
          <div className="text-lg text-rose-300">{ov.findings.cisa_kev}</div>
          <div className="text-[10px] text-neutral-500">known exploited</div>
        </div>
        <button className="rounded-lg border border-sky-500/30 bg-sky-500/10 p-3 text-left hover:bg-sky-500/20" onClick={onScan}>
          <div className="text-[10px] text-sky-300">Run scan</div>
          <div className="text-[11px] text-neutral-300 mt-1">Correlate components against NVD / KEV / OSV</div>
        </button>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
        <div className="rounded-lg border border-white/5 bg-white/[0.02] p-3">
          <div className="text-[10px] text-neutral-500 mb-2">By severity</div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(ov.findings.by_severity).map(([k, v]) => (
              <span key={k} className={`text-[11px] ${sevColors[k] ?? "text-neutral-300"}`}>{k}: {v}</span>
            ))}
            {Object.keys(ov.findings.by_severity).length === 0 && <span className="text-[11px] text-neutral-600">none</span>}
          </div>
        </div>
        <div className="rounded-lg border border-white/5 bg-white/[0.02] p-3">
          <div className="text-[10px] text-neutral-500 mb-2">By state</div>
          <div className="flex flex-wrap gap-2">
            {Object.entries(ov.findings.by_state).map(([k, v]) => (
              <span key={k} className={`text-[11px] ${STATE_STYLES[k] ?? "text-neutral-300"}`}>{k.replace(/_/g, " ")}: {v}</span>
            ))}
            {Object.keys(ov.findings.by_state).length === 0 && <span className="text-[11px] text-neutral-600">none</span>}
          </div>
        </div>
      </div>
    </div>
  );
}

function FindingsView({ pid }: { pid: string }) {
  const [items, setItems] = useState<VulnFinding[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [fSev, setFSev] = useState("");
  const [fState, setFState] = useState("");
  const [fStatus, setFStatus] = useState("");
  const [fKev, setFKev] = useState("");
  const [fQ, setFQ] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await securityVulnApi.listFindings(pid, {
        severity: fSev || undefined, state: fState || undefined,
        status: fStatus || undefined,
        kev: fKev === "" ? undefined : fKev === "true",
        q: fQ || undefined,
      });
      setItems(res.items); setTotal(res.total);
    } catch { /* ignore */ } finally { setLoading(false); }
  }, [pid, fSev, fState, fStatus, fKev, fQ]);
  useEffect(() => { void load(); }, [load]);

  const doExport = async () => {
    try {
      const data = await securityVulnApi.exportFindings(pid);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `vuln-findings-${pid.slice(0, 8)}.json`;
      a.click(); URL.revokeObjectURL(url);
    } catch { /* ignore */ }
  };

  const SEVS = ["critical", "high", "medium", "low", "none", "unknown"];
  const STATES = ["confirmed", "probable", "potential", "not_affected", "needs_verification"];
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[140px]">
          <Search size={12} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-neutral-600" />
          <input className="form-input !pl-7 w-full" placeholder="CVE / title…" value={fQ} onChange={(e) => setFQ(e.target.value)} />
        </div>
        <select className="form-select !w-auto" value={fSev} onChange={(e) => setFSev(e.target.value)}>
          <option value="">All severities</option>
          {SEVS.map((s) => <option key={s} value={s} className="bg-neutral-900">{s}</option>)}
        </select>
        <select className="form-select !w-auto" value={fState} onChange={(e) => setFState(e.target.value)}>
          <option value="">All states</option>
          {STATES.map((s) => <option key={s} value={s} className="bg-neutral-900">{s.replace(/_/g, " ")}</option>)}
        </select>
        <select className="form-select !w-auto" value={fStatus} onChange={(e) => setFStatus(e.target.value)}>
          <option value="">Any status</option>
          <option value="open" className="bg-neutral-900">open</option>
          <option value="suppressed" className="bg-neutral-900">suppressed</option>
          <option value="resolved" className="bg-neutral-900">resolved</option>
          <option value="false_positive" className="bg-neutral-900">false positive</option>
        </select>
        <select className="form-select !w-auto" value={fKev} onChange={(e) => setFKev(e.target.value)}>
          <option value="">KEV any</option>
          <option value="true" className="bg-neutral-900">KEV only</option>
          <option value="false" className="bg-neutral-900">non-KEV</option>
        </select>
        <button className="button !px-2 !py-1" onClick={() => void load()} disabled={loading}>
          {loading ? <LoaderCircle size={12} className="spin" /> : <RefreshCw size={12} />}
        </button>
        <button className="button !px-2 !py-1" onClick={() => void doExport()} title="Export findings"><Download size={12} /></button>
      </div>
      <div className="text-[10px] text-neutral-500">{total} findings</div>
      {items.length === 0 && !loading && <div className="text-[11px] text-neutral-500 py-4 text-center">No findings — add software components and run a scan.</div>}
      {items.map((f) => (
        <div key={f.id}>
          <FindingRow f={f} pid={pid} onChanged={() => void load()} />
        </div>
      ))}
    </div>
  );
}

function SoftwareView({ pid }: { pid: string }) {
  const [items, setItems] = useState<SoftwareComponent[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ asset_id: "", product: "", vendor: "", component: "", version: "", ecosystem: "", version_confidence: "unknown" });
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try { setItems((await securityVulnApi.listComponents(pid)).items); }
    catch { /* ignore */ } finally { setLoading(false); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);

  const submit = async () => {
    if (!form.asset_id || !form.product) { setErr("asset_id and product required"); return; }
    try {
      await securityVulnApi.addComponent(pid, {
        asset_id: form.asset_id, product: form.product,
        vendor: form.vendor || undefined, component: form.component || undefined,
        version: form.version || undefined, ecosystem: form.ecosystem || undefined,
        version_confidence: form.version_confidence,
      });
      setOpen(false); setForm({ asset_id: "", product: "", vendor: "", component: "", version: "", ecosystem: "", version_confidence: "unknown" });
      setErr(null); await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
  };

  return (
    <div className="flex flex-col gap-2">
      {open ? (
        <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
          <div className="text-neutral-300 font-medium">Register software component</div>
          <div className="grid grid-cols-2 gap-2">
            <input className="form-input" placeholder="asset_id (from Inventory)" value={form.asset_id} onChange={(e) => setForm({ ...form, asset_id: e.target.value })} />
            <input className="form-input" placeholder="product *" value={form.product} onChange={(e) => setForm({ ...form, product: e.target.value })} />
            <input className="form-input" placeholder="vendor" value={form.vendor} onChange={(e) => setForm({ ...form, vendor: e.target.value })} />
            <input className="form-input" placeholder="component/package name" value={form.component} onChange={(e) => setForm({ ...form, component: e.target.value })} />
            <input className="form-input" placeholder="version (leave empty if unknown)" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} />
            <input className="form-input" placeholder="ecosystem (npm/pypi/go…)" value={form.ecosystem} onChange={(e) => setForm({ ...form, ecosystem: e.target.value })} />
          </div>
          <select className="form-select" value={form.version_confidence} onChange={(e) => setForm({ ...form, version_confidence: e.target.value })}>
            <option value="unknown" className="bg-neutral-900">version confidence: unknown</option>
            <option value="low" className="bg-neutral-900">low</option>
            <option value="medium" className="bg-neutral-900">medium</option>
            <option value="high" className="bg-neutral-900">high</option>
          </select>
          <div className="text-[10px] text-neutral-500">Only record a version when real evidence exists — unknown stays unknown.</div>
          {err && <div className="text-rose-300">{err}</div>}
          <div className="flex gap-2">
            <button className="button button-primary" onClick={() => void submit()}>Add</button>
            <button className="button" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <button className="button self-start" onClick={() => setOpen(true)}><Plus size={13} /> Add component</button>
      )}
      <div className="text-[10px] text-neutral-500">{items.length} components</div>
      {items.length === 0 && !loading && <div className="text-[11px] text-neutral-500 py-4 text-center">No software inventory — register components explicitly.</div>}
      {items.map((c) => (
        <div key={c.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5 text-[11px]">
          <span className="text-neutral-200 font-medium">{c.product}</span>
          {c.vendor && <span className="text-neutral-500">{c.vendor}</span>}
          {c.component && c.component !== c.product && <span className="text-neutral-500 font-mono">{c.component}</span>}
          <span className="font-mono text-sky-300">{c.version ?? "version unknown"}</span>
          <span className="text-[9px] uppercase text-neutral-500">{c.version_confidence}</span>
          {c.ecosystem && <span className="text-[9px] text-neutral-500">{c.ecosystem}</span>}
          <span className="text-[9px] text-neutral-600 flex-1 truncate">{c.asset_identifier ?? c.asset_id.slice(0, 8)} · {c.detection_source}</span>
        </div>
      ))}
    </div>
  );
}

function ScansView({ pid, scopes }: { pid: string; scopes: SecurityScope[] }) {
  const [runs, setRuns] = useState<VulnScanRun[]>([]);
  const [open, setOpen] = useState(false);
  const [scopeId, setScopeId] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setRuns((await securityVulnApi.listScans(pid)).items); }
    catch { /* ignore */ }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => ["requested", "authorized", "running"].includes(r.status))) return;
    const t = setInterval(() => { void load(); }, 4000);
    return () => clearInterval(t);
  }, [runs, load]);

  const submit = async () => {
    if (!scopeId) { setErr("Scope required"); return; }
    setBusy(true); setErr(null);
    try {
      await securityVulnApi.createScan(pid, { scope_id: scopeId });
      setOpen(false); await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); }
  };

  const cancel = async (r: VulnScanRun) => {
    try { await securityVulnApi.cancelScan(pid, r.id); await load(); }
    catch { /* ignore */ }
  };

  const activeScopes = scopes.filter((s) => s.status === "active");
  return (
    <div className="flex flex-col gap-2">
      {open ? (
        <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
          <div className="text-neutral-300 font-medium">Run vulnerability scan</div>
          <select className="form-select" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
            <option value="">Select active scope…</option>
            {activeScopes.map((s) => <option key={s.id} value={s.id} className="bg-neutral-900">{s.name}</option>)}
          </select>
          <div className="text-[10px] text-neutral-500">Scope must permit <span className="font-mono">security_vuln_scan</span>. Queries public feeds (NVD, CISA KEV, OSV) about registered software only.</div>
          {err && <div className="text-rose-300">{err}</div>}
          <div className="flex gap-2">
            <button className="button button-primary" onClick={() => void submit()} disabled={busy || !activeScopes.length}>
              {busy ? <LoaderCircle size={12} className="spin" /> : <Play size={12} />} Start scan
            </button>
            <button className="button" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <button className="button self-start" onClick={() => setOpen(true)} disabled={!activeScopes.length}
          title={activeScopes.length ? "" : "No active authorization scope"}>
          <Plus size={13} /> New scan
        </button>
      )}
      {runs.length === 0 && <div className="text-[11px] text-neutral-500 py-4 text-center">No scans yet.</div>}
      {runs.map((r) => (
        <div key={r.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5">
          <ShieldAlert size={13} className="text-neutral-400" />
          <span className="text-xs text-neutral-200 flex-1">{r.component_count} components</span>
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
              {String((r.stats.findings_created as number) ?? 0)} new · {String((r.stats.findings_updated as number) ?? 0)} upd
              {Object.keys((r.stats.feed_errors as Record<string, string>) ?? {}).length > 0 &&
                <span className="text-amber-400"> · feed errors</span>}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}

export function SecurityVulnPanel({ pid, scopes }: {
  pid: string; scopes: SecurityScope[];
}) {
  const [sub, setSub] = useState<"overview" | "findings" | "software" | "scans">("overview");
  const SUBS: [string, string][] = [
    ["overview", "Overview"], ["findings", "Findings"],
    ["software", "Software"], ["scans", "Scans"],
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
      {sub === "overview" && <OverviewView pid={pid} onScan={() => setSub("scans")} />}
      {sub === "findings" && <FindingsView pid={pid} />}
      {sub === "software" && <SoftwareView pid={pid} />}
      {sub === "scans" && <ScansView pid={pid} scopes={scopes} />}
    </div>
  );
}
