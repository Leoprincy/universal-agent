import { useCallback, useEffect, useState } from "react";
import {
  securityRiskApi,
  type RiskEvent,
  type RiskItem,
  type RiskOverview,
  type RiskSyncRun,
} from "../lib/api";

const BAND_STYLE: Record<string, string> = {
  critical: "text-red-300 border-red-500/40 bg-red-500/10",
  high: "text-orange-300 border-orange-500/40 bg-orange-500/10",
  medium: "text-amber-300 border-amber-500/40 bg-amber-500/10",
  low: "text-sky-300 border-sky-500/40 bg-sky-500/10",
  info: "text-neutral-400 border-neutral-600 bg-neutral-800/40",
};
const STATUS_STYLE: Record<string, string> = {
  open: "text-sky-300", accepted: "text-violet-300",
  in_progress: "text-amber-300", resolved: "text-emerald-300",
  risk_accepted: "text-fuchsia-300", false_positive: "text-neutral-400",
  reopened: "text-orange-300",
};

function Band({ v }: { v: string }) {
  return <span className={`px-1.5 py-0.5 text-[9px] font-semibold uppercase border rounded ${BAND_STYLE[v] ?? BAND_STYLE.info}`}>{v}</span>;
}
function Sev({ v }: { v: string }) {
  return <span className="text-[10px] text-neutral-400">{v}</span>;
}

// ── overview ──────────────────────────────────────────────────────────────

function OverviewView({ pid, onSync }: { pid: string; onSync: () => void }) {
  const [ov, setOv] = useState<RiskOverview | null>(null);
  const [runs, setRuns] = useState<RiskSyncRun[]>([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [o, r] = await Promise.all([
        securityRiskApi.overview(pid), securityRiskApi.listSyncs(pid)]);
      setOv(o); setRuns(r.items.slice(0, 5)); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);

  const sync = async () => {
    setBusy(true);
    try { await securityRiskApi.createSync(pid); onSync(); await load(); }
    catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  if (err) return <div className="text-[11px] text-red-400 py-4">{err}</div>;
  if (!ov) return <div className="text-[11px] text-neutral-500 py-4">Loading…</div>;
  const cards = [
    ["Open items", ov.open_items], ["Critical", ov.by_band.critical ?? 0],
    ["High", ov.by_band.high ?? 0], ["Medium", ov.by_band.medium ?? 0],
    ["Low", ov.by_band.low ?? 0], ["Info", ov.by_band.info ?? 0],
  ] as const;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <button onClick={() => void sync()} disabled={busy}
          className="px-3 py-1.5 text-[11px] bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white rounded">
          {busy ? "Syncing…" : "Re-score all findings"}
        </button>
        <span className="text-[10px] text-neutral-500">
          scoring {ov.score_version} · recomputes from open vuln/config/threat findings
        </span>
      </div>
      <div className="grid grid-cols-3 md:grid-cols-6 gap-2">
        {cards.map(([k, v]) => (
          <div key={k} className="border border-neutral-800 rounded p-2">
            <div className="text-[9px] uppercase text-neutral-500">{k}</div>
            <div className="text-lg font-semibold text-white">{v}</div>
          </div>))}
      </div>
      <div className="text-[10px] uppercase text-neutral-500">Top risk items</div>
      <table className="w-full text-[10px]">
        <tbody>
          {ov.top_items.map((i) => (
            <tr key={i.id} className="border-b border-neutral-800/60">
              <td className="py-1 pr-2"><Band v={i.band} /></td>
              <td className="py-1 pr-2 text-neutral-300">{i.title}</td>
              <td className="py-1 pr-2 text-neutral-500">{i.source_type}</td>
              <td className="py-1 text-right font-mono text-neutral-300">{i.score}</td>
            </tr>))}
          {ov.top_items.length === 0 &&
            <tr><td className="py-3 text-neutral-600">No open items — run a sync.</td></tr>}
        </tbody>
      </table>
      <div className="text-[10px] uppercase text-neutral-500">Recent syncs</div>
      {runs.map((r) => (
        <div key={r.id} className="flex gap-3 text-[10px] text-neutral-400 border-b border-neutral-800/40 py-1">
          <span>{r.created_at?.slice(0, 19).replace("T", " ")}</span>
          <span className="uppercase">{r.status}</span>
          <span>{JSON.stringify(r.stats ?? {}).slice(0, 120)}</span>
        </div>))}
    </div>
  );
}

// ── queue ─────────────────────────────────────────────────────────────────

const TRANSITIONS: Record<string, { label: string; status?: string; needsReason?: boolean }[]> = {
  open: [{ label: "Accept", status: "accepted" }, { label: "In progress", status: "in_progress" },
         { label: "Resolve", status: "resolved" }, { label: "Risk accept", status: "risk_accepted", needsReason: true },
         { label: "False positive", status: "false_positive", needsReason: true }],
  accepted: [{ label: "In progress", status: "in_progress" }, { label: "Resolve", status: "resolved" },
             { label: "Risk accept", status: "risk_accepted", needsReason: true },
             { label: "False positive", status: "false_positive", needsReason: true }],
  in_progress: [{ label: "Resolve", status: "resolved" }, { label: "Risk accept", status: "risk_accepted", needsReason: true },
                { label: "Back to open", status: "open" }],
  reopened: [{ label: "Accept", status: "accepted" }, { label: "In progress", status: "in_progress" },
             { label: "Resolve", status: "resolved" }, { label: "Risk accept", status: "risk_accepted", needsReason: true }],
  resolved: [{ label: "Reopen", status: "reopened", needsReason: true }],
  risk_accepted: [{ label: "Reopen", status: "reopened", needsReason: true }, { label: "In progress", status: "in_progress" }],
  false_positive: [{ label: "Reopen", status: "reopened", needsReason: true }],
};

function ItemDetail({ pid, item, onChanged }: { pid: string; item: RiskItem; onChanged: () => void }) {
  const [full, setFull] = useState<RiskItem | null>(null);
  const [reason, setReason] = useState("");
  const [ref, setRef] = useState("");
  const [impact, setImpact] = useState(item.business_impact ?? "");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    securityRiskApi.getItem(pid, item.id).then(setFull).catch(() => setFull(item));
  }, [pid, item]);

  const act = async (status?: string) => {
    setErr(null);
    try {
      await securityRiskApi.updateItem(pid, item.id, {
        status, status_reason: reason || undefined,
        resolution_ref: ref || undefined,
        business_impact: impact || undefined,
      });
      setReason(""); setRef(""); onChanged();
      const f = await securityRiskApi.getItem(pid, item.id); setFull(f);
    } catch (e) { setErr(String(e)); }
  };

  const f = full?.factors;
  const rec = full?.recommendation;
  return (
    <div className="mt-2 border border-neutral-800 rounded p-3 bg-neutral-900/40 flex flex-col gap-2 text-[11px]">
      {err && <div className="text-red-400">{err}</div>}
      <div className="grid md:grid-cols-2 gap-3">
        <div>
          <div className="text-[9px] uppercase text-neutral-500 mb-1">Score factors ({full?.score_version})</div>
          {f && (
            <table className="w-full text-[10px]">
              <tbody>
                {([["severity", f.severity?.points, f.severity?.value],
                   ["exploitability", f.exploitability?.points, (f.exploitability?.evidence ?? []).join(", ")],
                   ["exposure", f.exposure?.points, f.exposure?.exposed === null ? "unknown" : f.exposure?.exposed ? "exposed" : "not exposed"],
                   ["importance", f.importance?.points, f.importance?.business_impact ?? "not provided"],
                   ["age", f.age?.points, ""],
                   ["confidence ×", null, `${f.confidence_factor} (${f.confidence})`],
                   ["subtotal", f.subtotal, ""]] as const).map(([k, pts, note]) => (
                  <tr key={k as string} className="border-b border-neutral-800/50">
                    <td className="py-0.5 text-neutral-400 w-28">{k}</td>
                    <td className="py-0.5 font-mono text-neutral-200 w-14">{pts ?? ""}</td>
                    <td className="py-0.5 text-neutral-500">{note}</td>
                  </tr>))}
              </tbody>
            </table>)}
          {!!f?.missing?.length && (
            <div className="text-[10px] text-neutral-500 mt-1">missing: {f.missing.join(", ")}</div>)}
        </div>
        <div>
          <div className="text-[9px] uppercase text-neutral-500 mb-1">Recommendation</div>
          {rec ? (
            <div className="flex flex-col gap-1">
              <div><span className="text-neutral-500">Fix: </span>{rec.fix}</div>
              <div><span className="text-neutral-500">Why: </span>{rec.reason}</div>
              {rec.vendor_ref && <div><span className="text-neutral-500">Ref: </span><span className="text-sky-300 break-all">{rec.vendor_ref}</span></div>}
              {rec.effort && <div><span className="text-neutral-500">Effort: </span>{rec.effort}</div>}
              {rec.validation && <div><span className="text-neutral-500">Validate: </span>{rec.validation}</div>}
            </div>) : <div className="text-neutral-600">—</div>}
          <div className="text-[9px] uppercase text-neutral-500 mt-2 mb-1">Triage</div>
          <div className="flex flex-wrap gap-1 items-center">
            {(TRANSITIONS[full?.status ?? item.status] ?? []).map((t) => (
              <button key={t.label}
                onClick={() => { if (t.needsReason && !reason.trim()) { setErr("reason required"); return; } void act(t.status); }}
                className="px-2 py-1 text-[10px] border border-neutral-700 hover:border-sky-500 rounded text-neutral-300">
                {t.label}
              </button>))}
            <input value={reason} onChange={(e) => setReason(e.target.value)}
              placeholder="reason" className="px-2 py-1 text-[10px] bg-neutral-950 border border-neutral-800 rounded w-40" />
            <input value={ref} onChange={(e) => setRef(e.target.value)}
              placeholder="resolution ref" className="px-2 py-1 text-[10px] bg-neutral-950 border border-neutral-800 rounded w-32" />
            <select value={impact} onChange={(e) => setImpact(e.target.value)}
              className="px-1 py-1 text-[10px] bg-neutral-950 border border-neutral-800 rounded">
              <option value="">impact</option>
              {["low", "medium", "high", "critical"].map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
            <button onClick={() => void act(undefined)}
              className="px-2 py-1 text-[10px] border border-neutral-700 rounded text-neutral-400">save</button>
          </div>
          {item.status_reason && <div className="text-[10px] text-neutral-500">reason: {item.status_reason}</div>}
        </div>
      </div>
      {!!full?.history?.length && (
        <div>
          <div className="text-[9px] uppercase text-neutral-500 mb-1">History</div>
          {full.history.map((h: RiskEvent) => (
            <div key={h.id} className="text-[10px] text-neutral-400 border-b border-neutral-800/40 py-0.5">
              {h.created_at?.slice(0, 19).replace("T", " ")} · {h.actor} · {h.from_status ?? "∅"} → {h.to_status}
              {h.reason ? ` · ${h.reason}` : ""}
            </div>))}
        </div>)}
    </div>
  );
}

function QueueView({ pid }: { pid: string }) {
  const [items, setItems] = useState<RiskItem[]>([]);
  const [total, setTotal] = useState(0);
  const [status, setStatus] = useState("");
  const [band, setBand] = useState("");
  const [src, setSrc] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await securityRiskApi.listItems(pid, {
        status: status || undefined, band: band || undefined,
        sourceType: src || undefined, q: q || undefined, limit: 300,
      });
      setItems(r.items); setTotal(r.total); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [pid, status, band, src, q]);
  useEffect(() => { void load(); }, [load]);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2 text-[10px]">
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="bg-neutral-950 border border-neutral-800 rounded px-1 py-1">
          <option value="">all statuses</option>
          {["open", "accepted", "in_progress", "resolved", "risk_accepted", "false_positive", "reopened"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select value={band} onChange={(e) => setBand(e.target.value)} className="bg-neutral-950 border border-neutral-800 rounded px-1 py-1">
          <option value="">all bands</option>
          {["critical", "high", "medium", "low", "info"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <select value={src} onChange={(e) => setSrc(e.target.value)} className="bg-neutral-950 border border-neutral-800 rounded px-1 py-1">
          <option value="">all sources</option>
          {["vuln_finding", "config_finding", "threat_alert"].map((s) => <option key={s}>{s}</option>)}
        </select>
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="search"
          className="px-2 py-1 bg-neutral-950 border border-neutral-800 rounded w-48" />
        <span className="text-neutral-500 self-center">{total} items</span>
      </div>
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      {items.map((i) => (
        <div key={i.id} className="border border-neutral-800 rounded">
          <button className="w-full text-left px-3 py-2 flex items-center gap-3"
            onClick={() => setOpen(open === i.id ? null : i.id)}>
            <Band v={i.band} />
            <span className="font-mono text-neutral-300 w-10">{i.score}</span>
            <Sev v={i.severity} />
            <span className="flex-1 text-neutral-200 truncate">{i.title}</span>
            <span className="text-neutral-500 text-[10px]">{i.asset?.identifier ?? "—"}</span>
            <span className={`text-[10px] ${STATUS_STYLE[i.status] ?? ""}`}>{i.status}</span>
          </button>
          {open === i.id && <ItemDetail pid={pid} item={i} onChanged={() => void load()} />}
        </div>))}
      {items.length === 0 && <div className="text-[11px] text-neutral-600 py-6 text-center">No risk items — run “Re-score all findings”.</div>}
    </div>
  );
}

// ── assets / register / history ───────────────────────────────────────────

function AssetsView({ pid }: { pid: string }) {
  const [rows, setRows] = useState<NonNullable<RiskOverview["asset_risk"]>>([]);
  useEffect(() => {
    securityRiskApi.assetRisk(pid).then((r) => setRows(r.items)).catch(() => {});
  }, [pid]);
  return (
    <table className="w-full text-[10px]">
      <thead><tr className="text-neutral-500 text-left">
        <th className="py-1">Asset</th><th>Type</th><th>Open</th><th>Max score</th><th>Worst</th>
      </tr></thead>
      <tbody>
        {rows.map((r, idx) => (
          <tr key={r.asset_id ?? idx} className="border-b border-neutral-800/50">
            <td className="py-1 text-neutral-200">{r.asset ?? "(unassigned)"}</td>
            <td className="text-neutral-500">{r.asset_type ?? "—"}</td>
            <td className="font-mono">{r.open_items}</td>
            <td className="font-mono">{r.max_score}</td>
            <td><Band v={r.worst_band} /></td>
          </tr>))}
        {rows.length === 0 && <tr><td colSpan={5} className="py-4 text-neutral-600 text-center">No open items.</td></tr>}
      </tbody>
    </table>);
}

function RegisterView({ pid }: { pid: string }) {
  const [items, setItems] = useState<RiskItem[]>([]);
  useEffect(() => {
    securityRiskApi.register(pid).then((r) => setItems(r.items)).catch(() => {});
  }, [pid]);
  return (
    <div className="flex flex-col gap-1">
      {items.map((i) => (
        <div key={i.id} className="border border-fuchsia-900/40 rounded px-3 py-2 text-[11px] flex gap-3">
          <Band v={i.band} />
          <div className="flex-1">
            <div className="text-neutral-200">{i.title}</div>
            <div className="text-neutral-500">accepted by {i.status_changed_by} · {i.status_changed_at?.slice(0, 10)} · ref {i.resolution_ref ?? "—"}</div>
            <div className="text-neutral-400">{i.status_reason}</div>
          </div>
        </div>))}
      {items.length === 0 && <div className="text-[11px] text-neutral-600 py-4 text-center">No accepted risks.</div>}
    </div>);
}

function HistoryView({ pid }: { pid: string }) {
  const [evs, setEvs] = useState<RiskEvent[]>([]);
  useEffect(() => {
    securityRiskApi.history(pid).then((r) => setEvs(r.items.slice(0, 200))).catch(() => {});
  }, [pid]);
  return (
    <table className="w-full text-[10px]">
      <tbody>
        {evs.map((e) => (
          <tr key={e.id} className="border-b border-neutral-800/50">
            <td className="py-1 text-neutral-500 w-36">{e.created_at?.slice(0, 19).replace("T", " ")}</td>
            <td className="py-1 text-neutral-300 w-28">{e.actor}</td>
            <td className="py-1 text-neutral-400">{e.from_status ?? "∅"} → {e.to_status}</td>
            <td className="py-1 text-neutral-500">{e.reason ?? ""}</td>
          </tr>))}
        {evs.length === 0 && <tr><td className="py-4 text-neutral-600 text-center">No history.</td></tr>}
      </tbody>
    </table>);
}

// ── panel ─────────────────────────────────────────────────────────────────

export function SecurityRiskPanel({ pid }: { pid: string }) {
  const [sub, setSub] = useState<"overview" | "queue" | "assets" | "register" | "history">("overview");
  const [tick, setTick] = useState(0);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-1 border-b border-neutral-800">
        {([["overview", "Overview"], ["queue", "Remediation Queue"],
           ["assets", "Asset Risk"], ["register", "Accepted Risks"],
           ["history", "History"]] as const).map(([k, label]) => (
          <button key={k} onClick={() => setSub(k)}
            className={`px-3 py-1.5 text-[11px] border-b-2 -mb-px ${sub === k ? "border-sky-400 text-sky-200" : "border-transparent text-neutral-500 hover:text-neutral-300"}`}>
            {label}
          </button>))}
      </div>
      {sub === "overview" && <OverviewView pid={pid} onSync={() => setTick((t) => t + 1)} />}
      {sub === "queue" && <QueueView key={tick} pid={pid} />}
      {sub === "assets" && <AssetsView pid={pid} />}
      {sub === "register" && <RegisterView pid={pid} />}
      {sub === "history" && <HistoryView pid={pid} />}
    </div>
  );
}
