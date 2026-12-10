import { useCallback, useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Download,
  LoaderCircle,
  OctagonX,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { securityThreatApi } from "../lib/api";
import type {
  ThreatAlert,
  ThreatExposure,
  ThreatFeed,
  ThreatIndicator,
  ThreatSyncRun,
} from "../lib/api";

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
  suppressed: "bg-fuchsia-500/10 text-fuchsia-300 border-fuchsia-500/20",
  resolved: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
  false_positive: "bg-fuchsia-500/10 text-fuchsia-300 border-fuchsia-500/20",
  active: "bg-emerald-500/10 text-emerald-300 border-emerald-500/20",
  expired: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
  revoked: "bg-rose-500/10 text-rose-300 border-rose-500/20",
};
const MATCH_STYLES: Record<string, string> = {
  direct: "text-rose-300",
  contextual: "text-amber-300",
  weak: "text-neutral-400",
};

function SevBadge({ s }: { s: string }) {
  return <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${SEV_STYLES[s] ?? SEV_STYLES.info}`}>{s}</span>;
}
function StatusBadge({ s }: { s: string }) {
  return <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${STATUS_STYLES[s] ?? STATUS_STYLES.open}`}>{s.replace(/_/g, " ")}</span>;
}
function RunBadge({ s }: { s: string }) {
  return <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${
    s === "completed" ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
    : s === "running" || s === "requested" ? "bg-sky-500/15 text-sky-300 border-sky-500/30"
    : s === "partial" ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
    : s === "blocked" || s === "failed" ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
    : "bg-neutral-700/30 text-neutral-400 border-neutral-600/30"}`}>{s}</span>;
}

// ── exposure view ─────────────────────────────────────────────────────────

function ExposureView({ pid }: { pid: string }) {
  const [exp, setExp] = useState<ThreatExposure | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    try { setExp(await securityThreatApi.exposure(pid)); setErr(null); }
    catch (e) { setErr(e instanceof Error ? e.message : "load failed"); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);
  if (err) return <div className="text-[11px] text-rose-300 py-4">{err}</div>;
  if (!exp) return <div className="text-[11px] text-neutral-500 py-6 text-center"><LoaderCircle size={12} className="spin inline" /> analyzing…</div>;
  const t = exp.totals;
  const cards: [string, number | string, string][] = [
    ["Exposed assets", t.exposed_assets ?? 0, "text-sky-300"],
    ["Open vuln findings", t.open_vuln_findings ?? 0, "text-orange-300"],
    ["Open config issues", t.open_config_issues ?? 0, "text-amber-300"],
    ["Expiring certs (≤30d)", t.expiring_certificates ?? 0, "text-rose-300"],
    ["Active indicators", t.active_indicators ?? 0, "text-violet-300"],
    ["Open threat alerts", t.open_threat_alerts ?? 0, "text-emerald-300"],
  ];
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-3 md:grid-cols-6 gap-2">
        {cards.map(([label, val, cls]) => (
          <div key={label} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2">
            <div className={`text-lg font-semibold ${cls}`}>{val}</div>
            <div className="text-[9px] uppercase text-neutral-500">{label}</div>
          </div>
        ))}
      </div>
      {exp.expiring_certificates.length > 0 && (
        <div className="rounded-lg border border-rose-500/20 bg-rose-500/[0.04] px-3 py-2">
          <div className="text-[10px] uppercase text-rose-300 font-medium mb-1">Certificates expiring soon</div>
          {exp.expiring_certificates.slice(0, 8).map((c, i) => (
            <div key={i} className="text-[10px] text-neutral-400 font-mono">
              {c.days_until_expiry}d — {c.detail ?? c.check_id}
            </div>
          ))}
        </div>
      )}
      <div className="text-[10px] uppercase text-neutral-500">Per-asset exposure (worst first)</div>
      {exp.asset_exposure.length === 0 && <div className="text-[11px] text-neutral-500">No exposed assets with findings.</div>}
      {exp.asset_exposure.slice(0, 25).map((r) => (
        <div key={r.asset_id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5 text-[11px]">
          <span className="font-mono text-neutral-200 flex-1 truncate">{r.identifier}</span>
          <span className="text-[9px] text-neutral-600">{r.asset_type}</span>
          <SevBadge s={r.worst_vuln_severity} />
          <span className="text-[10px] text-neutral-500">{r.vuln_findings} vulns</span>
          <span className="text-[10px] text-neutral-500">{r.open_config_issues} cfg</span>
          {r.min_cert_days != null && <span className="text-[10px] text-rose-300">cert {r.min_cert_days}d</span>}
          <span className="text-[10px] text-neutral-500">{r.open_threat_alerts} alerts</span>
        </div>
      ))}
      <div className="text-[10px] text-neutral-600">
        indicators by type: {Object.entries(exp.indicators_by_type).map(([k, v]) => `${k}:${v}`).join("  ") || "—"} ·
        alerts: direct {exp.alerts_by_match_type.direct ?? 0} /
        contextual {exp.alerts_by_match_type.contextual ?? 0} /
        weak {exp.alerts_by_match_type.weak ?? 0}
      </div>
    </div>
  );
}

// ── alerts view ───────────────────────────────────────────────────────────

function AlertRow({ a, pid, onChanged }: {
  a: ThreatAlert; pid: string; onChanged: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  const [showFp, setShowFp] = useState(false);

  const setStatus = async (status: string) => {
    setBusy(true);
    try {
      await securityThreatApi.setAlertStatus(pid, a.id, {
        status,
        ...(status === "suppressed" || status === "false_positive"
          ? { suppression_reason: reason } : {}),
      });
      setShowFp(false); setReason("");
      onChanged();
    } catch { /* ignore */ } finally { setBusy(false); }
  };

  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.02]">
      <button className="w-full text-left px-3 py-2 flex items-center gap-2.5 hover:bg-white/[0.03]"
        onClick={() => setOpen(!open)}>
        {open ? <ChevronDown size={12} className="text-neutral-600" /> : <ChevronRight size={12} className="text-neutral-600" />}
        <SevBadge s={a.severity} />
        <span className={`text-[10px] font-mono ${MATCH_STYLES[a.match_type] ?? "text-neutral-400"}`}>{a.match_type}</span>
        <span className="text-[11px] text-neutral-200 flex-1 truncate">{a.title}</span>
        <span className="text-[9px] text-neutral-600">{a.asset_identifier ?? "—"}</span>
        <span className="text-[9px] text-neutral-600">{a.source}</span>
        <StatusBadge s={a.status} />
      </button>
      {open && (
        <div className="px-3 pb-3 border-t border-white/5 text-[11px] flex flex-col gap-2">
          <div className="pt-2 text-neutral-400">{a.detail}</div>
          <div className="grid grid-cols-2 gap-x-4 text-neutral-400">
            <div>confidence: <span className="text-neutral-200">{a.confidence}</span></div>
            <div>match: <span className="text-neutral-200">{a.match_type}</span></div>
            <div>created: <span className="text-neutral-200">{a.created_at?.slice(0, 19).replace("T", " ") ?? "—"}</span></div>
            <div>indicator: <span className="text-neutral-200 font-mono">{a.indicator ? `${a.indicator.indicator_type}:${a.indicator.value}` : "—"}</span></div>
          </div>
          {a.evidence && (
            <pre className="text-[9px] text-neutral-500 bg-black/30 rounded p-2 overflow-auto max-h-32">
              {JSON.stringify(a.evidence, null, 1)}
            </pre>
          )}
          {a.suppression_reason && <div className="text-[10px] text-fuchsia-300">suppressed: {a.suppression_reason}</div>}
          {showFp && (
            <input className="form-input" placeholder="suppression reason (required)"
              value={reason} onChange={(e) => setReason(e.target.value)} />
          )}
          <div className="flex gap-2">
            {a.status === "open" && (
              <button className="button !px-2 !py-1 text-[10px]" disabled={busy}
                onClick={() => void setStatus("acknowledged")}>Acknowledge</button>
            )}
            {["open", "acknowledged"].includes(a.status) && !showFp && (
              <button className="button !px-2 !py-1 text-[10px]" onClick={() => setShowFp(true)}>Suppress…</button>
            )}
            {showFp && (
              <>
                <button className="button !px-2 !py-1 text-[10px]" disabled={busy || !reason.trim()}
                  onClick={() => void setStatus("suppressed")}>Confirm suppress</button>
                <button className="button !px-2 !py-1 text-[10px]" disabled={busy || !reason.trim()}
                  onClick={() => void setStatus("false_positive")}>False positive</button>
                <button className="button !px-2 !py-1 text-[10px]" onClick={() => setShowFp(false)}>Cancel</button>
              </>
            )}
            {["open", "acknowledged", "suppressed"].includes(a.status) && (
              <button className="button !px-2 !py-1 text-[10px]" disabled={busy}
                onClick={() => void setStatus("resolved")}>Resolve</button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function AlertsView({ pid }: { pid: string }) {
  const [items, setItems] = useState<ThreatAlert[]>([]);
  const [total, setTotal] = useState(0);
  const [status, setStatus] = useState("");
  const [match, setMatch] = useState("");
  const [sev, setSev] = useState("");
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await securityThreatApi.listAlerts(pid, {
        status: status || undefined, matchType: match || undefined,
        severity: sev || undefined, q: q || undefined,
      });
      setItems(res.items); setTotal(res.total);
    } catch { /* ignore */ } finally { setLoading(false); }
  }, [pid, status, match, sev, q]);
  useEffect(() => { void load(); }, [load]);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2 items-center">
        <div className="relative flex-1 min-w-40">
          <Search size={11} className="absolute left-2 top-1/2 -translate-y-1/2 text-neutral-600" />
          <input className="form-input !pl-7 w-full" placeholder="Search alerts…"
            value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {([["", "All"], ["open", "Open"], ["acknowledged", "Ack"],
           ["suppressed", "Suppressed"], ["resolved", "Resolved"],
           ["false_positive", "False pos"]] as const).map(([v, l]) => (
          <button key={v} onClick={() => setStatus(v)}
            className={`px-2 py-1 text-[10px] rounded border ${status === v ? "border-sky-500/40 text-sky-300 bg-sky-500/10" : "border-white/10 text-neutral-500"}`}>{l}</button>
        ))}
        <select className="form-select !w-auto" value={match} onChange={(e) => setMatch(e.target.value)}>
          <option value="">all matches</option>
          <option value="direct">direct</option>
          <option value="contextual">contextual</option>
          <option value="weak">weak</option>
        </select>
        <select className="form-select !w-auto" value={sev} onChange={(e) => setSev(e.target.value)}>
          <option value="">all severities</option>
          {["critical", "high", "medium", "low", "info"].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <button className="button !px-2 !py-1" onClick={() => void load()} disabled={loading}>
          {loading ? <LoaderCircle size={12} className="spin" /> : <RefreshCw size={12} />}
        </button>
        <span className="text-[10px] text-neutral-500">{total} alerts</span>
      </div>
      {items.length === 0 && !loading && <div className="text-[11px] text-neutral-500 py-4 text-center">No alerts — run a threat sync.</div>}
      {items.map((a) => <AlertRow key={a.id} a={a} pid={pid} onChanged={() => void load()} />)}
    </div>
  );
}

// ── indicators view ───────────────────────────────────────────────────────

function IndicatorsView({ pid }: { pid: string }) {
  const [items, setItems] = useState<ThreatIndicator[]>([]);
  const [total, setTotal] = useState(0);
  const [type, setType] = useState("");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");

  const load = useCallback(async () => {
    try {
      const res = await securityThreatApi.listIndicators(pid, {
        type: type || undefined, source: source || undefined,
        status: status || undefined, q: q || undefined,
      });
      setItems(res.items); setTotal(res.total);
    } catch { /* ignore */ }
  }, [pid, type, source, status, q]);
  useEffect(() => { void load(); }, [load]);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2 items-center">
        <div className="relative flex-1 min-w-40">
          <Search size={11} className="absolute left-2 top-1/2 -translate-y-1/2 text-neutral-600" />
          <input className="form-input !pl-7 w-full" placeholder="Search indicators…"
            value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select className="form-select !w-auto" value={type} onChange={(e) => setType(e.target.value)}>
          <option value="">all types</option>
          {["ip", "domain", "url", "hash", "cve", "other"].map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
        <select className="form-select !w-auto" value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">all sources</option>
          {["cisa_kev", "urlhaus", "feodo"].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select className="form-select !w-auto" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">all states</option>
          {["active", "expired", "revoked"].map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <span className="text-[10px] text-neutral-500">{total} indicators</span>
      </div>
      <div className="rounded-lg border border-white/5 overflow-hidden">
        <table className="w-full text-[10px]">
          <thead className="bg-white/[0.03] text-neutral-500 uppercase">
            <tr>
              <th className="text-left px-3 py-1.5">Type</th>
              <th className="text-left px-3 py-1.5">Value</th>
              <th className="text-left px-3 py-1.5">Source</th>
              <th className="text-left px-3 py-1.5">Conf</th>
              <th className="text-left px-3 py-1.5">Published</th>
              <th className="text-left px-3 py-1.5">Last seen</th>
              <th className="text-left px-3 py-1.5">State</th>
            </tr>
          </thead>
          <tbody>
            {items.map((i) => (
              <tr key={i.id} className="border-t border-white/5 hover:bg-white/[0.02]">
                <td className="px-3 py-1.5 text-sky-300 font-mono">{i.indicator_type}</td>
                <td className="px-3 py-1.5 font-mono text-neutral-200 max-w-64 truncate" title={i.value}>{i.value}</td>
                <td className="px-3 py-1.5 text-neutral-400">{i.source}</td>
                <td className="px-3 py-1.5 text-neutral-400">{i.confidence}</td>
                <td className="px-3 py-1.5 text-neutral-500">{i.published_at?.slice(0, 10) ?? "—"}</td>
                <td className="px-3 py-1.5 text-neutral-500">{i.last_seen_at?.slice(0, 10) ?? "—"}</td>
                <td className="px-3 py-1.5"><StatusBadge s={i.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        {items.length === 0 && <div className="text-[11px] text-neutral-500 py-4 text-center">No indicators ingested yet.</div>}
      </div>
    </div>
  );
}

// ── syncs / feeds view ────────────────────────────────────────────────────

function SyncsView({ pid }: { pid: string }) {
  const [feeds, setFeeds] = useState<ThreatFeed[]>([]);
  const [runs, setRuns] = useState<ThreatSyncRun[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [f, r] = await Promise.all([
        securityThreatApi.listFeeds(pid),
        securityThreatApi.listSyncs(pid),
      ]);
      setFeeds(f.items); setRuns(r.items); setErr(null);
    } catch (e) { setErr(e instanceof Error ? e.message : "load failed"); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => ["requested", "running"].includes(r.status))) return;
    const t = setInterval(() => void load(), 4000);
    return () => clearInterval(t);
  }, [runs, load]);

  const startSync = async () => {
    setBusy(true); setErr(null);
    try {
      await securityThreatApi.createSync(pid, {});
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "sync failed"); }
    finally { setBusy(false); }
  };
  const cancel = async (r: ThreatSyncRun) => {
    try { await securityThreatApi.cancelSync(pid, r.id); await load(); }
    catch { /* ignore */ }
  };
  const doExport = async () => {
    try {
      const data = await securityThreatApi.exportData(pid);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `threat-intel-${pid.slice(0, 8)}.json`;
      a.click(); URL.revokeObjectURL(url);
    } catch { /* ignore */ }
  };

  return (
    <div className="flex flex-col gap-3">
      {err && <div className="text-[11px] text-rose-300">{err}</div>}
      <div className="flex items-center gap-2">
        <button className="button button-primary" onClick={() => void startSync()} disabled={busy}>
          {busy ? <LoaderCircle size={12} className="spin" /> : <Play size={12} />} Sync threat feeds
        </button>
        <button className="button !px-2 !py-1" onClick={() => void doExport()} title="Export indicators + alerts"><Download size={12} /></button>
        <span className="text-[10px] text-neutral-500">Public feeds only — CISA KEV, URLhaus, Feodo. No target contact.</span>
      </div>
      <div className="text-[10px] uppercase text-neutral-500">Feeds</div>
      {feeds.map((f) => (
        <div key={f.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2">
          <div className="flex items-center gap-2 text-[11px]">
            <ShieldCheck size={12} className="text-neutral-400" />
            <span className="text-neutral-200 font-medium">{f.title}</span>
            <span className="font-mono text-[10px] text-sky-300">{f.id}</span>
            <span className="flex-1" />
            <span className="text-[10px] text-neutral-500">{f.indicator_count ?? 0} indicators</span>
            {f.last_error
              ? <span className="text-[9px] text-rose-300" title={f.last_error}>last error</span>
              : f.last_ok && <span className="text-[9px] text-emerald-300">ok {f.last_ok.slice(0, 10)}</span>}
          </div>
          <div className="text-[10px] text-neutral-500 mt-1">{f.description}</div>
          <div className="text-[9px] text-neutral-600 mt-0.5">types: {f.indicator_types.join(", ")} · cache {Math.round(f.cache_ttl_seconds / 3600)}h</div>
        </div>
      ))}
      <div className="text-[10px] uppercase text-neutral-500 mt-2">Sync history</div>
      {runs.length === 0 && <div className="text-[11px] text-neutral-500 py-2">No syncs yet.</div>}
      {runs.map((r) => (
        <div key={r.id} className="rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 flex items-center gap-2.5">
          <ShieldAlert size={13} className="text-neutral-400" />
          <span className="text-xs text-neutral-200 flex-1">
            {(r.feeds as string[] | null)?.join(", ") ?? "all feeds"}
          </span>
          <span className="text-[10px] text-neutral-500">{r.created_at?.slice(0, 19).replace("T", " ")}</span>
          <RunBadge s={r.status} />
          {r.stats && (
            <span className="text-[10px] text-neutral-500">
              {String((r.stats.indicators_new as number) ?? 0)} new / {String((r.stats.alerts_new as number) ?? 0)} alerts
              {r.stats.current ? ` · ${String(r.stats.current)}` : ""}
            </span>
          )}
          {["requested", "running"].includes(r.status) && (
            <button className="button !px-2 !py-1 text-[10px]" onClick={() => void cancel(r)}><OctagonX size={11} /> Cancel</button>
          )}
        </div>
      ))}
    </div>
  );
}

export function SecurityThreatPanel({ pid }: { pid: string }) {
  const [sub, setSub] = useState<"exposure" | "alerts" | "indicators" | "syncs">("exposure");
  const SUBS: [string, string][] = [
    ["exposure", "Exposure"], ["alerts", "Alerts"],
    ["indicators", "Indicators"], ["syncs", "Feeds & Syncs"],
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
      {sub === "exposure" && <ExposureView pid={pid} />}
      {sub === "alerts" && <AlertsView pid={pid} />}
      {sub === "indicators" && <IndicatorsView pid={pid} />}
      {sub === "syncs" && <SyncsView pid={pid} />}
    </div>
  );
}
