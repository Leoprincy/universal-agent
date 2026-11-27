# Universal Autonomous Growth Agent (UGA)

## Development Roadmap --- From Stage 7 Forward

**Roadmap baseline:** 26 November 2026\
**Current position:** Stage 7 --- First Real Autonomous Growth Mission
implemented\
**Product strategy:** Build UGA as a reusable, multi-product growth
platform. Frenvi is the first real-world product used to validate the
platform; it must not become hard-coded as the only supported product.

------------------------------------------------------------------------

## 1. Where We Are Now

UGA has moved beyond being only a prepared architecture. The foundation
and first real research-to-opportunity workflow have been implemented.

### Implemented foundation and capabilities

-   FastAPI backend and React/TypeScript dashboard.
-   PostgreSQL persistence, Redis-backed jobs/workers, Docker-based
    infrastructure.
-   Project/workspace separation and project-scoped records.
-   Research records, knowledge items, opportunities, strategies, goals,
    experiments, and learning records.
-   Job execution, worker lifecycle, scheduling, and audit/event
    records.
-   Model-provider abstraction with mock, Ollama, and OpenAI-compatible
    options.
-   Autonomy levels 0--2 with approval-gated sandbox actions.
-   Stage 7 real research workflow:
    -   Search using the keyless Hacker News Algolia connector, with
        optional Brave Search support.
    -   Build search queries from project context and run parameters.
    -   Fetch pages through the safe-fetch pipeline.
    -   Store research evidence and knowledge with provenance.
    -   Use the configured model to synthesize findings.
    -   Discover and score growth opportunities.
    -   Associate opportunities with their supporting research.
    -   Draft a strategy and expose run results in the API/dashboard.
-   Stage 7 verification reported 543 backend tests passing, 34 frontend
    tests passing, and clean ESLint/TypeScript checks at that
    checkpoint.

### Important limitations

The Stage 7 live run demonstrated a working early pipeline, not a fully
validated market-intelligence system. The default HN source is narrow
and tech/startup-biased. Brave Search is available as an option, but do
not assume its API key is configured.

The following are not yet established as complete capabilities: a
reusable lead-prospecting system, CRM, personalized outreach workflow,
real external execution adapters, campaign management, customer
acquisition/conversion tracking, retention intelligence, a dedicated
loophole/opportunity-boundary engine, a cybersecurity intelligence
engine, cross-product knowledge sharing, and a continuous autonomous
growth loop.

**Reset status:** The previously prepared Option B application-data
reset has not been approved or confirmed executed. This roadmap assumes
the existing database remains intact. Do not truncate, delete, or reset
application data unless the user explicitly approves it.

------------------------------------------------------------------------

## 2. Product and Engineering Principles

Every stage must follow these rules:

1.  **Build working capabilities, not placeholder agents.** A capability
    is not complete because a class, prompt, dashboard card, or API
    route exists. It must perform a real end-to-end workflow and pass
    tests.
2.  **Keep UGA universal.** Implement reusable domain services and
    configurable project context. Use Frenvi as a test case, not as
    hard-coded business logic.
3.  **Evidence before conclusions.** Research findings and opportunities
    must retain source provenance, confidence, assumptions, and
    limitations.
4.  **Separate facts from hypotheses.** Clearly label sourced facts,
    model-generated hypotheses, inferred opportunities, and unverified
    claims.
5.  **Deterministic permission enforcement.** The model may recommend
    actions, but code---not model instructions---must enforce
    permissions, budgets, approval requirements, and scope.
6.  **Human approval for consequential actions.** Spending, external
    messages, publishing, sensitive data changes, and irreversible
    actions require explicit authorization unless a narrowly bounded
    policy has been pre-approved.
7.  **Safe-by-default integrations.** Use scoped credentials,
    allowlists, rate limits, audit trails, and test/sandbox modes.
8.  **Incremental development.** Implement one coherent workflow at a
    time. Use mocked providers for fast automated tests; run expensive
    live-model and external-service tests at milestone boundaries.
9.  **Measure outcomes.** A strategy is not successful merely because it
    was generated. Track whether its actions produce measurable business
    results.
10. **No fabricated completion claims.** Report what was implemented,
    what was tested, what was demonstrated live, and what remains
    blocked.

------------------------------------------------------------------------

## 3. Forward Roadmap

The stages below are the recommended sequence from the current Stage 7
baseline. They are future work unless explicitly marked otherwise.

### Stage 8 --- Universal Lead Intelligence and Prospect Discovery

**Purpose:** Turn research intelligence into qualified, evidence-backed
prospects for a project's target market.

**Build:** - Configurable ideal-customer/employer profile per project:
industry, geography, size, audience, use case, exclusions, and
qualification criteria. - Reusable prospect data model with
organization/person separation where appropriate. - Prospect discovery
from permitted public sources and configured providers. - Deduplication,
source provenance, last-verified timestamps, and confidence. -
Qualification scoring with transparent factor-by-factor explanations. -
Evidence-backed reason each prospect matches the project's target
profile. - Search-run history, filters, and review workflow in the
dashboard. - Export/API support for qualified prospects.

**Frenvi validation example:** Identify employers and organizations
likely to offer part-time work to Frenvi's intended users. Do not assume
that every discovered organization is hiring or has an active vacancy.

**Acceptance criteria:** - A user can configure a target profile without
changing code. - A real discovery run produces prospect records with
source links and timestamps. - Duplicate organizations are consolidated
without losing evidence. - Each score is explainable and can be
recalculated. - Unsupported claims (such as "currently hiring") are not
presented as facts. - Tests cover provider failures, duplicates, missing
fields, and project isolation.

### Stage 9 --- Reusable CRM, Qualification, and Outreach Preparation

**Purpose:** Manage prospects as a lifecycle rather than leaving them as
a research list.

**Build:** - Prospect lifecycle and pipeline stages (for example:
discovered, qualified, reviewed, contacted, responded, active,
disqualified). - Notes, tags, ownership/assignment, follow-up dates, and
interaction history. - Contact data only where collection and use are
permitted. - Contact verification status and source provenance. -
Personalized outreach drafts grounded in prospect evidence and the
project's value proposition. - Templates and tone controls that are
configurable per project. - Duplicate-contact protection and
suppression/do-not-contact lists. - Review queue and approval screen
before any message is sent.

**Acceptance criteria:** - Prospects can be moved through a complete CRM
lifecycle. - Every contact detail has provenance and verification
status. - Drafts cite the specific prospect facts they rely on and do
not invent personalization. - No message is sent in this stage; outreach
is draft-and-review only. - Suppression rules and project-level data
isolation are tested.

### Stage 10 --- Integration Framework and Approved External Actions

**Purpose:** Allow UGA to execute authorized actions through real
services, not only sandbox adapters.

**Build:** - A consistent integration contract for authentication,
health checks, capabilities, rate limits, retries, and error handling. -
Prioritize integrations based on the Stage 8--9 workflow and actual user
needs. - Secure credential storage and scoped permissions. - Per-project
integration configuration and connection testing. - Approval policies
with action previews, recipient/target, content, cost, and expected
effect. - Idempotency keys, audit logs, action status, retry controls,
and rollback/compensation where possible. - Budget and quota enforcement
in deterministic backend code. - Sandbox/test mode wherever providers
support it.

**Acceptance criteria:** - At least one useful real integration works
end to end in a controlled test. - UGA cannot exceed configured scopes,
budgets, or rate limits. - High-impact actions cannot bypass approval
through model output or API manipulation. - Every attempted action is
auditable. - Failed or repeated requests do not create duplicate
external actions.

### Stage 11 --- Growth Experiments and Outcome Measurement

**Purpose:** Connect research and strategies to measurable growth
outcomes.

**Build:** - Experiment lifecycle: hypothesis, target segment,
intervention, success metric, baseline, duration, owner, and status. -
Experiment assignment and activity/event capture. - Conversion funnel
and cohort metrics appropriate to each project. - Results analysis with
uncertainty and sample-size caveats. - Compare expected versus observed
outcomes. - Record learnings and link them to the originating research,
opportunity, strategy, and experiment. - Dashboard for experiment
progress and outcome trends.

**Acceptance criteria:** - A strategy can produce a measurable
experiment. - Metrics have explicit definitions and traceable data
sources. - Results distinguish correlation from causation. - Completed
experiments generate reusable learning records. - A demo shows the
complete chain: evidence → opportunity → strategy → experiment →
measured result → learning.

### Stage 12 --- Continuous Autonomous Growth Loop

**Purpose:** Make UGA continuously identify, prioritize, propose, and
learn from growth work within explicit boundaries.

**Build:** - Scheduler-driven project review cycles. - Detect stale
research, changing market signals, overdue follow-ups, and experiment
results. - Prioritize work by expected impact, feasibility, cost,
confidence, risk, and freshness. - Generate a ranked action backlog with
reasons and evidence. - Execute only pre-authorized low-risk actions
within configured limits. - Route other actions to an approval queue. -
Monitor execution and outcome; stop, retry, or escalate according to
deterministic policies. - Per-project autonomy settings, budgets, quiet
hours, quotas, and kill switch. - Clear run summaries and operator
controls.

**Acceptance criteria:** - A project can run a scheduled cycle without
manual orchestration. - The cycle creates useful, deduplicated work
items and explains priorities. - The system respects autonomy settings
and approval gates. - Repeated failures do not create runaway loops or
unbounded cost. - A user can pause or stop all autonomous execution
immediately. - The system learns from measured outcomes rather than
treating generated text as success.

### Stage 13 --- Advanced Opportunity and Loophole Intelligence

**Purpose:** Systematically discover overlooked opportunities by
examining rules, constraints, assumptions, and alternative pathways.

**Build:** - Structured representation of rules, policies, contractual
constraints, platform rules, technical constraints, and business
assumptions. - Rule-source capture, version/date, jurisdiction or scope,
and confidence. - Distinguish: - explicitly permitted, - unclear or
requiring confirmation, - technically possible but contrary to a rule or
expectation, - prohibited, harmful, or unsafe. - Alternative-pathway and
boundary analysis. - Counterexample generation and assumption testing. -
Risk, reversibility, stakeholder impact, and authorization assessment. -
Human/legal/compliance review gates for ambiguous or consequential
interpretations. - Opportunity ranking and linkage to evidence and
experiments.

**Acceptance criteria:** - Every proposed pathway identifies the rule or
assumption it relies on. - Technical possibility is never represented as
permission. - Ambiguous cases are escalated rather than silently treated
as allowed. - Harmful, deceptive, or unauthorized actions are rejected
by policy. - The engine produces testable, lawful alternatives---not
just loophole-themed text.

### Stage 14 --- Authorized Cybersecurity Intelligence Engine

**Purpose:** Add a specialized security-research capability for systems
the user owns or is explicitly authorized to test.

**Build:** - Explicit target ownership/authorization records and scope
boundaries. - Asset inventory and passive/low-impact reconnaissance. -
Source-code, API, configuration, dependency, and deployment analysis. -
Static checks, safe fuzzing, and controlled dynamic tests. -
Vulnerability triage, severity rationale, reproducibility, and evidence
capture. - Controlled exploitability validation only inside the
authorized scope and safe test environment. - Vulnerability-chain
analysis with impact assessment. - Remediation recommendations, patch
tracking, and regression tests. - Complete audit trail and stop
conditions.

**Acceptance criteria:** - No scan or test starts without verified
authorization and an explicit scope. - Out-of-scope targets are blocked
by deterministic controls. - Testing has rate, time, and impact
limits. - Findings include reproducible evidence and remediation
guidance. - Fixes can be validated with regression tests. - No
unauthorized third-party compromise, credential theft, persistence, or
destructive testing.

### Stage 15 --- Cross-Product Intelligence and Advanced Orchestration

**Purpose:** Scale UGA across independent products while preserving
strict data boundaries.

**Build:** - Product-agnostic capability registry and orchestration
contracts. - Per-product configuration, goals, metrics, policies,
integrations, and autonomy limits. - Explicitly approved sharing of
generalizable, non-sensitive patterns between products. - Tenant/project
isolation tests and access-control reviews. - Shared provider health,
cost, latency, and quality monitoring. - Model routing by task
complexity, cost, latency, and hardware/provider availability. -
Recovery, observability, versioned prompts/contracts, and operational
controls.

**Acceptance criteria:** - Multiple distinct products can use the same
UGA services without product-specific code branches. - Product data and
credentials remain isolated. - Cross-product learning is opt-in, scoped,
and auditable. - Provider failures and model changes do not corrupt
workflows. - The system can demonstrate a complete growth loop for more
than one product.

------------------------------------------------------------------------

## 4. Recommended Build Order and Dependencies

Follow this order unless implementation evidence reveals a blocker:

1.  **Stage 8:** Lead Intelligence and Prospect Discovery.
2.  **Stage 9:** CRM and Outreach Preparation.
3.  **Stage 10:** Real Integrations and Approved Actions.
4.  **Stage 11:** Growth Experiments and Measurement.
5.  **Stage 12:** Continuous Autonomous Growth Loop.
6.  **Stage 13:** Advanced Opportunity and Loophole Intelligence.
7.  **Stage 14:** Authorized Cybersecurity Intelligence Engine.
8.  **Stage 15:** Cross-Product Intelligence and Advanced Orchestration.

Stages 8--12 create the core business-growth operating loop. Stages
13--14 add specialized intelligence domains. Stage 15 hardens and scales
the universal platform across products. Some infrastructure work from
Stage 15 may be pulled forward when required, but do not build a broad
abstraction layer without a real use case.

------------------------------------------------------------------------

## 5. Definition of Done for Every Stage

A stage is complete only when all relevant items below are satisfied:

-   [ ] Real backend capability implemented; not just a plan, prompt,
    stub, or UI mock.
-   [ ] Database schema and migrations are correct and reversible where
    practical.
-   [ ] API contracts are validated and documented.
-   [ ] Dashboard supports the actual workflow and meaningful error
    states.
-   [ ] Unit and integration tests cover normal, edge, failure,
    security, and isolation cases.
-   [ ] Existing test suite remains green; report exact test counts.
-   [ ] Linting and TypeScript checks pass where applicable.
-   [ ] At least one end-to-end demonstration uses real persisted data.
-   [ ] External/provider-dependent claims identify the source and
    limitations.
-   [ ] Permissions, approval gates, budgets, and audit records are
    tested.
-   [ ] No secrets, credentials, or private user data appear in logs or
    reports.
-   [ ] Devin reports exact files changed, migrations, commands run,
    tests, demo evidence, and known limitations.
-   [ ] User can operate the feature manually through the API or
    dashboard.

A feature that is implemented but not live-verified must be labelled
**implemented, not yet demonstrated**. A feature with only tests/mocks
must be labelled **test-verified only**.

------------------------------------------------------------------------

## 6. Development Method to Avoid Another Six-Hour Stage

Use this implementation loop for each stage:

1.  Inspect only the relevant existing modules and contracts.
2.  Write a short implementation plan with concrete files and acceptance
    tests.
3.  Implement one vertical slice at a time.
4.  Add fast unit tests using mocked external providers and
    deterministic model responses.
5.  Run tests for changed modules first; fix failures immediately.
6.  Run the full backend/frontend checks at integration checkpoints, not
    after every small edit.
7.  Run one bounded live integration/model test near the end.
8.  Demonstrate the workflow through the API and dashboard using real
    persisted records.
9.  Report actual results and limitations; do not spend hours producing
    architecture-only documentation.

### Model and performance discipline

-   Keep automated tests independent of slow local model inference.
-   Use deterministic mock responses for most tests.
-   Set explicit timeouts, token/call budgets, and bounded evidence
    context.
-   Use a live local-model run only for final synthesis validation.
-   Measure CPU/GPU utilization and inference time before changing
    models or assuming GPU acceleration is active.
-   Do not lower reasoning quality or change the model solely on
    guesswork.

------------------------------------------------------------------------

## 7. Immediate Next Step

**Start Stage 8: Universal Lead Intelligence and Prospect Discovery.**

The first implementation slice should be:

1.  Inspect existing project, research, knowledge, opportunity, and
    integration models.
2.  Define a reusable target-customer/employer profile and prospect
    schema.
3.  Implement a provider-neutral discovery service that consumes real,
    permitted search results.
4.  Persist deduplicated prospects with evidence, source URL, discovery
    timestamp, and verification status.
5.  Add transparent qualification scoring.
6.  Add API endpoints and a usable dashboard prospect view.
7.  Test with mocked provider results, then perform one bounded live
    Frenvi discovery run.
8.  Verify that the same feature works for a second generic test project
    without Frenvi-specific code.

Do not start by building a generic "Lead Agent" that only returns text.
Deliver the complete discover → validate → deduplicate → qualify →
persist → review workflow.

**Stage 8 exit demonstration:** From the dashboard, configure a target
profile, run discovery, inspect real sourced prospects, understand each
qualification score, and review the evidence behind each prospect.

------------------------------------------------------------------------

## 8. Scope Guardrails

-   Do not reset the database as part of normal feature development.
-   Do not delete existing project data or migrations to make tests
    pass.
-   Do not claim that real integrations, outreach, or autonomous
    execution exist until demonstrated end to end.
-   Do not send messages, spend money, publish content, or contact third
    parties without the configured authorization and approval.
-   Do not make Frenvi-specific assumptions part of shared platform
    logic.
-   Do not treat search-result snippets as verified facts without
    fetching or otherwise validating the source.
-   Do not build all future stages simultaneously. Complete one
    end-to-end stage, demonstrate it, then proceed.

------------------------------------------------------------------------

## 9. Current Status Tracker

  -----------------------------------------------------------------------
  Stage                   Capability              Status
  ----------------------- ----------------------- -----------------------
  Foundation / earlier    Backend, dashboard,     Implemented at prior
  stages                  persistence, jobs,      verification checkpoint
                          workers, project-scoped 
                          foundation              

  Stage 7                 First real research →   Implemented; early live
                          evidence → opportunity  demonstration completed
                          → strategy mission      

  Stage 8                 Universal lead          Next
                          intelligence and        
                          prospect discovery      

  Stage 9                 CRM, qualification      Planned
                          lifecycle, outreach     
                          preparation             

  Stage 10                Real integrations and   Planned
                          approved external       
                          actions                 

  Stage 11                Growth experiments and  Planned
                          outcome measurement     

  Stage 12                Continuous autonomous   Planned
                          growth loop             

  Stage 13                Advanced opportunity    Planned
                          and loophole            
                          intelligence            

  Stage 14                Authorized              Planned
                          cybersecurity           
                          intelligence engine     

  Stage 15                Cross-product           Planned
                          intelligence and        
                          advanced orchestration  
  -----------------------------------------------------------------------

**This is a forward roadmap, not a claim that all listed stages are
already implemented. Update the status tracker only after implementation
and verification evidence exists.**
