import { useCallback, useEffect, useState } from "react";
import { crmApi, listProspects } from "../lib/api";
import type {
  CrmContact, CrmDraft, CrmFollowup, CrmInteraction, CrmOrg,
  CrmStats, RelationshipSummary,
} from "../lib/api";
import type { Project, Prospect } from "../types";

const NEXT: Record<string, string[]> = {
  new: ["qualified", "lost"], qualified: ["contacted", "lost", "new"],
  contacted: ["engaged", "lost", "qualified"],
  engaged: ["converted", "lost", "contacted"],
  converted: ["lost"], lost: ["qualified", "new"],
};

const inp = "w-full rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-sm text-neutral-200";
const btn = "rounded border border-neutral-600 px-2 py-1 text-xs text-neutral-300 hover:bg-neutral-800";
const btnP = "rounded border border-emerald-600/50 bg-emerald-600/10 px-2 py-1 text-xs text-emerald-300 hover:bg-emerald-600/20";

function fmt(d?: string | null) {
  return d ? new Date(d).toLocaleString() : "—";
}

export function CrmConsole({ project }: { project: Project }) {
  const pid = project.id;
  const [stats, setStats] = useState<CrmStats | null>(null);
  const [prospects, setProspects] = useState<Prospect[]>([]);
  const [orgs, setOrgs] = useState<CrmOrg[]>([]);
  const [contacts, setContacts] = useState<CrmContact[]>([]);
  const [followups, setFollowups] = useState<CrmFollowup[]>([]);
  const [drafts, setDrafts] = useState<CrmDraft[]>([]);
  const [interactions, setInteractions] = useState<CrmInteraction[]>([]);
  const [selected, setSelected] = useState<Prospect | null>(null);
  const [rel, setRel] = useState<RelationshipSummary | null>(null);
  const [tab, setTab] = useState<"pipeline" | "orgs" | "contacts" |
    "followups" | "drafts" | "activity">("pipeline");
  const [err, setErr] = useState("");
  const [ixForm, setIxForm] = useState({ type: "note", direction: "internal",
    summary: "", occurred_at: new Date().toISOString().slice(0, 16) });
  const [orgForm, setOrgForm] = useState({ name: "", website: "",
    industry: "", geography: "" });
  const [contactForm, setContactForm] = useState({ name: "", role: "",
    email: "", organization_id: "" });

  const load = useCallback(async () => {
    try {
      const [st, pr, og, ct, fu, dr, ia] = await Promise.all([
        crmApi.stats(pid),
        listProspects(pid, { limit: "100" }),
        crmApi.orgs(pid),
        crmApi.contacts(pid),
        crmApi.followups(pid, "pending"),
        crmApi.drafts(pid),
        crmApi.interactions(pid, {}),
      ]);
      setStats(st.data); setProspects(pr.items ?? []);
      setOrgs(og.data.items); setContacts(ct.data.items);
      setFollowups(fu.data.items); setDrafts(dr.data.items);
      setInteractions(ia.data.items);
      setErr("");
    } catch (e) { setErr(e instanceof Error ? e.message : "load failed"); }
  }, [pid]);

  useEffect(() => { load(); }, [load]);

  async function transition(prospectId: string, to: string) {
    try {
      await crmApi.lifecycle(pid, prospectId, to, "manual");
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "transition failed"); }
  }

  async function openProspect(p: Prospect) {
    setSelected(p);
    try {
      const r = await crmApi.relationship(pid, p.id);
      setRel(r.data);
    } catch { setRel(null); }
  }

  async function addInteraction() {
    if (!selected || !ixForm.summary.trim()) return;
    try {
      await crmApi.createInteraction(pid, {
        prospect_id: selected.id,
        interaction_type: ixForm.type, direction: ixForm.direction,
        occurred_at: new Date(ixForm.occurred_at).toISOString(),
        summary: ixForm.summary, source: "manual",
      });
      setIxForm({ ...ixForm, summary: "" });
      await load();
      const r = await crmApi.relationship(pid, selected.id);
      setRel(r.data);
    } catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function genFollowups() {
    try { await crmApi.generateFollowups(pid); await load(); }
    catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function genDraft(type: string) {
    if (!selected) return;
    try {
      await crmApi.generateDraft(pid, selected.id, type);
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function addOrg() {
    if (!orgForm.name.trim()) return;
    try {
      await crmApi.createOrg(pid, { ...orgForm, org_type: "organization" });
      setOrgForm({ name: "", website: "", industry: "", geography: "" });
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function addContact() {
    if (!contactForm.name.trim()) return;
    try {
      await crmApi.createContact(pid, {
        ...contactForm,
        organization_id: contactForm.organization_id || undefined,
      });
      setContactForm({ name: "", role: "", email: "",
        organization_id: "" });
      await load();
    } catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  async function setFollowupStatus(id: string, status: string) {
    try { await crmApi.updateFollowup(pid, id, { status }); await load(); }
    catch (e) { setErr(e instanceof Error ? e.message : "failed"); }
  }

  const lc = stats?.by_lifecycle ?? {};
  return (
    <div className="space-y-4">
      {err && <div className="rounded border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">{err}</div>}
      {/* Stats strip */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {[
          ["Prospects", stats?.total_prospects ?? "…"],
          ["Qualified+", (lc.qualified ?? 0) + (lc.contacted ?? 0) + (lc.engaged ?? 0) + (lc.converted ?? 0)],
          ["Engaged", lc.engaged ?? 0],
          ["Converted", stats?.conversions ?? 0],
          ["Pending FU", stats?.pending_followups ?? 0],
        ].map(([k, v]) => (
          <div key={k} className="rounded border border-neutral-800 bg-neutral-900/60 px-3 py-2">
            <div className="text-[10px] uppercase text-neutral-500">{k}</div>
            <div className="text-lg font-semibold text-neutral-100">{v}</div>
          </div>
        ))}
      </div>

      <div className="flex gap-1 border-b border-neutral-800">
        {(["pipeline", "orgs", "contacts", "followups", "drafts",
          "activity"] as const).map(t => (
          <button key={t} onClick={() => setTab(t)}
            className={`px-3 py-1.5 text-xs capitalize ${tab === t ? "border-b-2 border-emerald-500 text-emerald-300" : "text-neutral-400"}`}>
            {t}
          </button>
        ))}
      </div>

      {tab === "pipeline" && (
        <div className="grid gap-3 lg:grid-cols-3">
          <div className="lg:col-span-2 space-y-2">
            {prospects.map(p => (
              <div key={p.id}
                className={`rounded border px-3 py-2 cursor-pointer ${selected?.id === p.id ? "border-emerald-500/50 bg-emerald-500/5" : "border-neutral-800 bg-neutral-900/60"}`}
                onClick={() => openProspect(p)}>
                <div className="flex items-center justify-between">
                  <span className="text-sm text-neutral-200 truncate">{p.name}</span>
                  <span className="text-[10px] text-neutral-500">{p.lifecycle_status ?? "new"}</span>
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-1">
                  <span className="text-[10px] text-neutral-500">score {p.qualification_score ?? "—"}</span>
                  {(() => {
                    const meta = p.metadata as Record<string, unknown> | undefined;
                    const entity = meta?.entity as Record<string, unknown> | undefined;
                    const classification = entity?.classification;
                    return classification ? (
                      <span className="rounded border border-sky-500/30 px-1 text-[9px] text-sky-400">
                        {String(classification).replace(/_/g, " ")}
                      </span>
                    ) : null;
                  })()}
                  {(NEXT[p.lifecycle_status ?? "new"] ?? []).map(to => (
                    <button key={to} className={btn}
                      onClick={e => { e.stopPropagation(); transition(p.id, to); }}>
                      →{to}
                    </button>
                  ))}
                </div>
              </div>
            ))}
            {!prospects.length && <div className="text-xs text-neutral-500">No prospects yet — run Lead Intelligence discovery first.</div>}
          </div>
          <div className="space-y-3">
            {selected && rel && (
              <div className="rounded border border-neutral-800 bg-neutral-900/60 p-3 text-xs space-y-2">
                <div className="font-medium text-neutral-200">{rel.prospect_name}</div>
                <div className="text-neutral-400">
                  stage: <b className="text-neutral-200">{rel.lifecycle_status}</b> ·
                  engagement: <b className="text-neutral-200">{rel.engagement_level}</b> ·
                  identity: <b className="text-neutral-200">{rel.identity_classification ?? "unknown"}</b>
                  {rel.identity_confidence != null && ` (${Math.round(rel.identity_confidence*100)}%)`}
                </div>
                {rel.missing_info.length > 0 && (
                  <div className="text-amber-400/80">missing: {rel.missing_info.join(", ")}</div>)}
                {rel.risks.length > 0 && (
                  <div className="text-red-400/80">risks: {rel.risks.join(", ")}</div>)}
                {rel.recommended_action && (
                  <div className="text-emerald-400/80">next: {rel.recommended_action}</div>)}
                <div className="flex flex-wrap gap-1 pt-1">
                  {["intro","followup","meeting","partnership","reengagement","product"].map(t => (
                    <button key={t} className={btnP} onClick={() => genDraft(t)}>
                      draft:{t}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {selected && (
              <div className="rounded border border-neutral-800 bg-neutral-900/60 p-3 space-y-2">
                <div className="text-xs font-medium text-neutral-300">Log interaction</div>
                <select className={inp} value={ixForm.type}
                  onChange={e => setIxForm({ ...ixForm, type: e.target.value })}>
                  {["note","email","call","meeting","message","followup","demo","partnership","other"].map(t =>
                    <option key={t} value={t}>{t}</option>)}
                </select>
                <select className={inp} value={ixForm.direction}
                  onChange={e => setIxForm({ ...ixForm, direction: e.target.value })}>
                  {["internal","inbound","outbound"].map(d =>
                    <option key={d} value={d}>{d}</option>)}
                </select>
                <input className={inp} type="datetime-local" value={ixForm.occurred_at}
                  onChange={e => setIxForm({ ...ixForm, occurred_at: e.target.value })} />
                <textarea className={inp} rows={2} placeholder="Summary"
                  value={ixForm.summary}
                  onChange={e => setIxForm({ ...ixForm, summary: e.target.value })} />
                <button className={btnP} onClick={addInteraction}>Save interaction</button>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "orgs" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input className={`${inp} max-w-xs`} placeholder="Org name"
              value={orgForm.name}
              onChange={e => setOrgForm({ ...orgForm, name: e.target.value })} />
            <input className={`${inp} max-w-xs`} placeholder="Website"
              value={orgForm.website}
              onChange={e => setOrgForm({ ...orgForm, website: e.target.value })} />
            <input className={`${inp} max-w-[10rem]`} placeholder="Industry"
              value={orgForm.industry}
              onChange={e => setOrgForm({ ...orgForm, industry: e.target.value })} />
            <input className={`${inp} max-w-[10rem]`} placeholder="Geography"
              value={orgForm.geography}
              onChange={e => setOrgForm({ ...orgForm, geography: e.target.value })} />
            <button className={btnP} onClick={addOrg}>Add org</button>
          </div>
          {orgs.map(o => (
            <div key={o.id} className="flex items-center justify-between rounded border border-neutral-800 bg-neutral-900/60 px-3 py-2 text-xs">
              <div>
                <span className="text-neutral-200">{o.name}</span>
                <span className="ml-2 text-neutral-500">{o.org_type} · {o.verification_status}</span>
                {o.website && <span className="ml-2 text-sky-400">{o.website}</span>}
              </div>
              <span className="text-neutral-500">{o.contact_count} contacts</span>
            </div>
          ))}
          {!orgs.length && <div className="text-xs text-neutral-500">No organizations yet.</div>}
        </div>
      )}

      {tab === "contacts" && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            <input className={`${inp} max-w-xs`} placeholder="Name"
              value={contactForm.name}
              onChange={e => setContactForm({ ...contactForm, name: e.target.value })} />
            <input className={`${inp} max-w-xs`} placeholder="Role"
              value={contactForm.role}
              onChange={e => setContactForm({ ...contactForm, role: e.target.value })} />
            <input className={`${inp} max-w-xs`} placeholder="Email (only if known)"
              value={contactForm.email}
              onChange={e => setContactForm({ ...contactForm, email: e.target.value })} />
            <select className={`${inp} max-w-xs`} value={contactForm.organization_id}
              onChange={e => setContactForm({ ...contactForm, organization_id: e.target.value })}>
              <option value="">— no org —</option>
              {orgs.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}
            </select>
            <button className={btnP} onClick={addContact}>Add contact</button>
          </div>
          {contacts.map(c => (
            <div key={c.id} className="rounded border border-neutral-800 bg-neutral-900/60 px-3 py-2 text-xs">
              <span className="text-neutral-200">{c.name}</span>
              {c.role && <span className="ml-2 text-neutral-500">{c.role}</span>}
              {c.organization_name && <span className="ml-2 text-sky-400">@ {c.organization_name}</span>}
              {c.email && <span className="ml-2 text-neutral-400">{c.email}</span>}
              <span className="ml-2 text-neutral-600">{c.verification_status}</span>
            </div>
          ))}
          {!contacts.length && <div className="text-xs text-neutral-500">No contacts yet — add manually; UGA never invents contact details.</div>}
        </div>
      )}

      {tab === "followups" && (
        <div className="space-y-2">
          <button className={btnP} onClick={genFollowups}>Generate recommendations</button>
          {followups.map(f => (
            <div key={f.id} className="flex items-center justify-between rounded border border-neutral-800 bg-neutral-900/60 px-3 py-2 text-xs">
              <div>
                <span className="text-neutral-200">{f.action}</span>
                <span className="ml-2 text-neutral-500">{f.priority} · {f.source}</span>
                {f.due_at && <span className="ml-2 text-amber-400">due {fmt(f.due_at)}</span>}
              </div>
              <div className="flex gap-1">
                <button className={btn} onClick={() => setFollowupStatus(f.id, "completed")}>done</button>
                <button className={btn} onClick={() => setFollowupStatus(f.id, "dismissed")}>dismiss</button>
              </div>
            </div>
          ))}
          {!followups.length && <div className="text-xs text-neutral-500">No pending follow-ups.</div>}
        </div>
      )}

      {tab === "drafts" && (
        <div className="space-y-2">
          {drafts.map(d => (
            <div key={d.id} className="rounded border border-neutral-800 bg-neutral-900/60 p-3 text-xs space-y-1">
              <div className="flex justify-between">
                <span className="text-neutral-200">{d.subject ?? d.draft_type}</span>
                <span className="text-neutral-500">{d.generation_source} · {d.status}</span>
              </div>
              <pre className="whitespace-pre-wrap text-neutral-400 font-sans">{d.body}</pre>
            </div>
          ))}
          {!drafts.length && <div className="text-xs text-neutral-500">No drafts — generate from a prospect's relationship view.</div>}
        </div>
      )}

      {tab === "activity" && (
        <div className="space-y-2">
          {interactions.map(i => (
            <div key={i.id} className="rounded border border-neutral-800 bg-neutral-900/60 px-3 py-2 text-xs">
              <span className="text-neutral-500">{fmt(i.occurred_at)}</span>
              <span className="ml-2 rounded bg-neutral-800 px-1 text-neutral-400">{i.interaction_type}</span>
              <span className="ml-2 text-neutral-200">{i.summary}</span>
              {i.outcome && <span className="ml-2 text-emerald-400">→ {i.outcome}</span>}
            </div>
          ))}
          {!interactions.length && <div className="text-xs text-neutral-500">No interactions recorded.</div>}
        </div>
      )}
    </div>
  );
}
