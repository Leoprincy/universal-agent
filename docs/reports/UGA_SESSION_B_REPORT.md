# Session B — live Frenvi research, prospects, page fetches, RAG eval

Date: 2026-12-26/27. Project: `frenvi-demo` (bd68ede2-f6f4-4d63-b75a-0d2204a178d8).
Branch state: `main` @ 401e276 (RAG merged). Nothing merged from
feature/outreach-allowlist.

## B1 — Stack

Dev stack from main, all healthy:
- API `uga-dev-api` container :8001 (mounted main source — see caveat)
- Worker `uga-dev-worker` container
- Dashboard vite :5173
- postgres pgvector :15432, redis :16379, searxng-dev :8888, greenmail :3025/3143
- Auth: `/health` 200; protected routes **401** no-key, **401** bad-key, **200** good-key.

Caveats (honest):
- **Prod stack untouched**: `uga-prod-*` still runs pre-merge images and
  `postgres:16-alpine` (no pgvector). Deploy needs image rebuild +
  pg_dump/restore migration + `alembic upgrade head`.
- **Host Python is broken for DB work**: after the overnight reboot a
  Windows Application Control policy started blocking psycopg/psycopg2
  native DLLs (`DLL load failed ... Application Control policy`). Host
  uvicorn/pytest can no longer import the DB driver. Workaround used:
  API/worker/eval run in `uga-backend-test` container with source mounted.
  This will also break `npm run dev`-adjacent backend workflows on host
  until the policy is resolved — flagging as an environment issue.
- First research attempt ran with `UGA_SEARXNG_BASE_URL` pointing at the
  prod dashboard (:8080) → 0 results. Fixed to dev searxng :8888 and
  re-ran. Reported, not hidden.

## B2 — Live research + discovery (SearXNG)

Frenvi inputs (from frenvi.co, rendered): hourly-work marketplace, India;
Posters post Boons, verified Doers accept, OTP start/end, instant payout,
pay-per-hour no subscription, started with food tasks; founder Choula S.S.
Region assumed: Hyderabad, India (Safilguda/Gachibowli corridor).

Discovery run `adb51df0` (53s):
- 6 queries × 3 providers → 60 results: searxng 30, nominatim 20,
  hn_algolia 10. All SearXNG calls HTTP 200, ~1s each. No CAPTCHA seen.
- 8 pages fetched, 50 candidates → **0 new prospects**, 9 updated,
  9 duplicates, 9 evidence records. Everything deduped onto the 9
  existing (bogus) prospects — see B4.

Intelligence run `117153cd` (3m27s, model qwen2.5-coder:7b, 2/6 calls):
- 4 queries, 16 results, 4 pages fetched, 8 evidence records,
  5 findings + opportunities created.
- Engine issues observed in worker log: timesofindia/etcy 403s
  (Akamai), one HTTP 999 (frenvi.co Cloudflare), several
  `response_too_large` refusals (>200KB fetcher cap).

## B3 — Page bodies via SSRF-hardened fetcher

13 unique top-result URLs attempted:
- **6 fetched** → 3 new research records (localservices.in 3.3k chars,
  servicebylocal.com 8k, servego.co.in 5.5k) + 3 enriched existing
  snippet-only records (instawork 155→9.5k, peopleready 241→7.4k,
  3ghrservices 157→15k chars).
- **4 refused**: `response_too_large` (>200KB cap) — localsaathi.in,
  aviaanaccounting.com, deccanchronicle.com, elpais.com.
- **3 empty**: JS-shell/blocked pages — helpersnearme.com,
  snagajob.com (SPA shells), timesofindia (Akamai "Access Denied" page —
  note: that error page is stored as knowledge content, a data-quality
  wrinkle).
- Also created 1 research record with approved Frenvi product facts
  from frenvi.co so RAG can answer "what is Frenvi".

## B4 — Manual verification

**Prospects: only 9 exist (could not verify 20 — honest shortfall).**
0/9 are real business prospects. All are articles/map objects misclassified
as "restaurant" prospects with inflated scores (68–85):
1. Ask HN thread (Too Good To Go) — not a business
2. OpenStreetMap way object "Restaurants" — map feature, not an org
3. El País article — news, not a business
4. futurezone.at news item — news
5. Vice article — news
6. Eater article (Philadelphia cashless) — news
7. CA leginfo bill text — legislation
8. Substack essay — article
9. saddlebackbbq.com blog post — article on a restaurant's own site

**Findings (10 checked):** all stored as `model_hypothesis` (honest
labeling, thin evidence).
- Correct: Instawork/PeopleReady/Snagajob/LocalSaathi/3G HR/ServeGo/
  ServiceByLocal/LocalServices.in descriptions (verified against fetched
  bodies); "Hyderabad = 6th largest food services market" + "India 2nd
  fastest growing, 3rd largest by 2028" (NRAI via TOI snippet).
- Partially correct: "staffing pain in Hyderabad food businesses" —
  plausible inference, no direct evidence in data.
- Wrong: "Swiggy/Uber Eats are hourly-staffing competitors" (food
  delivery, not staffing); "target independent retailers in the US"
  (stale geography — project is Hyderabad/India); "objections: src =
  Surveys and interviews" (fabricated provenance — no such survey exists).

## B5 — RAG index + eval (44 questions, gemma3:4b)

Index: 90 documents seen; new content indexed (fetched bodies + Frenvi
facts). Eval file `scripts/rag_eval_sessionb_questions.json`
(44 Qs: 28 answer / 13 refuse / 3 structured — written from the real
data inventory, not from retrieval code).

Recall@5: **vector 0.964, FTS 0.464, hybrid 0.964** (retrieve p50 60ms).
Answers: **28/28 answerable answered, 27 grounded**; answer p50 6.1s,
mean 8.2s (gemma3:4b, 56%CPU/44%GPU as measured in Session A).

Refusals: 9/13 clean refusals. Of the 4 non-refusals:
- 3 were actually answerable from data (my question design error, model
  correct): pay-rate-per-Boon, "does Frenvi operate in US" (facts support
  "no"), Choula founding "Nov 2023" (it IS in the facts record).
- 1 genuine failure: Q38 "how long for a Boon to get matched" quoted
  unrelated competitor boilerplate ("as fast as a driver on Ola or
  Uber") — mis-grounded answer.

Other failures:
- Q14 "What is LocalSaathi?" — false refusal (only a snippet exists;
  page refused as too large).
- Q28 "platforms in India" — retrieval missed (0 recall) though both
  LocalSaathi+Instawork are indexed; answer listed 2 of several.
- Structured Qs: RAG refused "prospects above 80"/"how many research
  records" (correct — those belong to tools); answered "3 campaigns"
  plausibly grounded.

## B6 — feature/outreach-allowlist review (NOT merged)

**Verdict: do not merge as-is.**

- Maps discovery uses **gosom/google-maps-scraper** — a headless-browser
  scraper against Google Maps. **Not** the official Google Places API →
  violates the no-scraping rule and Google ToS.
- Security: prod compose mounts `/var/run/docker.sock` into the worker
  and adds `group_add: ["0"]` — the code comment admits "docker-root-
  equivalent". Any worker compromise = host root. Unacceptable outside a
  throwaway box.
- Supply chain: image `gosom/google-maps-scraper:latest` unpinned,
  auto-pulled on demand.
- Data: `-email` flag harvests listing emails → stored as
  ProspectEvidence "public email (maps scrape)" + signals in
  `prospect.metadata_json["signals"]` (rating, review count, position,
  no-website flag). No schema migration needed.
- `POST /prospecting/maps-scrape` lets any authenticated caller queue a
  scrape job.
- Good parts worth keeping if reworked: `UGA_OUTREACH_TEST_ALLOWLIST`
  hard guard in `check_send_limits` (campaigns + replies), objection
  reply class with money/legal/complaint still human-routed, send-window
  gating, draft humanizer (off by default), reply-model few-shot.
- Cautions: `objection` was added to `AUTO_REPLY_CLASSES` — under
  `auto_low_risk` objection replies could auto-send (draft_only is
  unaffected). `scripts/devin_bridge.py` routes model calls through the
  Devin CLI/service — prompts leave the machine if that provider is
  enabled (opt-in only).

## Session B verdict: PARTIAL

Research/discovery/RAG pipeline works end-to-end live, but prospect
discovery produced **zero usable prospects** (all article false-positives)
and findings are mostly model hypotheses. RAG eval is solid on
answerable/refusal behavior. outreach-allowlist needs rework before merge.
