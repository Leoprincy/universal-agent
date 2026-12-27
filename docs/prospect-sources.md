# Prospect discovery sources — terms, cost, and volume strategy

Branch: `fix/prospect-quality-offmain`. All discovery is organisation-level
only (Posters side); no personal data is collected.

## Free stack (default, no paid APIs)

1. **Overpass / OpenStreetMap** — lists *all* named POIs of the target
   type inside the ICP region bbox (restaurants, cafes, fast food,
   caterers, bakeries), including POIs with **no website tag**.
   - Data: name, address, phone, website (when tagged), opening hours,
     lat/lon. Attribution "© OpenStreetMap contributors" is stored in
     result metadata.
   - Rate limit: one call per 5s across public instances, with endpoint
     failover. No key, no cost.
   - OSM website-tag coverage in Indian metros is sparse (~5–10%), so
     most POIs have `has_website=false`.
2. **SearXNG website enrichment** — for each website-less POI the engine
   runs one metasearch `"<name>" <region>` and picks the most likely
   *own domain*, skipping hard-reject hosts (gate list) plus food
   aggregators (Zomato, Swiggy, Tripadvisor, MagicPin, Justdial,
   IndiaMART, Sulekha, Dinogo, Burrp). The chosen URL still goes through
   the hardened fetcher and the admission gate — enrichment only finds
   candidates, it never admits them.
   - Cost: self-hosted instance, no per-query fee. `osm_enrich_limit`
     run parameter caps lookups per run (default 30, max 60).

## Google Places API (official) — OFF by default

Connector exists behind `UGA_PLACES_API_KEY` + `places` in
`UGA_PROSPECTING_SEARCH_PROVIDERS`.

- **Terms**: Places API (New) results may be stored/cached only per the
  Google Maps Platform Terms of Service — place IDs are exempt from the
  caching restrictions and may be stored indefinitely; other content
  (names, addresses, ratings) may be cached for up to 30 days and must
  not be used to build a competing maps database. UGA stores prospect
  records derived from Places results in its own database — **review
  the current ToS before enabling in production**; this is flagged, not
  legal advice.
- **Cost** (as of writing, verify current pricing): Text Search is a
  paid SKU (~$32 per 1000 requests at list price; first $200/month
  credit historically applied). `UGA_PLACES_MAX_RESULTS` caps results
  per query (default 20, max 200).
- **Daily spend cap (required before enabling)**: add a per-day request
  counter persisted in Redis/DB and refuse calls beyond
  `UGA_PLACES_DAILY_CALL_CAP` (suggest 100 calls/day ≈ $3.20/day worst
  case). Not yet implemented — do not enable Places until it is.
- Places returns `websiteUri` for many venues, feeding the same gate.

## Verification standard

A prospect is only persisted after: own-domain URL → hardened fetch →
organisation name extracted/verified → homepage text matches the name →
ICP score above threshold. Everything rejected is recorded with a
reason in run stats (`gate_rejections`, `osm_enrich_misses`).
