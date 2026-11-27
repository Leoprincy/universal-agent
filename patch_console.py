import io
p = r'C:\skyweb projects\personal\agents\apps\dashboard\src\components\CampaignsConsole.tsx'
s = io.open(p, encoding='utf-8').read()

# 1. extend tab union + tab list
s = s.replace(
  'const [tab, setTab] = useState<"overview" | "build" | "audience" |\n    "approvals" | "execution" | "settings">("overview");',
  'const [tab, setTab] = useState<"overview" | "plan" | "build" | "audience" |\n    "approvals" | "execution" | "settings">("overview");')
s = s.replace(
  '{(["overview", "build", "audience", "approvals", "execution",\n          "settings"] as const).map(t => (',
  '{(["overview", "plan", "build", "audience", "approvals", "execution",\n          "settings"] as const).map(t => (')

# 2. replace stub approvals tab with real components + plan tab
old_appr = '''      {tab === "approvals" && (
        <div className="space-y-2 text-xs text-neutral-400">
          <div>Select a campaign → Audience → Request approval, then decide here via API.
            Pending approvals are returned by the approvals endpoint; approval decisions
            require the approval ID.</div>
          {selected && <div className="text-neutral-300">Campaign: {selected.name} ({selected.status})</div>}
        </div>
      )}'''
new_tabs = '''      {tab === "plan" && <PlanTab pid={pid} />}
      {tab === "approvals" && <ApprovalsTab pid={pid} campaigns={campaigns} onChanged={load} />}'''
assert old_appr in s, 'approvals stub not found'
s = s.replace(old_appr, new_tabs)

# 3. add autonomy+budget into settings tab before closing
old_set = '''          <div className="flex items-center justify-between rounded bg-neutral-900 px-3 py-2">
            <span className="text-neutral-300">Project execution</span>
            <button className={execStatus?.execution_disabled ? btnP : btn}
              onClick={() => toggleKill(!execStatus?.execution_disabled)}>
              {execStatus?.execution_disabled ? "Re-enable" : "Kill switch"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}'''
new_set = old_set.replace('        </div>\n      )}\n    </div>\n  );\n}',
'''          <AutonomyBudget pid={pid} />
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
}''')
assert new_set != old_set
s = s.replace(old_set, new_set)
io.open(p, 'w', encoding='utf-8').write(s)
print('console patched')
