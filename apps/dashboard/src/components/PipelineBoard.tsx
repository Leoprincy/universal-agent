import { useCallback, useEffect, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleDashed,
  CircleX,
  LoaderCircle,
  OctagonX,
  Play,
  RefreshCw,
  ShieldAlert,
  Workflow,
} from "lucide-react";
import { pipelineApi } from "../lib/api";
import type { IntelligencePipelineRun, PipelineStep } from "../lib/api";
import type { Project } from "../types";

const RUN_STYLES: Record<string, string> = {
  pending: "bg-neutral-500/15 text-neutral-300 border-neutral-500/30",
  running: "bg-sky-500/15 text-sky-300 border-sky-500/30",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  partially_completed: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/30",
  cancelled: "bg-neutral-700/30 text-neutral-400 border-neutral-600/30",
};

function stepIcon(status: string) {
  if (status === "completed") return <CircleCheck size={14} className="text-emerald-400" />;
  if (status === "failed") return <CircleX size={14} className="text-rose-400" />;
  if (status === "running") return <LoaderCircle size={14} className="text-sky-400 spin" />;
  if (status === "skipped") return <CircleDashed size={14} className="text-neutral-600" />;
  return <CircleDashed size={14} className="text-neutral-500" />;
}

function StepRow({ step }: { step: PipelineStep }) {
  const [open, setOpen] = useState(false);
  const stats = step.stats ?? {};
  const statEntries = Object.entries(stats).filter(
    ([, v]) => typeof v === "number" || typeof v === "string" || typeof v === "boolean");
  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.02]">
      <button
        className="w-full text-left px-3 py-2 flex items-center gap-2.5 hover:bg-white/[0.03]"
        onClick={() => setOpen(!open)}
      >
        {stepIcon(step.status)}
        <span className="text-xs text-neutral-200 flex-1">{step.label}</span>
        <span className="text-[9px] uppercase text-neutral-500">{step.kind}</span>
        {step.sub_status && step.sub_status !== step.status && (
          <span className="text-[9px] text-neutral-500">sub: {step.sub_status}</span>
        )}
        <span className={`text-[9px] uppercase font-medium ${step.status === "failed" ? "text-rose-400" : step.status === "completed" ? "text-emerald-400" : "text-neutral-500"}`}>
          {step.status.replace(/_/g, " ")}
        </span>
        {open ? <ChevronDown size={12} className="text-neutral-600" /> : <ChevronRight size={12} className="text-neutral-600" />}
      </button>
      {open && (
        <div className="px-3 pb-3 pt-1 border-t border-white/5 text-[11px] flex flex-col gap-1.5">
          {step.run_id && <div className="text-neutral-500">sub-run <span className="font-mono text-neutral-400">{step.run_id}</span></div>}
          {step.error && <div className="text-rose-300">error: {step.error}</div>}
          {statEntries.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {statEntries.slice(0, 12).map(([k, v]) => (
                <span key={k} className="px-1.5 py-0.5 rounded bg-white/[0.04] text-neutral-400 text-[10px]">
                  {k.replace(/_/g, " ")}: <span className="text-neutral-200">{String(v)}</span>
                </span>
              ))}
            </div>
          )}
          {step.started_at && (
            <div className="text-[9px] text-neutral-600">
              {step.started_at.slice(0, 19).replace("T", " ")} → {step.finished_at ? step.finished_at.slice(0, 19).replace("T", " ") : "…"}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function PipelineBoard({
  projects,
  activeProjectId,
  onSelectProject,
}: {
  projects: Project[];
  activeProjectId: string;
  onSelectProject: (id: string) => void;
}) {
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? projects[0];
  const [runs, setRuns] = useState<IntelligencePipelineRun[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [detail, setDetail] = useState<IntelligencePipelineRun | null>(null);
  const [starting, setStarting] = useState(false);
  const [cancelling, setCancelling] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!activeProject) return;
    setLoading(true);
    setError(null);
    try {
      const res = await pipelineApi.list(activeProject.id);
      setRuns(res.items);
      setTotal(res.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load pipeline runs");
    } finally {
      setLoading(false);
    }
  }, [activeProject]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!runs.some((r) => r.status === "pending" || r.status === "running")) return;
    const t = setInterval(() => { void load(); }, 5000);
    return () => clearInterval(t);
  }, [runs, load]);

  const openRun = async (r: IntelligencePipelineRun) => {
    if (expanded === r.id) { setExpanded(null); setDetail(null); return; }
    setExpanded(r.id);
    try {
      setDetail(await pipelineApi.get(activeProject.id, r.id));
    } catch { setDetail(r); }
  };

  const startRun = async () => {
    if (!activeProject || starting) return;
    setStarting(true);
    setError(null);
    try {
      await pipelineApi.create(activeProject.id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to start pipeline");
    } finally {
      setStarting(false);
    }
  };

  const cancelRun = async (r: IntelligencePipelineRun) => {
    if (!activeProject || cancelling) return;
    setCancelling(r.id);
    try {
      await pipelineApi.cancel(activeProject.id, r.id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Cancel failed");
    } finally {
      setCancelling(null);
    }
  };

  if (!activeProject) {
    return <div className="p-8 text-center text-neutral-400">Select a project first.</div>;
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-end justify-between">
        <div>
          <div className="eyebrow"><span className="eyebrow-line" /> OPPORTUNITY INTELLIGENCE</div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2">
            Intelligence Pipeline<span className="heading-period">.</span>
          </h1>
          <p className="page-subtitle">
            One run coordinates discovery → constraints → pathways → validation → feasibility → decisions → experiment prep → learning → monitoring. Every step is a real Stage 13 engine run; failures are reported per step.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {projects.length > 1 && (
            <select
              className="bg-white/5 border border-white/10 rounded-lg px-3 py-1.5 text-xs text-white"
              value={activeProject.id}
              onChange={(e) => onSelectProject(e.target.value)}
              aria-label="Project"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id} className="bg-neutral-900 text-white">{p.name}</option>
              ))}
            </select>
          )}
          <button className="button" onClick={() => void load()}>
            <RefreshCw size={14} /> Refresh
          </button>
          <button className="button button-primary" onClick={startRun} disabled={starting}>
            {starting ? <LoaderCircle size={14} className="spin" /> : <Play size={14} />}
            {starting ? "Starting…" : "Run intelligence pipeline"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-2 text-xs text-rose-300 flex items-center gap-2">
          <ShieldAlert size={14} /> {error}
        </div>
      )}

      {loading && runs.length === 0 ? (
        <div className="p-8 text-center text-neutral-400 flex items-center justify-center gap-2">
          <LoaderCircle size={16} className="spin" /> Loading runs…
        </div>
      ) : runs.length === 0 ? (
        <div className="p-10 text-center rounded-xl border border-dashed border-white/15 bg-white/[0.02]">
          <Workflow size={24} className="mx-auto text-neutral-500 mb-2" />
          <p className="text-sm text-neutral-300 mb-1">No pipeline runs yet.</p>
          <p className="text-xs text-neutral-500">Start a run to execute the full Stage 13 intelligence chain for this project.</p>
        </div>
      ) : (
        <div className="flex flex-col gap-2">
          {runs.map((r) => {
            const isOpen = expanded === r.id;
            const d = isOpen ? detail : r;
            const steps = d?.steps ?? [];
            const done = steps.filter((s) => s.status === "completed").length;
            const failed = steps.filter((s) => s.status === "failed").length;
            return (
              <div key={r.id} className="rounded-xl border border-white/10 bg-white/[0.02] overflow-hidden">
                <button
                  className="w-full text-left px-4 py-3 flex items-center gap-3 hover:bg-white/[0.03] transition-colors"
                  onClick={() => void openRun(r)}
                >
                  <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[10px] font-medium ${RUN_STYLES[r.status] ?? RUN_STYLES.pending}`}>
                    {r.status.replace(/_/g, " ")}
                  </span>
                  <div className="flex-1 min-w-0">
                    <div className="text-sm font-semibold text-white font-mono">{r.id.slice(0, 8)}</div>
                    <div className="text-[11px] text-neutral-500">
                      {r.created_at.slice(0, 19).replace("T", " ")}
                      {steps.length > 0 && ` · ${done}/${steps.length} steps`}
                      {failed > 0 && ` · ${failed} failed`}
                      {r.error ? ` · ${r.error.slice(0, 80)}` : ""}
                    </div>
                  </div>
                  {(r.status === "pending" || r.status === "running") && (
                    <span
                      role="button"
                      tabIndex={0}
                      className="text-neutral-500 hover:text-rose-400"
                      onClick={(e) => { e.stopPropagation(); void cancelRun(r); }}
                      title="Cancel run"
                    >
                      {cancelling === r.id ? <LoaderCircle size={14} className="spin" /> : <OctagonX size={14} />}
                    </span>
                  )}
                  {isOpen ? <ChevronDown size={16} className="text-neutral-500" /> : <ChevronRight size={16} className="text-neutral-500" />}
                </button>

                {isOpen && (
                  <div className="px-4 pb-4 pt-1 border-t border-white/5 flex flex-col gap-1.5">
                    {steps.length === 0 ? (
                      <div className="text-[11px] text-neutral-500 py-2">Waiting for step records…</div>
                    ) : (
                      steps.map((s) => <StepRow key={s.key} step={s} />)
                    )}
                    {d?.stats && typeof d.stats === "object" && "monitoring" in (d.stats as Record<string, unknown>) && (
                      <div className="text-[10px] text-neutral-600 pt-1">
                        Monitoring: {JSON.stringify((d.stats as Record<string, unknown>).monitoring)}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      <div className="text-[10px] text-neutral-600">{total} pipeline run(s)</div>
    </div>
  );
}
