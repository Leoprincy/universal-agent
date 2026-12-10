import { useCallback, useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Download,
  LoaderCircle,
  OctagonX,
  Play,
  Plus,
  RefreshCw,
  Search,
  Share2,
} from "lucide-react";
import { securityInventoryApi } from "../lib/api";
import type {
  AssetDetail,
  DiscoveryRun,
  InventoryAsset,
  InventoryGraph,
  SecurityScope,
} from "../lib/api";

const TYPE_STYLES: Record<string, string> = {
  domain: "text-sky-300", subdomain: "text-sky-300",
  hostname: "text-sky-300", ip: "text-violet-300",
  ip_range: "text-violet-300", url: "text-emerald-300",
  service: "text-amber-300", certificate: "text-amber-300",
  technology: "text-fuchsia-300", cloud_endpoint: "text-cyan-300",
  api: "text-orange-300",
};

function stateBadge(a: InventoryAsset) {
  if (a.state === "inactive") return <span className="text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border bg-neutral-700/30 text-neutral-400 border-neutral-600/30">inactive</span>;
  if (a.verification_state === "verified") return <span className="text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border bg-emerald-500/15 text-emerald-300 border-emerald-500/30">verified</span>;
  if (a.verification_state === "invalid") return <span className="text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border bg-rose-500/15 text-rose-300 border-rose-500/30">invalid</span>;
  return <span className="text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border bg-neutral-500/15 text-neutral-300 border-neutral-500/30">unverified</span>;
}

function AssetRow({ a, pid }: { a: InventoryAsset; pid: string }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<AssetDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const toggle = async () => {
    if (open) { setOpen(false); return; }
    setOpen(true); setBusy(true);
    try { setDetail(await securityInventoryApi.detail(pid, a.id)); }
    catch { /* ignore */ } finally { setBusy(false); }
  };
  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.02]">
      <button className="w-full text-left px-3 py-2 flex items-center gap-2.5 hover:bg-white/[0.03]" onClick={() => void toggle()}>
        {open ? <ChevronDown size={12} className="text-neutral-600" /> : <ChevronRight size={12} className="text-neutral-600" />}
        <span className={`text-[10px] font-mono ${TYPE_STYLES[a.asset_type] ?? "text-neutral-300"}`}>{a.asset_type}</span>
        <span className="text-xs text-neutral-200 font-mono flex-1 truncate">{a.identifier}</span>
        {!a.in_scope && <span className="text-[9px] uppercase px-1.5 py-0.5 rounded border bg-amber-500/15 text-amber-300 border-amber-500/30">out of scope</span>}
        {a.risk_state !== "unknown" && a.risk_state !== "none" && (
          <span className="text-[9px] uppercase px-1.5 py-0.5 rounded border bg-rose-500/15 text-rose-300 border-rose-500/30">risk:{a.risk_state}</span>)}
        {stateBadge(a)}
        <span className="text-[9px] text-neutral-600">{a.discovery_source}</span>
      </button>
      {open && (
        <div className="px-3 pb-3 border-t border-white/5 text-[11px] flex flex-col gap-1.5">
          {busy && <div className="text-neutral-500 py-1"><LoaderCircle size={12} className="spin inline" /> loading…</div>}
          {detail && (
            <>
              <div className="pt-2 text-neutral-400 grid grid-cols-2 gap-x-4">
                <div>first seen: <span className="text-neutral-200">{detail.asset.first_seen_at.slice(0, 19).replace("T", " ")}</span></div>
                <div>last seen: <span className="text-neutral-200">{detail.asset.last_seen_at.slice(0, 19).replace("T", " ")}</span></div>
                <div>misses: <span className="text-neutral-200">{detail.asset.miss_count}</span></div>
                <div>parent: <span className="text-neutral-200 font-mono">{detail.asset.parent_asset_id?.slice(0, 8) ?? "—"}</span></div>
              </div>
              {detail.relationships.length > 0 && (
                <div className="pt-1">
                  <div className="text-neutral-500 mb-1">relationships ({detail.relationships.length})</div>
                  {detail.relationships.slice(0, 8).map((r) => (
                    <div key={r.id} className="text-[10px] text-neutral-400 flex gap-2">
                      <span className="text-sky-300">{r.relationship_type}</span>
                      <span className="font-mono">{r.source.identifier ?? r.source.id.slice(0, 8)}</span>
                      <span className="text-neutral-600">→</span>
                      <span className="font-mono">{r.target.identifier ?? r.target.id.slice(0, 8)}</span>
                      <span className="text-neutral-600">({r.discovery_source})</span>
                    </div>
                  ))}
                </div>
              )}
              {detail.events.length > 0 && (
                <div className="pt-1">
                  <div className="text-neutral-500 mb-1">history ({detail.events.length})</div>
                  {detail.events.slice(0, 6).map((e) => (
                    <div key={e.id} className="text-[10px] text-neutral-500 flex gap-2">
                      <span className="font-mono">{e.created_at.slice(0, 19).replace("T", " ")}</span>
                      <span className="text-neutral-300">{e.event_type}</span>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function GraphView({ pid, scopes }: { pid: string; scopes: SecurityScope[] }) {
  const [graph, setGraph] = useState<InventoryGraph | null>(null);
  const [scopeId, setScopeId] = useState("");
  const [loading, setLoading] = useState(false);
  const load = useCallback(async () => {
    setLoading(true);
    try { setGraph(await securityInventoryApi.graph(pid, scopeId ? { scopeId } : undefined)); }
    catch { /* ignore */ } finally { setLoading(false); }
  }, [pid, scopeId]);
  useEffect(() => { void load(); }, [load]);
  if (!graph) return <div className="text-[11px] text-neutral-500 py-6 text-center">{loading ? "Loading…" : "No data"}</div>;
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <select className="form-select !w-auto" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
          <option value="">All scopes</option>
          {scopes.map((s) => <option key={s.id} value={s.id} className="bg-neutral-900">{s.name}</option>)}
        </select>
        <button className="button !px-2 !py-1 text-[10px]" onClick={() => void load()}><RefreshCw size={11} /></button>
        <span className="text-[10px] text-neutral-500">{graph.nodes.length} nodes · {graph.edges.length} edges</span>
      </div>
      <div className="rounded-lg border border-white/5 bg-white/[0.02] p-3 max-h-[480px] overflow-auto">
        {graph.edges.length === 0 && <div className="text-[11px] text-neutral-500 text-center py-4">No relationships yet — run a discovery.</div>}
        {graph.edges.map((e) => {
          const s = byId.get(e.source); const t = byId.get(e.target);
          return (
            <div key={e.id} className="flex items-center gap-2 text-[10px] py-1 border-b border-white/5 last:border-0">
              <span className="font-mono text-sky-300">{s?.identifier ?? e.source.slice(0, 8)}</span>
              <span className="text-neutral-500">—{e.type}→</span>
              <span className="font-mono text-emerald-300">{t?.identifier ?? e.target.slice(0, 8)}</span>
              {e.evidence && <span className="text-neutral-600 truncate flex-1">{JSON.stringify(e.evidence).slice(0, 80)}</span>}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function DiscoveryPanel({ pid, scopes, onChanged }: { pid: string; scopes: SecurityScope[]; onChanged: () => void }) {
  const [runs, setRuns] = useState<DiscoveryRun[]>([]);
  const [open, setOpen] = useState(false);
  const [scopeId, setScopeId] = useState("");
  const [methods, setMethods] = useState<string[]>(["user_list"]);
  const [assets, setAssets] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);

  const load = useCallback(async () => {
    try { setRuns((await securityInventoryApi.listRuns(pid)).items); }
    catch { /* ignore */ }
  }, [pid]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => ["requested", "authorized", "running"].includes(r.status))) return;
    const t = setInterval(() => { void load(); void onChanged(); }, 4000);
    return () => clearInterval(t);
  }, [runs, load, onChanged]);

  const ALL_METHODS = ["user_list", "dns_records", "certificate_transparency", "domain_metadata", "web_metadata"];
  const activeScopes = scopes.filter((s) => s.status === "active");

  const submit = async () => {
    if (!scopeId || !methods.length) { setErr("Scope and ≥1 method required"); return; }
    setBusy(true); setErr(null);
    try {
      const assetList = assets.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
        const [type, ...rest] = l.split(":");
        return rest.length ? { type: type.trim().toLowerCase(), identifier: rest.join(":").trim() }
                           : { type: "domain", identifier: l };
      });
      await securityInventoryApi.createRun(pid, {
        scope_id: scopeId, methods,
        ...(methods.includes("user_list") && assetList.length ? { assets: assetList } : {}),
      });
      setOpen(false); setAssets(""); await load(); onChanged();
    } catch (e) { setErr(e instanceof Error ? e.message : "Failed"); }
    finally { setBusy(false); }
  };

  const cancel = async (r: DiscoveryRun) => {
    try { await securityInventoryApi.cancelRun(pid, r.id); await load(); onChanged(); }
    catch { /* ignore */ }
  };

  return (
    <div className="flex flex-col gap-2">
      {open ? (
        <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
          <div className="text-neutral-300 font-medium">Run authorized discovery</div>
          <select className="form-select" value={scopeId} onChange={(e) => setScopeId(e.target.value)}>
            <option value="">Select active scope…</option>
            {activeScopes.map((s) => <option key={s.id} value={s.id} className="bg-neutral-900">{s.name}</option>)}
          </select>
          <div className="flex flex-wrap gap-1.5">
            {ALL_METHODS.map((m) => (
              <button key={m} onClick={() => setMethods((prev) => prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m])}
                className={`px-2 py-1 rounded border text-[10px] ${methods.includes(m) ? "border-sky-400/50 bg-sky-500/15 text-sky-200" : "border-white/10 text-neutral-500"}`}>
                {m.replace(/_/g, " ")}
              </button>
            ))}
          </div>
          {methods.includes("user_list") && (
            <textarea className="form-input" rows={3} placeholder={"One asset per line: type:identifier\ndomain:app.example.com\nip:10.0.0.5"}
              value={assets} onChange={(e) => setAssets(e.target.value)} />
          )}
          <div className="text-[10px] text-neutral-500">Scope must permit <span className="font-mono">security_discovery</span> + each method's assessment type. Bounded: ≤10 targets, passive sources only.</div>
          {err && <div className="text-rose-300">{err}</div>}
          <div className="flex gap-2">
            <button className="button button-primary" onClick={() => void submit()} disabled={busy || !activeScopes.length}>
              {busy ? <LoaderCircle size={12} className="spin" /> : <Play size={12} />} Start run
            </button>
            <button className="button" onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </div>
      ) : (
        <button className="button self-start" onClick={() => setOpen(true)} disabled={!activeScopes.length}
          title={activeScopes.length ? "" : "No active authorization scope"}>
          <Plus size={13} /> New discovery run
        </button>
      )}
      {runs.length === 0 && <div className="text-[11px] text-neutral-500 py-4 text-center">No discovery runs yet.</div>}
      {runs.map((r) => (
        <div key={r.id} className="rounded-lg border border-white/5 bg-white/[0.02]">
          <div className="px-3 py-2 flex items-center gap-2.5">
            <button className="flex items-center gap-1.5 flex-1 text-left" onClick={() => setExpanded(expanded === r.id ? null : r.id)}>
              {expanded === r.id ? <ChevronDown size={12} className="text-neutral-600" /> : <ChevronRight size={12} className="text-neutral-600" />}
              <Share2 size={13} className="text-neutral-400" />
              <span className="text-xs text-neutral-200">{r.methods.join(" + ")}</span>
              <span className="text-[10px] text-neutral-500">{r.targets?.length ?? 0} targets</span>
            </button>
            <span className={`text-[9px] uppercase font-medium px-1.5 py-0.5 rounded border ${
              r.status === "completed" ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
              : r.status === "running" || r.status === "authorized" ? "bg-sky-500/15 text-sky-300 border-sky-500/30"
              : r.status === "partial" ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
              : r.status === "blocked" || r.status === "failed" ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
              : "bg-neutral-700/30 text-neutral-400 border-neutral-600/30"}`}>{r.status}</span>
            {["requested", "authorized", "running"].includes(r.status) && (
              <button className="button !px-2 !py-1 text-[10px]" onClick={() => void cancel(r)}><OctagonX size={11} /> Cancel</button>
            )}
          </div>
          {expanded === r.id && (
            <div className="px-3 pb-3 border-t border-white/5 text-[11px] flex flex-col gap-1.5">
              <div className="pt-2 text-neutral-500">{r.created_at.slice(0, 19).replace("T", " ")} · by {r.requested_by}</div>
              {r.error && <div className="text-rose-300">{r.error}</div>}
              {r.stats && (
                <div className="flex flex-col gap-1">
                  {Object.entries(r.stats.methods ?? {}).map(([m, s]) => {
                    const sm = s as Record<string, unknown>;
                    return (
                      <div key={m} className="text-[10px] text-neutral-400 flex gap-2">
                        <span className="text-neutral-300 w-44">{m.replace(/_/g, " ")}</span>
                        <span className={sm.status === "completed" ? "text-emerald-300" : sm.status === "blocked" ? "text-amber-300" : "text-rose-300"}>{String(sm.status)}</span>
                        <span className="text-neutral-600 truncate">{Object.entries(sm).filter(([k]) => !["status"].includes(k)).map(([k, v]) => `${k}=${v}`).join(" ").slice(0, 140)}</span>
                      </div>
                    );
                  })}
                  {(r.stats.assets_missed as number) > 0 && (
                    <div className="text-[10px] text-neutral-500">{String(r.stats.assets_missed)} scope assets not observed this run</div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

export function SecurityInventoryPanel({
  pid, scopes, view, onChanged,
}: {
  pid: string; scopes: SecurityScope[];
  view: "assets" | "graph" | "discovery"; onChanged: () => void;
}) {
  const [assets, setAssets] = useState<InventoryAsset[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [fType, setFType] = useState("");
  const [fState, setFState] = useState("");
  const [fVer, setFVer] = useState("");
  const [fScope, setFScope] = useState("");
  const [fQ, setFQ] = useState("");
  const [importOpen, setImportOpen] = useState(false);
  const [importText, setImportText] = useState("");
  const [importMsg, setImportMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await securityInventoryApi.list(pid, {
        assetType: fType || undefined, state: fState || undefined,
        verificationState: fVer || undefined, scopeId: fScope || undefined,
        q: fQ || undefined,
      });
      setAssets(res.items); setTotal(res.total);
    } catch { /* ignore */ } finally { setLoading(false); }
  }, [pid, fType, fState, fVer, fScope, fQ]);

  useEffect(() => { if (view === "assets") void load(); }, [load, view]);

  const doImport = async () => {
    const items = importText.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
      const [type, ...rest] = l.split(":");
      return rest.length ? { type: type.trim().toLowerCase(), identifier: rest.join(":").trim() }
                         : { type: "domain", identifier: l };
    });
    if (!items.length) return;
    try {
      const res = await securityInventoryApi.importAssets(pid, items);
      setImportMsg(`imported ${res.created}, duplicates ${res.duplicates}`);
      setImportText(""); await load(); onChanged();
    } catch (e) { setImportMsg(e instanceof Error ? e.message : "Import failed"); }
  };

  const doExport = async () => {
    try {
      const data = await securityInventoryApi.export(pid);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url; a.download = `security-inventory-${pid.slice(0, 8)}.json`;
      a.click(); URL.revokeObjectURL(url);
    } catch { /* ignore */ }
  };

  if (view === "graph") return <GraphView pid={pid} scopes={scopes} />;
  if (view === "discovery") return <DiscoveryPanel pid={pid} scopes={scopes} onChanged={onChanged} />;

  const TYPES = ["domain", "subdomain", "hostname", "ip", "ip_range", "url", "service", "certificate", "technology", "cloud_endpoint", "api"];
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[160px]">
          <Search size={12} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-neutral-600" />
          <input className="form-input !pl-7 w-full" placeholder="Search identifiers…" value={fQ} onChange={(e) => setFQ(e.target.value)} />
        </div>
        <select className="form-select !w-auto" value={fType} onChange={(e) => setFType(e.target.value)}>
          <option value="">All types</option>
          {TYPES.map((t) => <option key={t} value={t} className="bg-neutral-900">{t}</option>)}
        </select>
        <select className="form-select !w-auto" value={fState} onChange={(e) => setFState(e.target.value)}>
          <option value="">Any state</option>
          <option value="active" className="bg-neutral-900">active</option>
          <option value="inactive" className="bg-neutral-900">inactive</option>
        </select>
        <select className="form-select !w-auto" value={fVer} onChange={(e) => setFVer(e.target.value)}>
          <option value="">Any verification</option>
          <option value="verified" className="bg-neutral-900">verified</option>
          <option value="unverified" className="bg-neutral-900">unverified</option>
          <option value="invalid" className="bg-neutral-900">invalid</option>
        </select>
        <select className="form-select !w-auto" value={fScope} onChange={(e) => setFScope(e.target.value)}>
          <option value="">Any scope</option>
          {scopes.map((s) => <option key={s.id} value={s.id} className="bg-neutral-900">{s.name}</option>)}
        </select>
        <button className="button !px-2 !py-1" onClick={() => void load()} disabled={loading}>
          {loading ? <LoaderCircle size={12} className="spin" /> : <RefreshCw size={12} />}
        </button>
        <button className="button !px-2 !py-1" onClick={() => setImportOpen(!importOpen)} title="Import assets"><Plus size={12} /></button>
        <button className="button !px-2 !py-1" onClick={() => void doExport()} title="Export authorized inventory"><Download size={12} /></button>
      </div>
      {importOpen && (
        <div className="rounded-lg border border-white/10 bg-white/[0.03] p-3 flex flex-col gap-2 text-[11px]">
          <textarea className="form-input" rows={3} placeholder={"One asset per line: type:identifier"} value={importText} onChange={(e) => setImportText(e.target.value)} />
          {importMsg && <div className="text-neutral-400">{importMsg}</div>}
          <div className="flex gap-2">
            <button className="button button-primary" onClick={() => void doImport()}>Import</button>
            <button className="button" onClick={() => setImportOpen(false)}>Close</button>
          </div>
        </div>
      )}
      <div className="text-[10px] text-neutral-500">{total} assets</div>
      {assets.length === 0 && !loading && <div className="text-[11px] text-neutral-500 py-4 text-center">No inventory assets — import manually or run a discovery.</div>}
      {assets.map((a) => <AssetRow key={a.id} a={a} pid={pid} />)}
    </div>
  );
}
