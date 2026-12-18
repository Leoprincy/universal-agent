import { useCallback, useEffect, useState } from "react";
import { conversationsApi } from "../lib/api";
import type { Project } from "../types";

type Thread = Record<string, unknown>;
type Msg = Record<string, unknown>;

export function ConversationsConsole({ project }: { project: Project }) {
  const pid = project.id;
  const [tab, setTab] = useState<"threads" | "drafts" | "unmatched" | "inbox">("threads");
  const [threads, setThreads] = useState<Thread[]>([]);
  const [drafts, setDrafts] = useState<Msg[]>([]);
  const [unmatched, setUnmatched] = useState<Msg[]>([]);
  const [inbox, setInbox] = useState<Record<string, unknown> | null>(null);
  const [settings, setSettings] = useState<Record<string, unknown> | null>(null);
  const [openThread, setOpenThread] = useState<string | null>(null);
  const [threadMsgs, setThreadMsgs] = useState<Msg[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [t, d, u, i, s] = await Promise.all([
        conversationsApi.threads(pid),
        conversationsApi.drafts(pid),
        conversationsApi.unmatched(pid),
        conversationsApi.inbox(pid),
        conversationsApi.settings(pid),
      ]);
      setThreads((t as { threads: Thread[] }).threads ?? []);
      setDrafts((d as { drafts: Msg[] }).drafts ?? []);
      setUnmatched((u as { messages: Msg[] }).messages ?? []);
      setInbox(i as Record<string, unknown>);
      setSettings((s as { settings: Record<string, unknown> }).settings ?? null);
      setErr(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "load failed");
    }
  }, [pid]);

  useEffect(() => { void load(); }, [load]);

  const open = async (id: string) => {
    setOpenThread(id);
    const r = await conversationsApi.thread(pid, id);
    setThreadMsgs((r as { messages: Msg[] }).messages ?? []);
  };

  const act = async (fn: () => Promise<unknown>) => {
    try { await fn(); await load(); }
    catch (e) { setErr(e instanceof Error ? e.message : "action failed"); }
  };

  const mode = String(settings?.reply_mode ?? "draft_only");
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        {(["threads", "drafts", "unmatched", "inbox"] as const).map(t => (
          <button key={t} onClick={() => setTab(t)}
            className={`px-3 py-1 rounded text-sm ${tab === t ? "bg-neutral-700 text-white" : "bg-neutral-800 text-neutral-300"}`}>
            {t}{t === "drafts" && drafts.length ? ` (${drafts.length})` : ""}
          </button>
        ))}
        <select value={mode} onChange={e => void act(() => conversationsApi.setReplyMode(pid, e.target.value))}
          className="ml-auto bg-neutral-800 text-sm rounded px-2 py-1">
          <option value="draft_only">draft_only</option>
          <option value="auto_low_risk">auto_low_risk</option>
          <option value="off">off</option>
        </select>
        <button onClick={() => void act(() => conversationsApi.pollNow(pid))}
          className="bg-neutral-700 text-sm rounded px-2 py-1">Poll inbox</button>
      </div>
      {err && <div className="text-sm text-red-400">{err}</div>}

      {tab === "threads" && (
        <div className="space-y-1">
          {threads.map(t => (
            <button key={String(t.id)} onClick={() => void open(String(t.id))}
              className="w-full text-left bg-neutral-900 rounded p-2 text-sm hover:bg-neutral-800">
              <div className="flex justify-between">
                <span>{String(t.prospect_address ?? "")}</span>
                <span className="text-neutral-500">{String(t.status ?? "")}</span>
              </div>
              <div className="text-neutral-400 truncate">{String(t.subject ?? "")}</div>
            </button>
          ))}
          {!threads.length && <div className="text-sm text-neutral-500">No threads yet.</div>}
        </div>
      )}

      {tab === "drafts" && drafts.map(d => (
        <div key={String(d.id)} className="bg-neutral-900 rounded p-3 text-sm space-y-2">
          <div className="flex justify-between">
            <span className="font-medium">{String(d.subject ?? "(no subject)")}</span>
            <span className="text-neutral-500">to {String(d.to_address ?? "")}</span>
          </div>
          <pre className="whitespace-pre-wrap text-neutral-300 text-xs max-h-40 overflow-auto">{String(d.body_text ?? "")}</pre>
          <div className="flex gap-2">
            <button onClick={() => void act(() => conversationsApi.approveDraft(pid, String(d.id)))}
              className="bg-green-700 rounded px-2 py-1 text-xs">Approve &amp; send</button>
            <button onClick={() => void act(() => conversationsApi.rejectDraft(pid, String(d.id)))}
              className="bg-red-800 rounded px-2 py-1 text-xs">Reject</button>
          </div>
        </div>
      ))}
      {tab === "drafts" && !drafts.length && <div className="text-sm text-neutral-500">No pending reply drafts.</div>}

      {tab === "unmatched" && unmatched.map(m => (
        <div key={String(m.id)} className="bg-neutral-900 rounded p-3 text-sm">
          <div className="text-neutral-400">{String(m.from_address ?? "")} — {String(m.subject ?? "")}</div>
          <div className="text-neutral-500 text-xs">Unmatched inbound — the agent will not reply.</div>
        </div>
      ))}
      {tab === "unmatched" && !unmatched.length && <div className="text-sm text-neutral-500">No unmatched mail.</div>}

      {tab === "inbox" && inbox && (
        <div className="bg-neutral-900 rounded p-3 text-sm space-y-1">
          <div>configured: {String(inbox.configured)}</div>
          <div>host: {String(inbox.host ?? "—")} folder: {String(inbox.folder ?? "—")}</div>
          <div>last poll: {String(inbox.last_poll_at ?? "never")} ({String(inbox.last_status ?? "—")})</div>
          {inbox.last_error ? <div className="text-red-400">{String(inbox.last_error)}</div> : null}
          <div>fetched: {String(inbox.messages_fetched ?? 0)} failures: {String(inbox.consecutive_failures ?? 0)}</div>
        </div>
      )}

      {openThread && (
        <div className="bg-neutral-900 rounded p-3 text-sm space-y-2 max-h-96 overflow-auto">
          <div className="flex justify-between">
            <span className="font-medium">Thread</span>
            <button onClick={() => setOpenThread(null)} className="text-neutral-500">close</button>
          </div>
          {threadMsgs.map(m => (
            <div key={String(m.id)} className={`border-l-2 pl-2 ${m.direction === "inbound" ? "border-blue-500" : "border-green-600"}`}>
              <div className="text-xs text-neutral-500">
                {String(m.direction)} · {String(m.from_address ?? m.to_address ?? "")} · {String(m.classification ?? "")}
                {m.requires_human ? " · ⚠ human required" : ""}
              </div>
              <div className="text-neutral-300 whitespace-pre-wrap text-xs">{String(m.body_text ?? "").slice(0, 800)}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
