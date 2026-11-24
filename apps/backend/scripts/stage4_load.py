"""Stage 4 bounded load test for the UGA backend API.

Drives a realistic mixed read/write workload with a fixed set of virtual
users for a bounded duration per concurrency level. Requires a running
backend (e.g. the isolated E2E stack on port 8010) — this script never
starts or stops services and never touches production data.

Usage:
    python scripts/stage4_load.py --base http://127.0.0.1:8010 \
        --api-key <key> --levels 1,5,10,25 --duration 15

Environment fallbacks: UGA_LOAD_BASE, UGA_LOAD_API_KEY,
UGA_LOAD_LEVELS, UGA_LOAD_DURATION.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import statistics
import time
import uuid

import httpx

TIMEOUT = httpx.Timeout(10.0, connect=5.0)

# weighted workload: (method, path-template, weight)
# {p} = project slug, {j} = job id created during warmup
WORKLOAD = [
    ("GET", "/api/v1/health", 10),
    ("GET", "/api/v1/system/info", 5),
    ("GET", "/api/v1/projects", 15),
    ("GET", "/api/v1/projects/{p}", 15),
    ("GET", "/api/v1/projects/{p}/jobs?limit=20", 15),
    ("GET", "/api/v1/projects/{p}/jobs/stats", 10),
    ("GET", "/api/v1/projects/{p}/research?limit=20", 8),
    ("GET", "/api/v1/projects/{p}/opportunities?limit=20", 8),
    ("GET", "/api/v1/projects/{p}/strategies", 5),
    ("GET", "/api/v1/ops/overview", 4),
    ("POST", "/api/v1/projects/{p}/jobs", 5),
]


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, int(len(ordered) * pct / 100))
    return ordered[idx]


async def _setup(client: httpx.AsyncClient, base: str) -> tuple[str, str]:
    """Create an isolated load-test project; return (slug, job_id)."""
    name = f"load-{uuid.uuid4().hex[:10]}"
    r = await client.post(
        f"{base}/api/v1/projects",
        json={"name": name, "description": "Stage 4 load test"},
    )
    r.raise_for_status()
    project = r.json()
    slug = project["slug"]
    r = await client.post(
        f"{base}/api/v1/projects/{slug}/jobs",
        json={"job_type": "load.probe", "payload": {"src": "stage4"}},
    )
    r.raise_for_status()
    return slug, r.json()["id"]


async def _user(
    client: httpx.AsyncClient,
    base: str,
    slug: str,
    deadline: float,
    results: list[tuple[float, int, str]],
    counter: list[int],
) -> None:
    paths = []
    weights = []
    for method, tmpl, w in WORKLOAD:
        paths.append((method, tmpl.replace("{p}", slug)))
        weights.append(w)
    total_w = sum(weights)
    while time.monotonic() < deadline:
        roll = random.uniform(0, total_w)
        acc = 0.0
        method, path = paths[-1]
        for (m, p), w in zip(paths, weights):
            acc += w
            if roll <= acc:
                method, path = m, p
                break
        t0 = time.monotonic()
        try:
            if method == "GET":
                resp = await client.get(base + path)
            else:
                body = (
                    {"job_type": "load.probe",
                     "payload": {"n": counter[0]},
                     "idempotency_key": f"load-{counter[0]}-{uuid.uuid4().hex[:6]}"}
                    if path.endswith("/jobs")
                    else {}
                )
                counter[0] += 1
                resp = await client.post(base + path, json=body)
            results.append((time.monotonic() - t0, resp.status_code, path))
        except (httpx.HTTPError, asyncio.TimeoutError) as exc:
            results.append((time.monotonic() - t0, 0, f"{type(exc).__name__}"))


async def run_level(
    base: str,
    headers: dict[str, str],
    users: int,
    duration: float,
    slug: str,
) -> dict:
    results: list[tuple[float, int, str]] = []
    counter = [0]
    deadline = time.monotonic() + duration
    async with httpx.AsyncClient(
        headers=headers, timeout=TIMEOUT, limits=httpx.Limits(
            max_connections=users * 2, max_keepalive_connections=users
        )
    ) as client:
        tasks = [
            asyncio.create_task(_user(client, base, slug, deadline, results, counter))
            for _ in range(users)
        ]
        await asyncio.gather(*tasks)

    lat = [r[0] for r in results]
    errors = [r for r in results if r[1] == 0 or r[1] >= 500]
    by_code: dict[int, int] = {}
    for _, code, _ in results:
        by_code[code] = by_code.get(code, 0) + 1
    return {
        "users": users,
        "duration_s": round(duration, 1),
        "requests": len(results),
        "rps": round(len(results) / duration, 1),
        "errors": len(errors),
        "error_rate_pct": round(100 * len(errors) / max(1, len(results)), 2),
        "status_codes": by_code,
        "latency_ms": {
            "p50": round(1000 * _percentile(lat, 50), 1),
            "p90": round(1000 * _percentile(lat, 90), 1),
            "p95": round(1000 * _percentile(lat, 95), 1),
            "p99": round(1000 * _percentile(lat, 99), 1),
            "max": round(1000 * max(lat), 1) if lat else 0,
        },
    }


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.getenv("UGA_LOAD_BASE", "http://127.0.0.1:8010"))
    ap.add_argument("--api-key", default=os.getenv("UGA_LOAD_API_KEY", ""))
    ap.add_argument("--levels", default=os.getenv("UGA_LOAD_LEVELS", "1,5,10,25"))
    ap.add_argument("--duration", type=float,
                    default=float(os.getenv("UGA_LOAD_DURATION", "15")))
    ap.add_argument("--out", default=None,
                    help="output JSON path (default docs/audit/stage4_load_results.json)")
    args = ap.parse_args()

    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    levels = [int(x) for x in args.levels.split(",") if x.strip()]

    async with httpx.AsyncClient(headers=headers, timeout=TIMEOUT) as client:
        r = await client.get(f"{args.base}/api/v1/health")
        r.raise_for_status()
        slug, _job = await _setup(client, args.base)
        print(f"load project slug={slug} base={args.base} duration={args.duration}s")

        report = {"base": args.base, "levels": []}
        for users in levels:
            res = await run_level(args.base, headers, users, args.duration, slug)
            report["levels"].append(res)
            print(json.dumps(res))

        out = args.out or os.path.join(
            os.path.dirname(__file__), "..", "..", "..",
            "docs", "audit", "stage4_load_results.json",
        )
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
        print(f"wrote {out}")


if __name__ == "__main__":
    asyncio.run(main())
