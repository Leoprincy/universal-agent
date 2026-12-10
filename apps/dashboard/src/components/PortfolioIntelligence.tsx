import { useEffect, useState } from "react";
import {
  getOrchestrationControl,
  getOrchestrationRuns,
  getPortfolioAssessment,
  getPortfolioOverview,
  getPortfolioPatterns,
  getPortfolioRecommendations,
  getSharedKnowledge,
} from "../lib/api";

type LoadState = "loading" | "ready" | "error";

interface SectionProps {
  title: string;
  state: LoadState;
  error?: string | null;
  children: React.ReactNode;
  empty?: boolean;
  emptyText?: string;
}

function Section({ title, state, error, children, empty, emptyText }: SectionProps) {
  return (
    <section className="panel" style={{ marginBottom: 16 }}>
      <h3 style={{ marginTop: 0 }}>{title}</h3>
      {state === "loading" && <p className="muted">Loading…</p>}
      {state === "error" && <p className="error">{error ?? "Failed to load"}</p>}
      {state === "ready" && empty && <p className="muted">{emptyText ?? "No data"}</p>}
      {state === "ready" && !empty && children}
    </section>
  );
}

function asArray(v: unknown): Array<Record<string, unknown>> {
  return Array.isArray(v) ? (v as Array<Record<string, unknown>>) : [];
}

export default function PortfolioIntelligence() {
  const [overview, setOverview] = useState<LoadState>("loading");
  const [overviewData, setOverviewData] = useState<Record<string, unknown> | null>(null);
  const [overviewErr, setOverviewErr] = useState<string | null>(null);

  const [assessment, setAssessment] = useState<LoadState>("loading");
  const [assessmentData, setAssessmentData] = useState<Record<string, unknown> | null>(null);
  const [assessmentErr, setAssessmentErr] = useState<string | null>(null);

  const [recs, setRecs] = useState<LoadState>("loading");
  const [recsData, setRecsData] = useState<Record<string, unknown> | null>(null);

  const [knowledge, setKnowledge] = useState<LoadState>("loading");
  const [knowledgeData, setKnowledgeData] = useState<Record<string, unknown> | null>(null);

  const [patterns, setPatterns] = useState<LoadState>("loading");
  const [patternsData, setPatternsData] = useState<Record<string, unknown> | null>(null);

  const [runs, setRuns] = useState<LoadState>("loading");
  const [runsData, setRunsData] = useState<Record<string, unknown> | null>(null);

  const [control, setControl] = useState<LoadState>("loading");
  const [controlData, setControlData] = useState<Record<string, unknown> | null>(null);

  useEffect(() => {
    const load = async () => {
      try {
        const d = await getPortfolioOverview();
        setOverviewData(d as unknown as Record<string, unknown>);
        setOverview("ready");
      } catch (e) {
        setOverviewErr(e instanceof Error ? e.message : "error");
        setOverview("error");
      }
      try {
        const d = await getPortfolioAssessment();
        setAssessmentData(d);
        setAssessment("ready");
      } catch (e) {
        setAssessmentErr(e instanceof Error ? e.message : "error");
        setAssessment("error");
      }
      try {
        setRecsData(await getPortfolioRecommendations());
        setRecs("ready");
      } catch { setRecs("error"); }
      try {
        setKnowledgeData(await getSharedKnowledge());
        setKnowledge("ready");
      } catch { setKnowledge("error"); }
      try {
        setPatternsData(await getPortfolioPatterns());
        setPatterns("ready");
      } catch { setPatterns("error"); }
      try {
        setRunsData(await getOrchestrationRuns());
        setRuns("ready");
      } catch { setRuns("error"); }
      try {
        setControlData(await getOrchestrationControl());
        setControl("ready");
      } catch { setControl("error"); }
    };
    void load();
  }, []);

  const projects = asArray(assessmentData?.projects);
  const portfolio = (assessmentData?.portfolio ?? {}) as Record<string, unknown>;
  const recommendations = asArray(recsData?.recommendations);
  const knowledgeItems = asArray(knowledgeData?.items ?? knowledgeData?.knowledge ?? []);
  const patternItems = asArray(patternsData?.items ?? patternsData?.patterns ?? []);
  const runItems = asArray(runsData?.items);
  const ctl = (controlData ?? {}) as Record<string, unknown>;

  return (
    <div>
      <h2>Portfolio Intelligence</h2>
      <p className="muted">
        Cross-product overview, shared knowledge, patterns, transfers,
        resource recommendations and orchestration — all from live backend data.
      </p>

      <Section title="Global control" state={control}>
        <p>
          Orchestration: {String(ctl.paused) === "true" ? "PAUSED" : "active"}
          {ctl.execution_disabled ? " · execution disabled" : ""}
          {ctl.reason ? ` — ${String(ctl.reason)}` : ""}
        </p>
      </Section>

      <Section
        title="Portfolio assessment"
        state={assessment}
        error={assessmentErr}
        empty={projects.length === 0}
        emptyText="No projects"
      >
        <p className="muted">
          {String(portfolio.total_projects ?? 0)} projects ·{" "}
          {String(portfolio.needs_attention ?? 0)} need attention ·{" "}
          {String(portfolio.pending_approvals_total ?? 0)} pending approvals
        </p>
        <table className="data-table" style={{ width: "100%" }}>
          <thead>
            <tr>
              <th>Project</th><th>Model</th><th>Attention</th>
              <th>Experiments</th><th>Campaigns</th><th>Flags</th>
            </tr>
          </thead>
          <tbody>
            {projects.map((p) => (
              <tr key={String(p.project_id)}>
                <td>{String(p.slug ?? p.name)}</td>
                <td>{String((p.business_model as Record<string, unknown>)?.value ?? "unknown")}</td>
                <td>{String(p.attention_score ?? 0)}</td>
                <td>{String((p.experiments as Record<string, unknown>)?.total ?? 0)}</td>
                <td>{String((p.campaigns as Record<string, unknown>)?.total ?? 0)}</td>
                <td>
                  {asArray(p.attention_flags).map((f) => String(f.flag)).join(", ") || "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section
        title="Resource & attention recommendations"
        state={recs}
        empty={recommendations.length === 0}
        emptyText="No recommendations — portfolio healthy or insufficient data"
      >
        <ul>
          {recommendations.map((r, i) => (
            <li key={i}>
              <strong>[{String(r.priority)}]</strong> {String(r.action)}
              <div className="muted">
                confidence: {String(r.confidence)} · kind: {String(r.kind)}
              </div>
            </li>
          ))}
        </ul>
      </Section>

      <Section
        title="Shared knowledge feed"
        state={knowledge}
        empty={knowledgeItems.length === 0}
        emptyText="No shared knowledge — enable a project's share policy to publish"
      >
        <ul>
          {knowledgeItems.slice(0, 20).map((k, i) => (
            <li key={i}>
              <strong>{String(k.title ?? k.pattern ?? "item")}</strong>{" "}
              <span className="muted">
                ({String(k.kind)} · {String(k.status)} · conf {String(k.confidence)})
              </span>
            </li>
          ))}
        </ul>
      </Section>

      <Section
        title="Cross-product patterns"
        state={patterns}
        empty={patternItems.length === 0}
        emptyText="No patterns yet — requires validated knowledge from ≥2 projects"
      >
        <ul>
          {patternItems.map((p, i) => (
            <li key={i}>
              <strong>{String(p.pattern_type ?? p.title ?? "pattern")}</strong>{" "}
              <span className="muted">
                scope: {String(p.scope)} · conf {String(p.confidence)}
              </span>
              {Array.isArray(p.limitations) && (p.limitations as unknown[]).length > 0 && (
                <div className="muted">limitations: {(p.limitations as unknown[]).join("; ")}</div>
              )}
            </li>
          ))}
        </ul>
      </Section>

      <Section
        title="Orchestration runs"
        state={runs}
        empty={runItems.length === 0}
        emptyText="No orchestration runs"
      >
        <table className="data-table" style={{ width: "100%" }}>
          <thead>
            <tr><th>Objective</th><th>Status</th><th>Created</th></tr>
          </thead>
          <tbody>
            {runItems.map((r) => (
              <tr key={String(r.id)}>
                <td>{String(r.objective).slice(0, 80)}</td>
                <td>{String(r.status)}</td>
                <td>{String(r.created_at ?? "").slice(0, 19)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section title="Portfolio overview" state={overview} error={overviewErr}>
        <pre className="muted" style={{ fontSize: 12, overflow: "auto" }}>
          {JSON.stringify(overviewData, null, 2).slice(0, 3000)}
        </pre>
      </Section>
    </div>
  );
}
