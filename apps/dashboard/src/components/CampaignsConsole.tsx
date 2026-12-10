import { useCallback, useEffect, useState } from "react";
import { campaignsApi } from "../lib/api";
import type { Campaign, CampaignApproval, CampaignRecipient, CampaignStats, ExecStatus } from "../lib/api";
import type { Project } from "../types";

const inp = "w-full rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-sm text-neutral-200";
const btn = "rounded border border-neutral-600 px-2 py-1 text-xs text-neutral-300 hover:bg-neutral-800";
const btnP = "rounded border border-emerald-600/50 bg-emerald-600/10 px-2 py-1 text-xs text-emerald-300 hover:bg-emerald-600/20";
const NEXT: Record<string, string[]> = {
  draft: ["review", "cancelled"], review: ["approved", "draft", "cancelled"],
  approved: ["scheduled", "running", "cancelled"],
  scheduled: ["running", "paused", "cancelled"],
  running: ["paused", "completed", "cancelled"],
  paused: ["running", "cancelled"],
};

export function CampaignsConsole({ project }: { project: Project }) {
  const pid = project.id;
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [stats, setStats] = useState<Record<string, number> | null>(null);
  const [execStatus, setExecStatus] = useState<ExecStatus | null>(null);
  const [selected, setSelected] = useState<Campaign | null>(null);
  const [recipients, setRecipients] = useState<CampaignRecipient[]>([]);
  const [cstats, setCstats] = useState<CampaignStats | null>(null);
  const [tab, setTab] = useState<"overview" | "plan" | "build" | "audience" |
    "approvals" | "execution" | "settings">("overview");
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ name: "", objective: "",
    campaign_type: "nurture", channel: "email",
    max_recipients: 100, max_per_day: 50,
    subject: "", body: "" });

  const load = useCallback(async () => {
    try {
      const [cl, ps, es] = await Promise.all([
        campaignsApi.list(pid), campaignsApi.projectStats(pid),
        campaignsApi.execStatus(pid)]);
      setCampaigns(cl.data.items);
      setStats((ps.data as { campaigns: Record<string, number> }).campaigns ?? null);
      setExecStatus(es.data);
      setErr("");
    } catch (e) { setErr(e instanceof Error ? e.message : "load failed"); }
  }, [pid]);

  useEffect(() => { load(); }, [load]);

  async function refreshDetail(id: string) {
    try {
      const [r, s] = await Promise.all([
        campaignsApi.recipients(pid, id), campaignsApi.stats(pid, id)]);
      setRecipients(r.data.items); setCstats(s.data);
    } catch { /* detail optional */ }
  }

  async function select(c: Campaign) {
    setSelected(c);
    await refreshDetail(c.id);
  }

  async function transition(id: string, to: string) {
    try { await campaignsApi.transition(pid, id, to); await load();
      if (selected?.id === id) select({ ...selected, status: to });
    } catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function create() {
    if (!form.name.trim()) return;
    try {
      await campaignsApi.create(pid, {
        name: form.name, objective: form.objective || undefined,
        campaign_type: form.campaign_type, channel: form.channel,
        max_recipients: form.max_recipients,
        max_per_day: form.max_per_day,
        content: { subject: form.subject || undefined, body: form.body || undefined },
      });
      setForm({ ...form, name: "", objective: "", subject: "", body: "" });
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function buildRecipients(id: string) {
    try { await campaignsApi.buildRecipients(pid, id); await refreshDetail(id); await load(); }
    catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function requestApproval(id: string) {
    try {
      await campaignsApi.requestApproval(pid, id, {});
      await refreshDetail(id);
    } catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function execute(id: string) {
    try { await campaignsApi.execute(pid, id); await refreshDetail(id); await load(); }
    catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function toggleKill(disabled: boolean) {
    try { await campaignsApi.killSwitch(pid, disabled); await load(); }
    catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  const st = stats ?? {};
  const byState = cstats?.by_state ?? {};
  return (
    <div className="space-y-4">
      {err && <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">{err}</div>}

      {/* Overview strip */}
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
        {[
          ["Draft", st.draft ?? 0], ["Running", st.running ?? 0],
          ["Completed", st.completed ?? 0], ["Failed", st.failed ?? 0],
          ["Paused", st.paused ?? 0], ["Scheduled", st.scheduled ?? 0],
        ].map(([k, v]) => (
          <div key={k} className="rounded border border-neutral-800 bg-neutral-900/60 px-3 py-2">
            <div className="text-[10px] uppercase text-neutral-500">{k}</div>
            <div className="text-lg font-semibold text-neutral-100">{v}</div>
          </div>
        ))}
      </div>

      {/* Kill switch banner */}
      {execStatus?.execution_disabled && (
        <div className="rounded border border-red-500/50 bg-red-500/10 px-3 py-2 text-xs text-red-300">
          ⚠ Execution disabled for this project — all campaign sends blocked.
          <button className={`${btn} ml-2`} onClick={() => toggleKill(false)}>Re-enable</button>
        </div>
      )}

      <div className="flex gap-1 border-b border-neutral-800">
        {(["overview", "plan", "build", "audience", "approvals", "execution",
          "settings"] as const).map(t => (
          <button key={t} onClick={() => setTab(t)}
            className={`px-3 py-1.5 text-xs capitalize ${tab === t ? "border-b-2 border-emerald-500 text-emerald-300" : "text-neutral-400"}`}>
            {t}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <div className="space-y-2">
          {campaigns.map(c => (
            <div key={c.id}
              className={`rounded border px-3 py-2 cursor-pointer ${selected?.id === c.id ? "border-emerald-500/50 bg-emerald-500/5" : "border-neutral-800 bg-neutral-900/60"}`}
              onClick={() => select(c)}>
              <div className="flex items-center justify-between">
                <span className="text-sm text-neutral-200">{c.name}</span>
                <span className="text-[10px] text-neutral-500">{c.status} · {c.channel}</span>
              </div>
              <div className="mt-1 flex flex-wrap gap-1">
                {(NEXT[c.status] ?? []).map(to => (
                  <button key={to} className={btn}
                    onClick={e => { e.stopPropagation(); transition(c.id, to); }}>
                    →{to}
                  </button>
                ))}
                {c.status === "approved" && (
                  <button className={btnP} onClick={e => { e.stopPropagation(); execute(c.id); }}>
                    execute
                  </button>
                )}
              </div>
            </div>
          ))}
          {!campaigns.length && <div className="text-xs text-neutral-500">No campaigns — create one in Build.</div>}
        </div>
      )}

      {tab === "build" && (
        <div className="max-w-lg space-y-2 rounded border border-neutral-800 bg-neutral-900/60 p-4">
          <div className="text-xs font-medium text-neutral-300">New campaign</div>
          <input className={inp} placeholder="Campaign name" value={form.name}
            onChange={e => setForm({ ...form, name: e.target.value })} />
          <input className={inp} placeholder="Objective" value={form.objective}
            onChange={e => setForm({ ...form, objective: e.target.value })} />
          <div className="flex gap-2">
            <select className={inp} value={form.campaign_type}
              onChange={e => setForm({ ...form, campaign_type: e.target.value })}>
              {["acquisition","nurture","partnership","product","reengagement","retention","referral","event","custom"].map(t =>
                <option key={t} value={t}>{t}</option>)}
            </select>
            <select className={inp} value={form.channel}
              onChange={e => setForm({ ...form, channel: e.target.value })}>
              <option value="email">email</option>
              <option value="log">log (test)</option>
            </select>
          </div>
          <div className="flex gap-2">
            <input className={inp} type="number" placeholder="Max recipients"
              value={form.max_recipients}
              onChange={e => setForm({ ...form, max_recipients: +e.target.value })} />
            <input className={inp} type="number" placeholder="Max/day"
              value={form.max_per_day}
              onChange={e => setForm({ ...form, max_per_day: +e.target.value })} />
          </div>
          <input className={inp} placeholder="Subject (optional)" value={form.subject}
            onChange={e => setForm({ ...form, subject: e.target.value })} />
          <textarea className={inp} rows={4} placeholder="Message body"
            value={form.body}
            onChange={e => setForm({ ...form, body: e.target.value })} />
          <div className="flex items-center gap-2">
            {execStatus?.channels.map(ch => (
              <span key={ch.channel} className={`text-[10px] ${ch.configured ? "text-emerald-400" : "text-amber-400"}`}>
                {ch.channel}:{ch.configured ? ch.mode : "unavailable"}
              </span>
            ))}
          </div>
          <button className={btnP} onClick={create}>Create campaign</button>
        </div>
      )}

      {tab === "audience" && (
        <div className="space-y-2">
          {!selected && <div className="text-xs text-neutral-500">Select a campaign in Overview first.</div>}
          {selected && (
            <>
              <div className="flex gap-2">
                <button className={btnP} onClick={() => buildRecipients(selected.id)}>
                  Build recipient snapshot
                </button>
                <button className={btn} onClick={async () => {
                  await campaignsApi.schedule(pid, selected.id); await load();
                }}>Schedule</button>
                <button className={btn} onClick={() => requestApproval(selected.id)}>
                  Request approval
                </button>
              </div>
              {recipients.map(r => (
                <div key={r.id} className="flex items-center justify-between rounded border border-neutral-800 bg-neutral-900/60 px-3 py-1.5 text-xs">
                  <span className="text-neutral-300">{r.channel_address ?? r.contact_id ?? r.id.slice(0, 8)}</span>
                  <span className={r.state === "sent" ? "text-emerald-400" : r.state === "suppressed" || r.state === "rejected" ? "text-amber-400" : "text-neutral-500"}>
                    {r.state}{r.eligibility_reason ? ` · ${r.eligibility_reason}` : ""}
                  </span>
                </div>
              ))}
              {!recipients.length && <div className="text-xs text-neutral-500">No recipients — build snapshot first.</div>}
            </>
          )}
        </div>
      )}

      {tab === "plan" && <PlanTab pid={pid} />}
      {tab === "approvals" && <ApprovalsTab pid={pid} campaigns={campaigns} onChanged={load} />}

      {tab === "execution" && (
        <div className="space-y-2">
          {selected && cstats && (
            <div className="rounded border border-neutral-800 bg-neutral-900/60 p-3 text-xs">
              <div className="mb-2 font-medium text-neutral-300">{selected.name} — {selected.status}</div>
              <div className="grid grid-cols-3 gap-2">
                {Object.entries(byState).map(([k, v]) => (
                  <div key={k} className="rounded bg-neutral-900 px-2 py-1">
                    <div className="text-[10px] text-neutral-500">{k}</div>
                    <div className="text-sm text-neutral-200">{v}</div>
                  </div>
                ))}
              </div>
              <div className="mt-2 flex gap-2">
                <button className={btn} onClick={() => transition(selected.id, "paused")}>pause</button>
                <button className={btn} onClick={() => transition(selected.id, "running")}>resume</button>
                <button className={btn} onClick={() => transition(selected.id, "cancelled")}>cancel</button>
                <button className={btnP} onClick={() => execute(selected.id)}>execute now</button>
                <a className={btn} href={campaignsApi.exportCsvUrl(pid, selected.id)} download>export CSV</a>
              </div>
            </div>
          )}
          {!selected && <div className="text-xs text-neutral-500">Select a campaign first.</div>}
        </div>
      )}

      {tab === "settings" && (
        <div className="max-w-lg space-y-3 rounded border border-neutral-800 bg-neutral-900/60 p-4 text-xs">
          <div className="font-medium text-neutral-300">Execution controls</div>
          {execStatus?.channels.map(ch => (
            <div key={ch.channel} className="flex justify-between rounded bg-neutral-900 px-3 py-2">
              <span className="text-neutral-300">{ch.channel}</span>
              <span className={ch.configured ? "text-emerald-400" : "text-amber-400"}>
                {ch.configured ? ch.mode : "unavailable"}{ch.note ? ` — ${ch.note}` : ""}
              </span>
            </div>
          ))}
          <div className="flex items-center justify-between rounded bg-neutral-900 px-3 py-2">
            <span className="text-neutral-300">Project execution</span>
            <button className={execStatus?.execution_disabled ? btnP : btn}
              onClick={() => toggleKill(!execStatus?.execution_disabled)}>
              {execStatus?.execution_disabled ? "Re-enable" : "Kill switch"}
            </button>
          </div>
          <AutonomyBudget pid={pid} />
        </div>
      )}
    </div>
  );
}

function PlanTab({ pid }: { pid: string }) {
  const [data, setData] = useState<{
    recommendations: { type: string; objective: string;
      audience_size: number; evidence: string;
      missing: string[]; previously_run: boolean }[];
    learnings: { title: string; insight: string }[];
    funnel: Record<string, number>;
  } | null>(null);
  useEffect(() => {
    campaignsApi.plan(pid).then(r => setData(r.data)).catch(() => {});
  }, [pid]);
  if (!data) return <div className="text-xs text-neutral-500">Loading plan…</div>;
  return <div className="space-y-2">
    <div className="text-xs text-neutral-400">
      {Object.entries(data.funnel).map(([k, v]) => `${k}:${v}`).join(" · ")}
    </div>
    {data.recommendations.map((r, i) => (
      <div key={i} className="rounded border border-neutral-800 bg-neutral-900/60 p-3 text-xs">
        <div className="font-medium text-neutral-200">{r.type} — {r.objective}</div>
        <div className="mt-1 text-neutral-400">audience ~{r.audience_size} · {r.evidence}</div>
        {r.missing.length > 0 && <div className="text-amber-400">missing: {r.missing.join(", ")}</div>}
        {r.previously_run && <div className="text-neutral-500">previously run</div>}
      </div>))}
    {data.learnings.length > 0 &&
      <div className="text-xs text-emerald-400">{data.learnings.length} learning records inform this plan</div>}
    {!data.recommendations.length && <div className="text-xs text-neutral-500">No recommendations.</div>}
  </div>;
}

function ApprovalsTab({ pid, campaigns, onChanged }: {
  pid: string; campaigns: Campaign[]; onChanged: () => void;
}) {
  const [items, setItems] = useState<CampaignApproval[]>([]);
  const load = useCallback(async () => {
    try { const r = await campaignsApi.approvals(pid); setItems(r.data.items); }
    catch { /* empty */ }
  }, [pid]);
  useEffect(() => { load(); }, [load]);
  const cmap = Object.fromEntries(campaigns.map(c => [c.id, c]));
  async function decide(aid: string, ok: boolean) {
    try { await campaignsApi.decideApproval(pid, aid, ok); await load(); onChanged(); }
    catch { /* noop */ }
  }
  async function revoke(aid: string) {
    try { await campaignsApi.revokeApproval(pid, aid); await load(); onChanged(); }
    catch { /* noop */ }
  }
  return <div className="space-y-2">
    {items.map(a => (
      <div key={a.id} className="rounded border border-neutral-800 bg-neutral-900/60 p-3 text-xs">
        <div className="flex justify-between">
          <span className="text-neutral-200">{cmap[a.campaign_id]?.name ?? a.campaign_id.slice(0, 8)}</span>
          <span className={a.status === "approved" ? "text-emerald-400" : a.status === "rejected" ? "text-red-400" : "text-amber-400"}>{a.status}</span>
        </div>
        <div className="mt-1 text-neutral-400">
          {a.action} · {a.channel} · max {a.max_recipients} recipients / {a.max_per_day} per day
          · expires {a.expires_at ? new Date(a.expires_at).toLocaleDateString() : "—"}
        </div>
        <div className="mt-2 flex gap-2">
          {a.status !== "approved" && <button className={btnP} onClick={() => decide(a.id, true)}>Approve</button>}
          {a.status === "approved" && <button className={btn} onClick={() => revoke(a.id)}>Revoke</button>}
          {!["rejected", "revoked"].includes(a.status) && <button className={btn} onClick={() => decide(a.id, false)}>Reject</button>}
        </div>
      </div>))}
    {!items.length && <div className="text-xs text-neutral-500">No approval records.</div>}
  </div>;
}

function AutonomyBudget({ pid }: { pid: string }) {
  const [lvl, setLvl] = useState("manual");
  const [budget, setBudget] = useState<Record<string, unknown>>({});
  useEffect(() => {
    campaignsApi.autonomy(pid).then(r =>
      setLvl(r.data.level >= 2 ? "supervised" : r.data.level === 1 ? "assisted" : "manual")).catch(() => {});
    campaignsApi.budget(pid).then(r => setBudget(r.data.budget ?? {})).catch(() => {});
  }, [pid]);
  const levels = ["manual", "assisted", "supervised", "bounded"];
  return <div className="mt-3 space-y-2 border-t border-neutral-800 pt-3">
    <div className="text-xs font-medium text-neutral-300">Autonomy</div>
    <div className="flex gap-1">{levels.map(l =>
      <button key={l} className={lvl === l ? btnP : btn}
        onClick={async () => { await campaignsApi.setAutonomy(pid, l); setLvl(l); }}>{l}</button>)}</div>
    <div className="text-[10px] text-neutral-500">Kill switch and approvals always apply.</div>
    <div className="text-xs font-medium text-neutral-300">Budget</div>
    <div className="flex gap-2">
      <input className={inp} type="number" placeholder="Daily limit"
        defaultValue={String(budget.daily_limit ?? "")} id="bd" />
      <input className={inp} type="number" placeholder="Monthly limit"
        defaultValue={String(budget.monthly_limit ?? "")} id="bm" />
      <button className={btn} onClick={async () => {
        await campaignsApi.setBudget(pid, {
          daily_limit: +((document.getElementById("bd") as HTMLInputElement).value || 0),
          monthly_limit: +((document.getElementById("bm") as HTMLInputElement).value || 0),
          paid_execution_enabled: false });
      }}>Save</button>
    </div>
  </div>;
}
