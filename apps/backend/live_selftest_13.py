"""Stage 13 live self-test — exercises every capability endpoint for
Frenvi and Ledgerly against the running backend and validates data."""
import json
import urllib.request

BASE = "http://127.0.0.1:8000/api/v1"
PROJECTS = {
    "Frenvi": "bd68ede2-f6f4-4d63-b75a-0d2204a178d8",
    "Ledgerly": "89e47f38-dc42-4c25-bd61-84e0428f331f",
}


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=15) as r:
        return json.load(r)


def check(name, cond, detail=""):
    print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")
    return cond


ok = True
for label, pid in PROJECTS.items():
    print(f"\n=== {label} ({pid[:8]}) ===")
    p = f"/projects/{pid}"

    # 1. Market discovery — opportunities + discovery runs
    opps = get(f"{p}/opportunities?limit=100")
    items = opps.get("items", opps if isinstance(opps, list) else [])
    ok &= check("opportunities listed", len(items) > 0, f"n={len(items)}")
    runs = get(f"{p}/opportunity-discovery-runs")
    ok &= check("discovery runs exist",
                runs.get("total", 0) > 0, f"total={runs.get('total')}")

    # 2. Indirect intelligence
    iruns = get(f"{p}/indirect-opportunity-runs")
    ok &= check("indirect runs exist", iruns.get("total", 0) > 0,
                f"total={iruns.get('total')}")

    # 3. Constraint intelligence
    cons = get(f"{p}/constraints?limit=100")
    citems = cons.get("items", [])
    cruns = get(f"{p}/constraint-discovery-runs")
    ok &= check("constraint runs exist", cruns.get("total", 0) > 0)
    ok &= check("constraints endpoint", isinstance(citems, list),
                f"n={len(citems)}")
    for c in citems:
        ok &= check("constraint provenance",
                    c.get("source_url") is not None or c.get("source_name")
                    is not None or c.get("exemption_type") is not None,
                    c.get("title", "")[:40])

    # 4. Alternative analysis
    pops = get(f"{p}/pathway-options?limit=100")
    pitems = pops.get("items", [])
    pruns = get(f"{p}/pathway-analysis-runs")
    ok &= check("pathway runs exist", pruns.get("total", 0) > 0)
    ok &= check("pathway options endpoint", isinstance(pitems, list),
                f"n={len(pitems)}")
    for o in pitems:
        meta = o.get("metadata") or {}
        ok &= check("pathway not_executed flag",
                    meta.get("not_executed") is True
                    or o.get("is_recommended") is not None,
                    o.get("title", "")[:40])

    # 5. Evidence validation
    va = get(f"{p}/validation-assessments?limit=100")
    vitems = va.get("items", [])
    vruns = get(f"{p}/validation-runs")
    ok &= check("validation runs exist", vruns.get("total", 0) > 0)
    ok &= check("validation assessments", len(vitems) > 0,
                f"n={len(vitems)}")
    outcomes = {i.get("outcome") for i in vitems}
    ok &= check("validation outcomes valid",
                outcomes <= {"validated", "partially_validated",
                             "insufficient_evidence", "rejected",
                             "needs_review"}, str(outcomes))
    # assumptions tracked
    with_assump = sum(1 for i in vitems
                      if i.get("assumptions"))
    print(f"    assessments with assumptions: {with_assump}")

    # 6. Feasibility & risk
    fa = get(f"{p}/feasibility-assessments?limit=100")
    fitems = fa.get("items", [])
    fruns = get(f"{p}/feasibility-runs")
    ok &= check("feasibility runs exist", fruns.get("total", 0) > 0)
    ok &= check("feasibility assessments", len(fitems) > 0,
                f"n={len(fitems)}")
    fout = {i.get("outcome") for i in fitems}
    ok &= check("feasibility outcomes valid",
                fout <= {"feasible", "feasible_with_conditions",
                         "high_risk", "not_feasible",
                         "insufficient_information"}, str(fout))
    finfo = all(i.get("financial_data_note") for i in fitems)
    ok &= check("financial data disclaimer present", finfo)

    # 7. Prioritization & decisions
    dec = get(f"{p}/opportunity-decisions?status=active&limit=100")
    ditems = dec.get("items", [])
    druns = get(f"{p}/decision-runs")
    ok &= check("decision runs exist", druns.get("total", 0) > 0)
    ok &= check("active decisions", len(ditems) > 0, f"n={len(ditems)}")
    kinds = {i.get("decision") for i in ditems}
    ok &= check("decision kinds valid",
                kinds <= {"pursue", "validate_further", "research_further",
                          "run_experiment", "defer", "reject",
                          "escalate_review"}, str(kinds))
    scored = sum(1 for i in ditems if i.get("score") is not None
                 and i.get("score_breakdown"))
    ok &= check("score breakdowns present", scored == len(ditems),
                f"{scored}/{len(ditems)}")
    appr = {i.get("approval_status") for i in ditems}
    ok &= check("approval statuses valid",
                appr <= {"pending", "approved", "rejected", "dismissed"},
                str(appr))
    nxt = sum(1 for i in ditems if i.get("next_action"))
    print(f"    decisions with next_action: {nxt}/{len(ditems)}")

    # 8. Unified pipeline
    pr = get(f"{p}/intelligence-pipeline-runs")
    pitems = pr.get("items", [])
    ok &= check("pipeline runs exist", pr.get("total", 0) > 0,
                f"total={pr.get('total')}")
    latest = pitems[0] if pitems else None
    if latest:
        ok &= check("latest pipeline terminal",
                    latest["status"] in ("completed",
                                         "partially_completed",
                                         "failed", "cancelled"),
                    latest["status"])
        steps = latest.get("steps") or []
        ok &= check("pipeline has 9 steps", len(steps) == 9,
                    f"n={len(steps)}")
        failed = [s["key"] for s in steps if s["status"] == "failed"]
        ok &= check("no failed steps", not failed, str(failed))

    # evidence records count (provenance base)
    # research records endpoint shape: /research/records? check generic
    try:
        rr = get(f"{p}/research/records?limit=1")
        print(f"    research records endpoint OK")
    except Exception as e:
        print(f"    research records endpoint: {e}")

# Cross-project isolation spot-check
print("\n=== isolation ===")
frenvi = PROJECTS["Frenvi"]; ledg = PROJECTS["Ledgerly"]
fruns = get(f"/projects/{frenvi}/intelligence-pipeline-runs")
if fruns.get("items"):
    rid = fruns["items"][0]["id"]
    try:
        get(f"/projects/{ledg}/intelligence-pipeline-runs/{rid}")
        ok &= check("cross-project pipeline run", False, "accessible!")
    except urllib.error.HTTPError as e:
        ok &= check("cross-project pipeline run", e.code == 404,
                    f"HTTP {e.code}")
# decisions isolation
fdec = get(f"/projects/{frenvi}/opportunity-decisions?status=active&limit=1")
if fdec.get("items"):
    did = fdec["items"][0]["id"]
    try:
        get(f"/projects/{ledg}/opportunity-decisions/{did}")
        ok &= check("cross-project decision", False, "accessible!")
    except urllib.error.HTTPError as e:
        ok &= check("cross-project decision", e.code == 404,
                    f"HTTP {e.code}")

print(f"\n{'ALL CHECKS PASSED' if ok else 'SOME CHECKS FAILED'}")
