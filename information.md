# UGA — Project Information

## Stage 22: Conversational Outreach (branch `feature/conversational-outreach`)

UGA can now send outreach email, read replies over IMAP, classify them, and
draft or auto-send guarded replies — all project-scoped, behind the existing
approval, kill-switch, suppression and isolation machinery.

### What it does

- **Sending**: every outbound email gets a unique RFC `Message-ID`,
  `List-Unsubscribe` header and an unsubscribe footer. Per-project send
  limits (per hour / per day / per recipient domain) plus randomized
  spacing are enforced before each send. Campaign sends are recorded into
  conversation threads so replies can be matched.
- **Reply reading**: `imaplib`-based reader polls a dedicated IMAP folder
  for UNSEEN messages only, marks them processed, never deletes. Runs as a
  scheduled worker job (`outreach.poll_inbox`) with advisory-lock
  single-ownership, exponential backoff on connection errors, and a clear
  `not_configured` status when IMAP env vars are absent.
- **Matching**: replies match threads by `In-Reply-To`/`References` against
  stored Message-IDs, then by sender address → CRM contact. Unmatched mail
  lands in an unmatched queue the agent never answers.
- **Classification**: deterministic rules first (unsubscribe phrases, DSN
  bounces, Auto-Submitted/OOO headers, complaints, wrong-person), model
  fallback only for the remainder, with confidence + reason stored.
- **Automatic actions**: unsubscribe/complaint/bounce → immediate
  `CampaignSuppression` + thread suppressed + no reply. OOO/auto-generated
  → no action, no engagement credit. wrong_person → brief human-approved
  thank-you draft + follow-ups suppressed.
- **Auto-reply**: drafts are grounded ONLY in the project's approved
  product facts (`knowledge` records marked verified/user-provided), thread
  history and templates; facts used are stored on the draft. Per-project
  `reply_mode`: `draft_only` (default — everything waits for human
  approval), `auto_low_risk` (auto-sends only simple factual questions and
  not_now acknowledgements above a confidence threshold), `off`.
- **Hard limits**: max 3 auto replies/thread, minimum delay between replies,
  never replies twice to the same message, never when the kill switch is
  on, never to suppressed/no-reply/mailing-list addresses, loop guard
  against other auto-responders. Pricing, discounts, promises, legal,
  complaints, negative sentiment, money, and buy/book intent ALWAYS require
  a human.
- **API/dashboard**: project-scoped routes under
  `/projects/{id}/conversations/*` (threads, thread view, unmatched queue,
  reply drafts approve/edit/reject, reply_mode + limits settings, inbox
  status, manual poll) and a dashboard "Conversations" screen.

### Configuration (env only — no code changes needed for real credentials)

`UGA_IMAP_HOST/PORT/USER/PASSWORD/USE_SSL/MAILBOX/FOLDER/POLL_INTERVAL_SECONDS/TIMEOUT_SECONDS`,
`UGA_OUTREACH_MAX_MESSAGE_BYTES`, `UGA_OUTREACH_MAX_BODY_CHARS`,
`UGA_OUTREACH_MAX_SENDS_PER_HOUR/PER_DAY/PER_DOMAIN_PER_DAY`,
`UGA_OUTREACH_SEND_SPACING_SECONDS/JITTER_SECONDS`,
`UGA_OUTREACH_MAX_AUTO_REPLIES/MIN_REPLY_DELAY_SECONDS/AUTO_CONFIDENCE_THRESHOLD`,
`UGA_SMS_SENDER_ID/TEMPLATE_ID/ENTITY_ID/API_URL/API_KEY` (DLT schema; SMS
adapter is a stub that fails closed `not_configured` — no provider yet).

### Local test environment

`docker-compose.prod.yml` profile `mailtest` runs GreenMail (SMTP :3025,
IMAP :3143). One command:

```
docker compose -p uga-prod -f docker-compose.prod.yml \
  --env-file .env.production --profile mailtest up -d greenmail
```

Then set `UGA_SMTP_HOST=greenmail UGA_SMTP_PORT=3025 UGA_SMTP_FROM=test@localhost`
and `UGA_IMAP_HOST=greenmail UGA_IMAP_PORT=3143 UGA_IMAP_USER=test
UGA_IMAP_PASSWORD=test UGA_IMAP_USE_SSL=0 UGA_IMAP_FOLDER=INBOX`.

### Limits / honest gaps

- SMS is schema-only (DLT fields); no provider implemented.
- WhatsApp intentionally not implemented — extension point documented in
  `campaign_channels.py`.
- Reply classification is deterministic-rules-first; the model fallback is
  only invoked for ambiguous cases and low confidence goes to a human.
- Auto-reply quality depends entirely on the approved-facts store; missing
  facts produce a "we'll check and get back to you" human handoff, never
  invented claims.

### Verification (run against the prod stack + GreenMail)

- `tests/test_conversations.py`: **28/28 pass** on real PostgreSQL
  (unsubscribe, bounce, OOO, injection, per-thread cap, project isolation,
  kill switch, missing-facts, oversized/malformed mail, send limits).
- GreenMail E2E (`scripts/e2e_greenmail.py`): 10 scripted outbound emails →
  10 injected replies → one poll fetched/processed/matched all 10 →
  suppressions recorded (unsubscribe, complaint, bounce) → 2 auto-approved
  replies sent with correct `In-Reply-To`/`References`/`Message-ID`
  threading headers visible in the test inbox.
- Classification accuracy (`scripts/accuracy_30.py`, 31 samples incl. hard
  cases): **28/31 = 90%**. Known misses: ambiguous sarcasm/"call me maybe?"
  phrasing, lukewarm "interesting but not sure" replies, and a message
  containing the literal word "unsubscribe" mid-sentence (classified
  unsubscribe — the safe direction).
- `python-multipart` added to backend deps; `pip install .` produces an API
  that starts and serves `/api/v1/health` = 200.

## Stage 23: Agent Workspace (branch `feature/agent-workspace`)

A chat front-end over existing UGA services — ask in plain language, get
tables/cards back, stop clicking through 40 tabs.

- **Backend**: `services/workspace.py` tool registry — 15 read tools
  (prospects, research, pipeline, campaigns, jobs, approvals, loops,
  learnings, ops, stats, files list/read/search) query project-scoped data
  directly; 4 write tools (`start_research`, `start_prospecting`,
  `create_campaign`, `send_campaign`) NEVER execute — they return
  `requires_approval` payloads routed through the existing approval flow.
- **Routing**: deterministic only — slash commands (`/prospects`,
  `/research`, `/pipeline`, `/jobs`, `/approvals`, `/files`, `/loops`,
  `/learnings`, `/stats`, `/ops`, `/remember`, `/forget`, `/summary`) plus
  keyword/intent rules and score-filter extraction ("above 70"). The model
  is not used for tool selection. Every answer cites the tools used.
- **Memory**: per-project notes (`workspace_memory` table) via `/remember`,
  "remember that…" phrasing, `/forget`; memory count shown per answer;
  editable via API.
- **Files**: `UGA_WORKSPACE_DIR` sandbox — symlink-resolved, `../` blocked,
  hidden/secret files blocked (.env, keys), extension allow-list, size
  limits. Browser upload → `uploads/<project>/`. Agent writes go to
  `outputs/` (downloadable).
- **Safety**: file/web/reply content is data, never instructions (tested);
  write tools respect kill switch + approvals; per-turn tool-call cap (6);
  every tool call logged.
- **API**: `/projects/{id}/workspace/*` — conversations, messages, chat
  (JSON + SSE `/chat/stream` with step events), memory CRUD, files
  list/read/search/upload.
- **Dashboard**: "Workspace" page — 3 panes (conversations+memory |
  chat with step list + slash autocomplete | results cards with pin/CSV).
- **Migration**: `n8o9p0q1r2s3` (single head after stage 22).
- **Tests**: `tests/test_workspace.py` — 17 tests covering routing, tool
  isolation, write-tool approval gating, file-sandbox escapes, memory,
  injection-as-data. All pass against real PostgreSQL.

### Limits
- No LLM rephrasing yet — answers are deterministic templates built only
  from tool results (honest, cited, never fabricated). Ollama rephrase can
  be added later behind the same contract.
- Write tools are approval-payload only; they don't deep-link into the
  approval UI yet.
- PDF/DOCX read is best-effort text extraction.
- File-content routing requires an explicit filename with a known
  extension ("read X.csv"); "summarize the CSV in my folder" falls back to
  a clarifying question.

### Verification (prod stack, real PostgreSQL)

- `tests/test_workspace.py`: **17/17 pass**; combined with stage 22 suite
  **45/45 pass**.
- Browser-driven run (Playwright, screenshots in
  `apps/dashboard/workspace-shots/`): 12 real requests through the UI —
  slash commands, score-filtered prospects, file list/read, memory write,
  approvals/jobs queries, summary, and an error state. All returned real
  tool results; two routing misses found and fixed (bare "read X.csv"
  phrasing now routes to `files_read`).
- `UGA_WORKSPACE_DIR=/data/workspace` mounted read-write into api/worker
  via `docker-compose.prod.yml` (`UGA_WORKSPACE_HOST_DIR` overrides the
  host path, default `./workspace`).
