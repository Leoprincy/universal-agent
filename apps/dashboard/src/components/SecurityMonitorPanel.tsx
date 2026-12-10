import { useCallback, useEffect, useState } from "react";
import {
  securityMonitorApi,
  type Incident,
  type MonitorEvent,
  type MonitorOverview,
  type MonitorRun,
  type MonitorSchedule,
  type SecurityScope,
} from "../lib/api";

const SEV_STYLE: Record<string, string> = {
  critical: "text-red-300 border-red-500/40 bg-red-500/10",
  high: "text-orange-300 border-orange-500/40 bg-orange-500/10",
  medium: "text-amber-300 border-amber-500/40 bg-amber-500/10",
  low: "text-sky-300 border-sky-500/40 bg-sky-500/10",
  info: "text-neutral-400 border-neutral-600 bg-neutral-800/40",
};
const STATUS_STYLE: Record<string, string> = {
  open: "text-sky-300", acknowledged: "text-amber-300",
  resolved: "text-emerald-300", investigating: "text-violet-300",
  contained: "text-cyan-300", closed: "text-neutral-400",
  completed: "text-emerald-300", partial: "text-amber-300",
  failed: "text-red-300", blocked: "text-orange-300",
  cancelled: "text-neutral-400", running: "text-sky-300",
  requested: "text-neutral-400",
};

function Sev({ v }: { v: string }) {
  return <span className={`px-1.5 py-0.5 text-[9px] font-semibold uppercase border rounded ${SEV_STYLE[v] ?? SEV_STYLE.info}`}>{v}</span>;
}
function St({ v }: { v: string }) {
  return <span className={`text-[10px] uppercase ${STATUS_STYLE[v] ?? "text-neutral-400"}`}>{v}</span>;
}
function ts(v?: string | null) {
  return v ? v.slice(0, 19).replace("T", " ") : "—";
}

// ── overview ──────────────────────────────────────────────────────────────

function OverviewView({ pid, refreshKey }: { pid: string; refreshKey: number }) {
  const [ov, setOv] = useState<MonitorOverview | null>(null);
  const [runs, setRuns] = useState<MonitorRun[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [o, r] = await Promise.all([
        securityMonitorApi.overview(pid), securityMonitorApi.listRuns(pid)]);
      setOv(o); setRuns(r.items.slice(0, 6)); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const runNow = async () => {
    setBusy(true);
    try { await securityMonitorApi.createRun(pid); await load(); }
    catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };

  if (err) return <div className="text-[11px] text-red-400 py-4">{err}</div>;
  if (!ov) return <div className="text-[11px] text-neutral-500 py-4">Loading…</div>;
  const dh = (ov.dimension_health ?? {}) as Record<string, unknown>;
  const cards: [string, number][] = [
    ["Open events", ov.events.by_status.open ?? 0],
    ["Acked", ov.events.by_status.acknowledged ?? 0],
    ["Critical", ov.events.live_by_severity.critical ?? 0],
    ["High", ov.events.live_by_severity.high ?? 0],
    ["Active schedules", ov.active_schedules],
    ["Open incidents", Object.entries(ov.incidents.by_status)
      .filter(([k]) => k !== "closed" && k !== "resolved")
      .reduce((a, [, v]) => a + v, 0)],
  ];
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <button onClick={() => void runNow()} disabled={busy}
          className="px-3 py-1.5 text-[11px] bg-sky-600 hover:bg-sky-500 disabled:opacity-50 text-white rounded">
          {busy ? "Starting…" : "Run monitor now"}
        </button>
        <span className="text-[10px] text-neutral-500">
          monitor {ov.monitor_version} · diffs persisted security state, bounded live probes only with an active scope
        </span>
      </div>
      <div className="grid grid-cols-3 md:grid-cols-6 gap-2">
        {cards.map(([k, v]) => (
          <div key={k} className="border border-neutral-800 rounded p-2">
            <div className="text-[9px] uppercase text-neutral-500">{k}</div>
            <div className="text-lg font-semibold text-white">{v}</div>
          </div>))}
      </div>
      {ov.last_run && (
        <div className="border border-neutral-800 rounded p-2 text-[10px]">
          <div className="flex gap-3 items-center mb-1">
            <span className="uppercase text-neutral-500">Last run</span>
            <St v={ov.last_run.status} />
            <span className="text-neutral-500">{ts(ov.last_run.created_at)}</span>
            <span className="text-neutral-500">{ov.last_run.trigger}</span>
            {ov.last_run.schedule_name &&
              <span className="text-neutral-500">via {ov.last_run.schedule_name}</span>}
          </div>
          <div className="text-neutral-400">
            {dh.baseline ? "baseline snapshot" : `${dh.changes ?? 0} changes`} ·{" "}
            {JSON.stringify(dh.entities ?? {})}
            {dh.dimensions_error ? ` · ${dh.dimensions_error} dimension(s) error` : ""}
            {ov.last_run.error ? ` · ${ov.last_run.error}` : ""}
          </div>
        </div>)}
      <div className="text-[10px] uppercase text-neutral-500">Recent runs</div>
      {runs.map((r) => (
        <div key={r.id} className="flex gap-3 text-[10px] text-neutral-400 border-b border-neutral-800/40 py-1">
          <span>{ts(r.created_at)}</span>
          <St v={r.status} />
          <span>{r.trigger}{r.schedule_name ? `:${r.schedule_name}` : ""}</span>
          <span className="truncate">{r.error ?? ""}</span>
        </div>))}
      {runs.length === 0 &&
        <div className="text-[10px] text-neutral-600">No runs yet.</div>}
    </div>
  );
}

// ── schedules ─────────────────────────────────────────────────────────────

function SchedulesView({ pid, scopes, refreshKey }: {
  pid: string; scopes: SecurityScope[]; refreshKey: number;
}) {
  const [items, setItems] = useState<MonitorSchedule[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [form, setForm] = useState({ name: "", interval: "3600", scope_id: "" });
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const r = await securityMonitorApi.listSchedules(pid);
      setItems(r.items); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const create = async () => {
    if (!form.name.trim()) return;
    setBusy(true);
    try {
      await securityMonitorApi.createSchedule(pid, {
        name: form.name.trim(),
        interval_seconds: Math.max(300, parseInt(form.interval) || 3600),
        scope_id: form.scope_id || undefined,
      });
      setForm({ name: "", interval: "3600", scope_id: "" });
      await load();
    } catch (e) { setErr(String(e)); } finally { setBusy(false); }
  };
  const toggle = async (s: MonitorSchedule) => {
    try {
      if (s.enabled) await securityMonitorApi.pauseSchedule(pid, s.id);
      else await securityMonitorApi.resumeSchedule(pid, s.id);
      await load();
    } catch (e) { setErr(String(e)); }
  };

  return (
    <div className="flex flex-col gap-3">
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      <div className="flex gap-2 items-end flex-wrap">
        <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
          placeholder="schedule name" className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[11px] text-white w-44" />
        <input value={form.interval} onChange={(e) => setForm({ ...form, interval: e.target.value })}
          placeholder="interval seconds (min 300)" className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[11px] text-white w-52" />
        <select value={form.scope_id} onChange={(e) => setForm({ ...form, scope_id: e.target.value })}
          className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[11px] text-white">
          <option value="">no scope (DB state only)</option>
          {scopes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <button onClick={() => void create()} disabled={busy}
          className="px-3 py-1.5 text-[11px] bg-sky-600 hover:bg-sky-500 text-white rounded">
          Create schedule
        </button>
      </div>
      <div className="text-[10px] text-neutral-500">
        Schedules materialize through the shared job scheduler; each run revalidates scope authorization and disables itself if the scope expires or is revoked.
      </div>
      <table className="w-full text-[10px]">
        <thead>
          <tr className="text-left text-neutral-500 border-b border-neutral-800">
            <th className="py-1">Name</th><th>Interval</th><th>Scope</th>
            <th>Next run</th><th>Last run</th><th>Status</th><th></th>
          </tr>
        </thead>
        <tbody>
          {items.map((s) => (
            <tr key={s.id} className="border-b border-neutral-800/50">
              <td className="py-1 text-neutral-200">{s.name}</td>
              <td className="text-neutral-400">{s.interval_seconds}s</td>
              <td className="text-neutral-400">{(s.payload as Record<string, unknown> | null)?.scope_id ? "scoped" : "—"}</td>
              <td className="text-neutral-400">{ts(s.next_run_at)}</td>
              <td className="text-neutral-400">{ts(s.last_run_at)}</td>
              <td><span className={`text-[10px] uppercase ${s.enabled ? "text-emerald-300" : "text-neutral-500"}`}>{s.enabled ? "enabled" : "paused"}</span></td>
              <td>
                <button onClick={() => void toggle(s)}
                  className="px-2 py-0.5 text-[10px] border border-neutral-600 rounded text-neutral-300 hover:bg-neutral-800">
                  {s.enabled ? "Pause" : "Resume"}
                </button>
              </td>
            </tr>))}
          {items.length === 0 &&
            <tr><td colSpan={7} className="py-3 text-neutral-600">No monitor schedules.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

// ── runs ──────────────────────────────────────────────────────────────────

function RunsView({ pid, refreshKey }: { pid: string; refreshKey: number }) {
  const [items, setItems] = useState<MonitorRun[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [detail, setDetail] = useState<MonitorRun | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await securityMonitorApi.listRuns(pid);
      setItems(r.items); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const toggle = async (id: string) => {
    if (open === id) { setOpen(null); return; }
    setOpen(id);
    try { setDetail(await securityMonitorApi.getRun(pid, id)); }
    catch { setDetail(null); }
  };
  const cancel = async (id: string) => {
    try { await securityMonitorApi.cancelRun(pid, id); await load(); }
    catch (e) { setErr(String(e)); }
  };

  return (
    <div className="flex flex-col gap-2">
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      {items.map((r) => (
        <div key={r.id} className="border border-neutral-800 rounded">
          <button onClick={() => void toggle(r.id)}
            className="w-full flex gap-3 px-2 py-1.5 text-[10px] text-left hover:bg-neutral-800/40">
            <span className="text-neutral-500">{ts(r.created_at)}</span>
            <St v={r.status} />
            <span className="text-neutral-400">{r.trigger}{r.schedule_name ? `:${r.schedule_name}` : ""}</span>
            <span className="text-neutral-500 truncate">{r.error ?? ""}</span>
            {["requested", "running", "authorized"].includes(r.status) && (
              <span onClick={(e) => { e.stopPropagation(); void cancel(r.id); }}
                className="ml-auto text-red-300 hover:underline">cancel</span>)}
          </button>
          {open === r.id && detail && (
            <div className="px-3 py-2 text-[10px] text-neutral-400 border-t border-neutral-800/60">
              <div>stats: <code className="text-neutral-300">{JSON.stringify(detail.stats ?? {})}</code></div>
              <div>config: <code className="text-neutral-300">{JSON.stringify(detail.config ?? {})}</code></div>
            </div>)}
        </div>))}
      {items.length === 0 &&
        <div className="text-[10px] text-neutral-600 py-3">No monitoring runs yet.</div>}
    </div>
  );
}

// ── events ────────────────────────────────────────────────────────────────

function EventsView({ pid, refreshKey }: { pid: string; refreshKey: number }) {
  const [items, setItems] = useState<MonitorEvent[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [fStatus, setFStatus] = useState("");
  const [fSev, setFSev] = useState("");
  const [fType, setFType] = useState("");

  const load = useCallback(async () => {
    try {
      const r = await securityMonitorApi.listEvents(pid, {
        status: fStatus || undefined, severity: fSev || undefined,
        event_type: fType || undefined });
      setItems(r.items); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [pid, fStatus, fSev, fType]);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const act = async (e: MonitorEvent, action: string) => {
    const note = action === "resolve" ? window.prompt("Resolution note (optional):") ?? undefined : undefined;
    try { await securityMonitorApi.eventAction(pid, e.id, action, note); await load(); }
    catch (er) { setErr(String(er)); }
  };

  return (
    <div className="flex flex-col gap-2">
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      <div className="flex gap-2">
        <select value={fStatus} onChange={(e) => setFStatus(e.target.value)}
          className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[10px] text-white">
          <option value="">all statuses</option>
          <option value="open">open</option><option value="acknowledged">acknowledged</option>
          <option value="resolved">resolved</option>
        </select>
        <select value={fSev} onChange={(e) => setFSev(e.target.value)}
          className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[10px] text-white">
          <option value="">all severities</option>
          {Object.keys(SEV_STYLE).map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select value={fType} onChange={(e) => setFType(e.target.value)}
          className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[10px] text-white">
          <option value="">all types</option>
          {["asset_exposed","vuln_confirmed","threat_match","cert_expiry","cert_change","dns_change","config_regression","remediation_reopened"]
            .map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
      </div>
      <div className="text-[10px] text-neutral-500">
        Deduplicated live alerts — repeats bump occurrence count; resolved conditions re-alert as new events.
      </div>
      {items.map((e) => (
        <div key={e.id} className="border border-neutral-800 rounded px-2 py-1.5">
          <div className="flex gap-2 items-center text-[10px]">
            <Sev v={e.severity} />
            <span className="text-neutral-500">{e.event_type}</span>
            <span className="text-neutral-200 flex-1 truncate">{e.title}</span>
            <span className="text-neutral-600">×{e.occurrences}</span>
            <St v={e.status} />
            <span className="text-neutral-600">{ts(e.last_seen_at)}</span>
          </div>
          {e.detail && <div className="text-[10px] text-neutral-500 mt-0.5 truncate">{e.detail}</div>}
          <div className="flex gap-2 mt-1">
            {e.status === "open" && (
              <button onClick={() => void act(e, "acknowledge")}
                className="text-[10px] text-amber-300 hover:underline">acknowledge</button>)}
            {e.status === "acknowledged" && (
              <button onClick={() => void act(e, "reopen")}
                className="text-[10px] text-neutral-400 hover:underline">reopen</button>)}
            {["open", "acknowledged"].includes(e.status) && (
              <button onClick={() => void act(e, "resolve")}
                className="text-[10px] text-emerald-300 hover:underline">resolve</button>)}
            {e.resolved_by &&
              <span className="text-[10px] text-neutral-600">resolved by {e.resolved_by}</span>}
          </div>
        </div>))}
      {items.length === 0 &&
        <div className="text-[10px] text-neutral-600 py-3">No security events.</div>}
    </div>
  );
}

// ── incidents ─────────────────────────────────────────────────────────────

const INC_ACTIONS: Record<string, string[]> = {
  open: ["investigate", "contain", "resolve"],
  investigating: ["contain", "resolve", "investigate"],
  contained: ["investigate", "resolve"],
  resolved: ["close", "reopen"],
  closed: ["reopen"],
};

function IncidentDetail({ pid, inc, onChanged }: {
  pid: string; inc: Incident; onChanged: () => void;
}) {
  const [note, setNote] = useState("");
  const [owner, setOwner] = useState(inc.owner ?? "");
  const [err, setErr] = useState<string | null>(null);

  const run = async (fn: () => Promise<unknown>) => {
    try { await fn(); onChanged(); } catch (e) { setErr(String(e)); }
  };
  const transition = (action: string) => {
    const resolution = action === "resolve"
      ? window.prompt("Resolution notes:") ?? undefined : undefined;
    void run(() => securityMonitorApi.transitionIncident(
      pid, inc.id, action, undefined, resolution));
  };

  return (
    <div className="border border-neutral-700 rounded p-3 flex flex-col gap-2 text-[11px]">
      {err && <div className="text-red-400">{err}</div>}
      <div className="flex gap-2 items-center flex-wrap">
        <span className="text-neutral-200 font-semibold">{inc.title}</span>
        <Sev v={inc.severity} /><St v={inc.status} />
        <span className="text-neutral-500">owner: {inc.owner ?? "—"}</span>
      </div>
      {inc.summary && <div className="text-neutral-400">{inc.summary}</div>}
      {inc.related && Object.keys(inc.related).length > 0 && (
        <div className="text-[10px] text-neutral-500">
          linked: {Object.entries(inc.related)
            .map(([k, v]) => `${k}(${(v as unknown[]).length})`).join(", ")}
        </div>)}
      {inc.resolution_notes &&
        <div className="text-[10px] text-emerald-300/80">
          resolution: {inc.resolution_notes}
        </div>}
      <div className="flex gap-2 items-center flex-wrap">
        {(INC_ACTIONS[inc.status] ?? []).map((a) => (
          <button key={a} onClick={() => transition(a)}
            className="px-2 py-0.5 text-[10px] border border-neutral-600 rounded text-neutral-300 hover:bg-neutral-800 capitalize">
            {a}
          </button>))}
        <input value={owner} onChange={(e) => setOwner(e.target.value)}
          placeholder="owner" className="bg-neutral-900 border border-neutral-700 rounded px-2 py-0.5 text-[10px] text-white w-32" />
        <button onClick={() => void run(() => securityMonitorApi.assignIncident(pid, inc.id, owner))}
          className="px-2 py-0.5 text-[10px] border border-neutral-600 rounded text-neutral-300 hover:bg-neutral-800">assign</button>
      </div>
      <div className="flex gap-2">
        <input value={note} onChange={(e) => setNote(e.target.value)}
          placeholder="investigation note…" className="flex-1 bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[10px] text-white" />
        <button onClick={() => { if (note.trim()) void run(async () => { await securityMonitorApi.incidentNote(pid, inc.id, note.trim()); setNote(""); }); }}
          className="px-2 py-1 text-[10px] bg-neutral-700 hover:bg-neutral-600 text-white rounded">add note</button>
      </div>
      <div className="text-[10px] uppercase text-neutral-500 mt-1">Timeline</div>
      <div className="flex flex-col gap-1 max-h-56 overflow-y-auto">
        {(inc.timeline ?? []).map((t) => (
          <div key={t.id} className="flex gap-2 text-[10px] text-neutral-400 border-b border-neutral-800/40 pb-1">
            <span className="text-neutral-600 w-32 shrink-0">{ts(t.created_at)}</span>
            <span className="text-neutral-500 w-20 shrink-0">{t.kind}</span>
            <span className="text-neutral-300">{t.actor}: {t.detail ?? ""}</span>
          </div>))}
        {(inc.timeline ?? []).length === 0 &&
          <div className="text-neutral-600">No timeline entries.</div>}
      </div>
    </div>
  );
}

function IncidentsView({ pid, refreshKey }: { pid: string; refreshKey: number }) {
  const [items, setItems] = useState<Incident[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<Incident | null>(null);
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({ title: "", severity: "medium", owner: "", summary: "" });

  const load = useCallback(async () => {
    try {
      const r = await securityMonitorApi.listIncidents(pid);
      setItems(r.items); setErr(null);
    } catch (e) { setErr(String(e)); }
  }, [pid]);
  useEffect(() => { void load(); }, [load, refreshKey]);

  const open = async (id: string) => {
    try { setSel(await securityMonitorApi.getIncident(pid, id)); }
    catch (e) { setErr(String(e)); }
  };
  const create = async () => {
    if (!form.title.trim()) return;
    try {
      await securityMonitorApi.createIncident(pid, {
        title: form.title.trim(), severity: form.severity,
        owner: form.owner || undefined, summary: form.summary || undefined });
      setForm({ title: "", severity: "medium", owner: "", summary: "" });
      setShowNew(false); await load();
    } catch (e) { setErr(String(e)); }
  };

  return (
    <div className="flex flex-col gap-3">
      {err && <div className="text-[11px] text-red-400">{err}</div>}
      <div className="flex gap-2 items-center">
        <button onClick={() => setShowNew(!showNew)}
          className="px-3 py-1.5 text-[11px] bg-sky-600 hover:bg-sky-500 text-white rounded">
          New incident
        </button>
        <span className="text-[10px] text-neutral-500">
          records investigation state — creation never asserts confirmed compromise
        </span>
      </div>
      {showNew && (
        <div className="border border-neutral-700 rounded p-3 flex flex-col gap-2">
          <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })}
            placeholder="title" className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[11px] text-white" />
          <div className="flex gap-2">
            <select value={form.severity} onChange={(e) => setForm({ ...form, severity: e.target.value })}
              className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[11px] text-white">
              {["critical","high","medium","low","info"].map((s) =>
                <option key={s} value={s}>{s}</option>)}
            </select>
            <input value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })}
              placeholder="owner (optional)" className="flex-1 bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[11px] text-white" />
          </div>
          <textarea value={form.summary} onChange={(e) => setForm({ ...form, summary: e.target.value })}
            placeholder="summary / what is being investigated" rows={2}
            className="bg-neutral-900 border border-neutral-700 rounded px-2 py-1 text-[11px] text-white" />
          <button onClick={() => void create()}
            className="self-start px-3 py-1 text-[11px] bg-emerald-600 hover:bg-emerald-500 text-white rounded">
            Create
          </button>
        </div>)}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <div className="flex flex-col gap-1">
          {items.map((i) => (
            <button key={i.id} onClick={() => void open(i.id)}
              className={`text-left border rounded px-2 py-1.5 ${sel?.id === i.id ? "border-sky-600 bg-sky-500/5" : "border-neutral-800 hover:bg-neutral-800/40"}`}>
              <div className="flex gap-2 items-center text-[10px]">
                <Sev v={i.severity} /><St v={i.status} />
                <span className="text-neutral-200 flex-1 truncate">{i.title}</span>
                <span className="text-neutral-600">{ts(i.created_at)}</span>
              </div>
              <div className="text-[9px] text-neutral-500 mt-0.5">
                {i.owner ? `owner: ${i.owner}` : "unassigned"}
              </div>
            </button>))}
          {items.length === 0 &&
            <div className="text-[10px] text-neutral-600 py-3">No incidents.</div>}
        </div>
        <div>
          {sel ? (
            <IncidentDetail pid={pid} inc={sel}
              onChanged={() => { void open(sel.id); void load(); }} />
          ) : (
            <div className="text-[10px] text-neutral-600 py-6 text-center">
              Select an incident to open the workspace.
            </div>)}
        </div>
      </div>
    </div>
  );
}

// ── panel ─────────────────────────────────────────────────────────────────

export function SecurityMonitorPanel({ pid, scopes }: {
  pid: string; scopes: SecurityScope[];
}) {
  const [view, setView] = useState<"overview" | "schedules" | "runs" | "events" | "incidents">("overview");
  const [refreshKey, setRefreshKey] = useState(0);
  const bump = () => setRefreshKey((k) => k + 1);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-1 border-b border-neutral-800">
        {([["overview", "Overview"], ["schedules", "Schedules"],
           ["runs", "Runs"], ["events", "Events & Alerts"],
           ["incidents", "Incidents"]] as const).map(([k, label]) => (
          <button key={k} onClick={() => { setView(k); bump(); }}
            className={`px-3 py-1.5 text-[11px] border-b-2 -mb-px ${view === k ? "border-sky-500 text-white" : "border-transparent text-neutral-400 hover:text-neutral-200"}`}>
            {label}
          </button>))}
        <button onClick={bump}
          className="ml-auto px-2 py-1 text-[10px] text-neutral-500 hover:text-neutral-300">refresh</button>
      </div>
      {view === "overview" && <OverviewView pid={pid} refreshKey={refreshKey} />}
      {view === "schedules" && <SchedulesView pid={pid} scopes={scopes} refreshKey={refreshKey} />}
      {view === "runs" && <RunsView pid={pid} refreshKey={refreshKey} />}
      {view === "events" && <EventsView pid={pid} refreshKey={refreshKey} />}
      {view === "incidents" && <IncidentsView pid={pid} refreshKey={refreshKey} />}
    </div>
  );
}
