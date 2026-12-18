import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import type { Project } from "../types";

const base = (p: string) => `/api/v1/projects/${p}/workspace`;

type Conv = { id: string; title: string };
type Msg = {
  id: string; role: string; content: string;
  steps?: { tool: string; status: string; count?: number; error?: string }[];
  results?: Record<string, unknown>[];
};
type Mem = { id: string; note: string };

const SLASHES = ["/prospects", "/research", "/pipeline", "/jobs",
  "/approvals", "/files", "/loops", "/learnings", "/stats", "/ops",
  "/remember", "/forget", "/summary"];

export function Workspace({ project }: { project: Project }) {
  const pid = project.id;
  const [convs, setConvs] = useState<Conv[]>([]);
  const [convId, setConvId] = useState<string>("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [memory, setMemory] = useState<Mem[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<Record<string, unknown>[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [showSlash, setShowSlash] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    try {
      const [c, m] = await Promise.all([
        api.get<{ conversations: Conv[] }>(`${base(pid)}/conversations`),
        api.get<{ memory: Mem[] }>(`${base(pid)}/memory`),
      ]);
      setConvs(c.conversations ?? []);
      setMemory(m.memory ?? []);
      setErr(null);
    } catch (e) { setErr(e instanceof Error ? e.message : "load failed"); }
  }, [pid]);

  useEffect(() => { void load(); }, [load]);

  const loadMsgs = useCallback(async (id: string) => {
    if (!id) { setMsgs([]); return; }
    const r = await api.get<{ messages: Msg[] }>(
      `${base(pid)}/conversations/${id}/messages`);
    setMsgs(r.messages ?? []);
  }, [pid]);

  useEffect(() => { void loadMsgs(convId); }, [convId, loadMsgs]);
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  const send = async () => {
    const text = input.trim();
    if (!text || busy) return;
    setInput(""); setBusy(true); setErr(null);
    // optimistic user message
    setMsgs(ms => [...ms, { id: `tmp-${Date.now()}`, role: "user", content: text }]);
    try {
      const r = await api.post<{
        reply: string; steps: Msg["steps"]; results: Record<string, unknown>[];
        conversation_id: string;
      }>(`${base(pid)}/chat`, { message: text, conversation_id: convId || null });
      setConvId(r.conversation_id);
      setMsgs(ms => [...ms, {
        id: `a-${Date.now()}`, role: "assistant", content: r.reply,
        steps: r.steps, results: r.results,
      }]);
      setResults(r.results ?? []);
      void load();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "chat failed");
      setMsgs(ms => ms.slice(0, -1));
    } finally { setBusy(false); }
  };

  const newChat = async () => {
    const r = await api.post<{ conversation: Conv }>(
      `${base(pid)}/conversations`, {});
    setConvId(r.conversation.id);
    setMsgs([]); setResults([]);
    void load();
  };

  const forget = async (id: string) => {
    await api.post(`${base(pid)}/memory/forget`, { memory_id: id });
    void load();
  };

  const filteredSlashes = SLASHES.filter(s => s.startsWith(input.split(" ")[0] ?? ""));

  return (
    <div className="grid grid-cols-[220px_1fr_320px] gap-3 h-[calc(100vh-140px)]">
      {/* Left pane */}
      <div className="flex flex-col gap-2 overflow-auto">
        <button onClick={() => void newChat()}
          className="bg-neutral-700 rounded px-2 py-1 text-sm">+ New chat</button>
        <div className="text-xs text-neutral-500 uppercase">Conversations</div>
        {convs.map(c => (
          <button key={c.id} onClick={() => setConvId(c.id)}
            className={`text-left text-sm rounded px-2 py-1 truncate ${convId === c.id ? "bg-neutral-700" : "bg-neutral-900 hover:bg-neutral-800"}`}>
            {c.title}
          </button>
        ))}
        <div className="text-xs text-neutral-500 uppercase mt-2">Memory ({memory.length})</div>
        {memory.map(m => (
          <div key={m.id} className="bg-neutral-900 rounded px-2 py-1 text-xs flex justify-between gap-1">
            <span className="truncate">{m.note}</span>
            <button onClick={() => void forget(m.id)} className="text-red-400 shrink-0">×</button>
          </div>
        ))}
      </div>

      {/* Center pane */}
      <div className="flex flex-col bg-neutral-900 rounded overflow-hidden">
        <div className="flex-1 overflow-auto p-3 space-y-3">
          {msgs.map(m => (
            <div key={m.id} className={m.role === "user" ? "text-right" : ""}>
              <div className={`inline-block max-w-[85%] rounded px-3 py-2 text-sm text-left ${
                m.role === "user" ? "bg-blue-900/40" : "bg-neutral-800"}`}>
                <div className="whitespace-pre-wrap">{m.content}</div>
                {m.steps && m.steps.length > 0 && (
                  <details className="mt-2 text-xs text-neutral-400">
                    <summary>Steps ({m.steps.length})</summary>
                    <ul className="mt-1 space-y-0.5">
                      {m.steps.map((s, i) => (
                        <li key={i}>
                          {s.status === "ok" ? "✓" : s.status === "error" ? "✗" : s.status === "approval_required" ? "⏸" : "…"}
                          {" "}{s.tool}{s.count != null ? ` (${s.count})` : ""}{s.error ? ` — ${s.error}` : ""}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </div>
          ))}
          {busy && <div className="text-sm text-neutral-500">Working…</div>}
          <div ref={bottomRef} />
        </div>
        <div className="border-t border-neutral-800 p-2 relative">
          {showSlash && input.startsWith("/") && (
            <div className="absolute bottom-full mb-1 bg-neutral-800 rounded shadow-lg w-56">
              {filteredSlashes.map(s => (
                <button key={s}
                  onClick={() => { setInput(s + " "); setShowSlash(false); }}
                  className="block w-full text-left px-3 py-1 text-sm hover:bg-neutral-700">{s}</button>
              ))}
            </div>
          )}
          <div className="flex gap-2">
            <input value={input}
              onChange={e => { setInput(e.target.value); setShowSlash(e.target.value.startsWith("/")); }}
              onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }}
              placeholder="Ask UGA… (try /prospects or 'what is waiting for approval?')"
              className="flex-1 bg-neutral-800 rounded px-3 py-2 text-sm outline-none" />
            <button onClick={() => void send()} disabled={busy}
              className="bg-blue-700 rounded px-4 py-2 text-sm disabled:opacity-50">Send</button>
          </div>
        </div>
      </div>

      {/* Right pane — results */}
      <div className="overflow-auto space-y-2">
        <div className="text-xs text-neutral-500 uppercase">Results</div>
        {err && <div className="text-sm text-red-400">{err}</div>}
        {results.map((r, i) => (
          <ResultCard key={i} r={r} pid={pid} />
        ))}
        {!results.length && <div className="text-sm text-neutral-600">Tool results appear here.</div>}
      </div>
    </div>
  );
}

function ResultCard({ r, pid }: { r: Record<string, unknown>; pid: string }) {
  const tool = String(r.tool ?? "");
  const res = (r.result ?? {}) as Record<string, unknown>;
  const [pinned, setPinned] = useState(false);
  if (res.requires_approval) {
    return (
      <div className="bg-amber-900/30 border border-amber-700 rounded p-3 text-sm">
        <div className="font-medium">⚠ Approval required: {tool}</div>
        <div className="text-neutral-400 text-xs mt-1">{String(res.hint ?? "")}</div>
        <div className="text-xs text-neutral-500 mt-2">Approve via the existing approvals flow — the agent never executes writes directly.</div>
      </div>
    );
  }
  if (res.error) {
    return <div className="bg-red-900/30 border border-red-800 rounded p-3 text-sm text-red-300">{tool}: {String(res.error)}</div>;
  }
  const exportCsv = () => {
    const rows = (res.prospects ?? res.records ?? res.jobs ?? res.campaigns ?? []) as Record<string, unknown>[];
    if (!rows.length) return;
    const keys = Object.keys(rows[0]);
    const csvText = [keys.join(","), ...rows.map(x => keys.map(k => JSON.stringify(x[k] ?? "")).join(","))].join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csvText], { type: "text/csv" }));
    a.download = `${tool}.csv`; a.click();
  };
  return (
    <div className={`bg-neutral-900 rounded p-3 text-sm ${pinned ? "ring-1 ring-blue-500" : ""}`}>
      <div className="flex justify-between items-center mb-1">
        <span className="font-medium text-neutral-300">{tool}</span>
        <span className="flex gap-1">
          <button onClick={() => setPinned(p => !p)} className="text-xs text-neutral-500">{pinned ? "📌" : "pin"}</button>
          <button onClick={exportCsv} className="text-xs text-neutral-500">CSV</button>
        </span>
      </div>
      <ResultBody res={res} pid={pid} />
    </div>
  );
}

function ResultBody({ res, pid }: { res: Record<string, unknown>; pid: string }) {
  const prospects = res.prospects as Record<string, unknown>[] | undefined;
  if (prospects) {
    return (
      <table className="w-full text-xs">
        <thead><tr className="text-neutral-500 text-left">
          <th className="py-1">Name</th><th>Score</th><th>Industry</th>
        </tr></thead>
        <tbody>
          {prospects.slice(0, 15).map((p, i) => (
            <tr key={i} className="border-t border-neutral-800">
              <td className="py-1">{String(p.name ?? "")}</td>
              <td>{String(p.score ?? "—")}</td>
              <td className="text-neutral-400">{String(p.industry ?? "")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  const content = res.content as string | undefined;
  if (content) {
    return <pre className="text-xs whitespace-pre-wrap max-h-64 overflow-auto text-neutral-300">{content.slice(0, 3000)}</pre>;
  }
  const items = res.items as Record<string, unknown>[] | undefined;
  if (items) {
    return <div className="text-xs text-neutral-300">{items.slice(0, 20).map(i => String(i.name)).join(", ") || "(empty)"}</div>;
  }
  const jobs = res.jobs as Record<string, unknown>[] | undefined;
  if (jobs) {
    return <div className="text-xs">{jobs.slice(0, 10).map(j => `${j.type} [${j.status}]`).join("\n")}</div>;
  }
  const counts = res.counts as Record<string, number> | undefined;
  if (counts) {
    return <div className="text-xs">{Object.entries(counts).map(([k, v]) => `${k}: ${v}`).join(" · ")}</div>;
  }
  return <pre className="text-xs text-neutral-400 whitespace-pre-wrap max-h-48 overflow-auto">{JSON.stringify(res, null, 1).slice(0, 2000)}</pre>;
}
