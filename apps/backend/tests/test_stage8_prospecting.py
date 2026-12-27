"""Stage 8 prospecting tests — profiles, queries, scoring, dedup, engine, API."""

import asyncio
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.models import (
    Base, Prospect, ProspectDiscoveryRun, ProspectEvidence, Project,
    TargetProfile,
)
from app.prospecting.queries import build_prospect_queries
from app.prospecting.scoring import score_prospect
from app.services.prospecting import (
    DiscoveryService, ProspectService, TargetProfileService,
)
from app.schemas.prospecting import (
    DiscoveryRunCreate, ProspectReviewUpdate, TargetProfileCreate,
    TargetProfileUpdate,
)


@pytest.fixture()
def session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool)
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine)
    s = sf()
    s.add(Project(id="p1", name="Frenvi", slug="frenvi", category="other",
                  owner="default"))
    s.add(Project(id="p2", name="Other", slug="other", category="saas",
                  owner="default"))
    s.commit()
    yield s
    s.close()


def _profile(**kw):
    base = dict(name="US Restaurants", target_type="employer",
                industries=["restaurants", "hospitality"],
                geography="United States",
                keywords=["hiring", "staff"],
                business_needs="part-time staffing",
                excluded_industries=["gambling"])
    base.update(kw)
    return TargetProfileCreate(**base)


# ── profiles ─────────────────────────────────────────────────────────────

def test_profile_crud(session):
    svc = TargetProfileService(session)
    p = svc.create_profile(_profile(), project_id="p1")
    assert p.id and p.project_id == "p1"
    p2 = svc.create_profile(_profile(name="Second"), project_id="p1")
    assert len(svc.list_profiles("p1")) == 2
    upd = svc.update_profile(p.id, TargetProfileUpdate(
        geography="Canada"), project_id="p1")
    assert upd.geography == "Canada"
    svc.set_active(p2.id, False, project_id="p1")
    assert svc.get_profile(p2.id, "p1").is_active is False


def test_profile_project_isolation(session):
    from app.core.errors import NotFoundError
    svc = TargetProfileService(session)
    p = svc.create_profile(_profile(), project_id="p1")
    with pytest.raises(NotFoundError):
        svc.get_profile(p.id, "p2")
    with pytest.raises(NotFoundError):
        svc.update_profile(p.id, TargetProfileUpdate(name="x"), "p2")
    assert svc.list_profiles("p2") == []


# ── queries ──────────────────────────────────────────────────────────────

def test_query_generation_multiple_focused():
    qs = build_prospect_queries(
        {"industries": ["restaurants", "retail"], "geography": "US",
         "keywords": ["hiring"], "target_type": "employer"},
        {"name": "Frenvi"}, cap=4)
    assert len(qs) >= 2
    assert all(len(q) < 200 for q in qs)
    assert any("restaurant" in q.lower() for q in qs)
    assert len(set(q.lower() for q in qs)) == len(qs)


def test_query_generation_sparse_profile():
    qs = build_prospect_queries({}, {"name": "Acme"}, cap=3)
    assert qs == ["Acme"] or qs


# ── scoring ──────────────────────────────────────────────────────────────

def _prof(**kw):
    d = {"industries": ["restaurants"], "geography": "United States",
         "target_type": "employer", "keywords": ["hiring"],
         "business_needs": "part-time staffing",
         "excluded_industries": ["gambling"]}
    d.update(kw)
    return d


def test_score_high_match():
    r = score_prospect(
        _prof(),
        {"name": "Joe's Restaurant", "industry": "restaurants",
         "geography": "United States", "prospect_type": "employer",
         "description": "restaurant hiring part-time staff"},
        evidence_count=2, fetched_count=1)
    assert r["score"] > 60
    assert r["computed_by"] == "deterministic"
    assert "breakdown" in r and len(r["breakdown"]) == 7
    assert "entity_confidence" in r["breakdown"]


def test_score_exclusion_penalty():
    r = score_prospect(
        _prof(),
        {"name": "Casino", "industry": "gambling",
         "geography": "United States", "prospect_type": "employer"},
        evidence_count=1, fetched_count=0)
    assert r["score"] < 50
    assert r["exclusion_reasons"]


def test_score_missing_evidence_lower():
    base = {"name": "Cafe", "industry": "restaurants",
            "geography": "United States", "prospect_type": "employer",
            "description": "cafe hiring"}
    with_ev = score_prospect(_prof(), base, evidence_count=3,
                             fetched_count=3)["score"]
    no_ev = score_prospect(_prof(), base, evidence_count=0)["score"]
    assert with_ev > no_ev


# ── prospect service ─────────────────────────────────────────────────────

def _mk_prospect(session, **kw):
    d = dict(project_id="p1", name="Joe's Diner",
             normalized_name="joe s diner", normalized_domain="joes.com",
             prospect_type="employer", website="https://joes.com",
             qualification_score=55.0, qualification_status="discovered",
             verification_status="unverified")
    d.update(kw)
    p = Prospect(id=str(uuid.uuid4()), **d)
    session.add(p)
    session.commit()
    return p


def test_prospect_filters_and_review(session):
    _mk_prospect(session)
    _mk_prospect(session, name="Retail Co", normalized_name="retail co",
                 normalized_domain="retail.com", industry="retail",
                 geography="Canada")
    svc = ProspectService(session)
    items, total = svc.list_prospects("p1")
    assert total == 2
    items, _ = svc.list_prospects("p1", geography="canada")
    assert len(items) == 1 and items[0].name == "Retail Co"
    items, _ = svc.list_prospects("p1", q="diner")
    assert len(items) == 1
    p = svc.review_prospect(items[0].id if items else "",
                            ProspectReviewUpdate(), "p1") if items else None
    target = svc.list_prospects("p1", q="diner")[0][0]
    svc.review_prospect(target.id,
                        ProspectReviewUpdate(
                            qualification_status="qualified",
                            review_notes="good fit", tags=["warm"]),
                        "p1")
    got = svc.get_prospect(target.id, "p1")
    assert got.qualification_status == "qualified"
    assert (got.metadata_json or {}).get("tags") == ["warm"]


def test_prospect_isolation(session):
    from app.core.errors import NotFoundError
    p = _mk_prospect(session)
    svc = ProspectService(session)
    with pytest.raises(NotFoundError):
        svc.get_prospect(p.id, "p2")
    assert svc.list_prospects("p2")[1] == 0


def test_csv_export(session):
    _mk_prospect(session)
    csv_text = ProspectService(session).export_csv("p1")
    assert "Joe's Diner" in csv_text and "name" in csv_text.splitlines()[0]


# ── discovery run service ────────────────────────────────────────────────

def test_discovery_run_creation_and_cancel(session):
    svc = TargetProfileService(session)
    prof = svc.create_profile(_profile(), project_id="p1")
    ds = DiscoveryService(session, queue=None)
    run = asyncio.run(ds.create_run("p1", DiscoveryRunCreate(
        target_profile_id=prof.id, max_queries=2), actor="default"))
    assert run.status == "pending" and run.job_id
    cancelled = ds.cancel_run(run.id, "p1", actor="default")
    assert cancelled.status == "cancelled"
    items, total = ds.list_runs("p1")
    assert total == 1


def test_discovery_requires_active_profile(session):
    from app.core.errors import ConflictError, NotFoundError
    svc = TargetProfileService(session)
    prof = svc.create_profile(_profile(), project_id="p1")
    svc.set_active(prof.id, False, project_id="p1")
    ds = DiscoveryService(session, queue=None)
    with pytest.raises(ConflictError):
        asyncio.run(ds.create_run("p1", DiscoveryRunCreate(
            target_profile_id=prof.id), actor="default"))
    with pytest.raises(NotFoundError):
        asyncio.run(ds.create_run("p1", DiscoveryRunCreate(
            target_profile_id="nonexistent"), actor="default"))


# ── engine: dedup + persistence (mocked connector/fetcher) ───────────────

def _fake_result(title, url, content="snippet"):
    from app.intelligence.connectors import SourceResult
    return SourceResult(type="search_result", ref=url, title=title,
                        url=url, content=content, connector="fake",
                        simulated=False, metadata={})


def test_normalize_domain():
    from app.prospecting.engine import normalize_domain
    assert normalize_domain("https://www.Joes.com/path") == "joes.com"
    assert normalize_domain("HTTP://Example.COM:8080/x") == "example.com"
    assert normalize_domain("") is None
    assert normalize_domain(None) is None


def test_score_deterministic_reproducible():
    prof = _prof()
    prospect = {"name": "Test", "industry": "restaurants",
                "geography": "United States", "prospect_type": "employer",
                "description": "hiring staff"}
    a = score_prospect(prof, prospect, evidence_count=1,
                       fetched_count=1)
    b = score_prospect(prof, prospect, evidence_count=1,
                       fetched_count=1)
    assert a["score"] == b["score"]
    assert a["score_version"] == b["score_version"]


# ── Stage 8.1: entity extraction & classification ────────────────────────

from app.prospecting.entities import (
    EnrichmentBatch, classify_candidate, classify_source,
    clean_org_name, extract_org_from_title,
)


def test_classify_source_types():
    assert classify_source("https://www.yelp.com/biz/joes-diner",
                           "", "hn_algolia") == "directory_listing"
    assert classify_source("https://news.ycombinator.com/item?id=1",
                           "", "hn_algolia") == "community_discussion"
    assert classify_source("https://example.com/news/story-2024",
                           "", "x") == "news_article"
    assert classify_source("https://company.com/careers", "we are hiring",
                           "x") == "job_posting"
    assert classify_source("https://irs.gov/forms", "", "x") == "government"


def test_article_title_never_becomes_org_name():
    # An article headline must NOT be extracted as an organization.
    title = "Why restaurants in the United States can't get staff"
    assert extract_org_from_title(
        title, "https://example.com/news/x", "news_article") is None
    assert extract_org_from_title(
        title, "https://news.ycombinator.com/item?id=1",
        "community_discussion") is None


def test_directory_listing_extracts_business_name():
    name = extract_org_from_title(
        "Joe's Diner - Austin, TX", "https://yelp.com/biz/x",
        "directory_listing")
    assert name and "diner" in name.lower()


def test_job_posting_extracts_employer():
    name = extract_org_from_title(
        "Joe's Diner is hiring part-time staff",
        "https://indeed.com/viewjob", "job_posting")
    assert name and "diner" in name.lower()


def test_clean_org_name_rejects_junk():
    assert clean_org_name("Ask HN: Too Good to Go?") is None
    assert clean_org_name("Breaking: local restaurant opens") is None
    assert clean_org_name("Home") is None
    assert clean_org_name("Joe's Diner") == "Joe's Diner"


def test_classify_candidate_mapping():
    assert classify_candidate("news_article", False, True) == \
        "article_only"
    assert classify_candidate("directory_listing", True, True) == \
        "directory_listing"
    assert classify_candidate("job_posting", True, True) == "job_posting"
    assert classify_candidate("organization_website", True, True) == \
        "identified_organization"
    assert classify_candidate("news_article", True, False) == \
        "mentioned_organization"


def test_enrichment_batch_validation():
    ok = EnrichmentBatch.model_validate({
        "sources": [{
            "source_url": "https://a.com", "source_type": "blog",
            "organizations": [
                {"name": "Acme", "role": "mentioned",
                 "industry": "retail", "confidence": 0.7}]}]})
    assert ok.sources[0].organizations[0].name == "Acme"
    # Tolerant contract: unknown source_type strings are accepted and
    # sanitized by the engine rather than rejecting the whole batch.
    tolerant = EnrichmentBatch.model_validate({
        "sources": [{"source_url": "https://a.com",
                     "source_type": "news"}]})
    assert tolerant.sources[0].source_type == "news"


def test_score_entity_confidence_factor():
    prof = _prof()
    prospect = {"name": "X", "industry": "restaurants",
                "geography": "United States",
                "prospect_type": "employer", "description": "hiring"}
    hi = score_prospect(prof, prospect, evidence_count=2,
                        fetched_count=2, entity_confidence=0.9)
    lo = score_prospect(prof, prospect, evidence_count=2,
                        fetched_count=2, entity_confidence=0.1)
    assert hi["score"] > lo["score"]
    assert hi["score_version"] == "prospect-score-v2"
    assert hi["breakdown"]["entity_confidence"]["subscore"] == 0.9


# ── Stage 8 defect pass: generic names + map_poi ─────────────────────────

def test_generic_category_names_rejected():
    for bad in ["Restaurants", "Cafe", "Coffee Shop", "Bar",
                "Business Listing", "Search Results", "The Gym"]:
        assert clean_org_name(bad) is None, bad
    # Legitimate short/unusual names must survive.
    assert clean_org_name("Joe's") == "Joe's"
    assert clean_org_name("IKEA") == "IKEA"
    assert clean_org_name("The UPS Store") == "The UPS Store"


def test_map_poi_classification():
    assert classify_candidate("map_poi", True, False) == \
        "identified_organization"
    assert classify_candidate("map_poi", False, False) == "unidentified"
    name = extract_org_from_title("Starbucks", "https://osm.org/x",
                                  "map_poi")
    assert name == "Starbucks"
    assert extract_org_from_title("Restaurants", "https://osm.org/x",
                                  "map_poi") is None


# ── OSM website enrichment ─────────────────────────────────────────────

class _SR:
    def __init__(self, url, title=""):
        self.url = url
        self.title = title


def test_enrich_pick_skips_aggregators_and_prefers_name_domain():
    from app.prospecting.engine import _enrich_pick
    results = [
        _SR("https://www.zomato.com/bangalore/x", "Zomato"),
        _SR("https://www.tripadvisor.in/Restaurant_Review-x", "TA"),
        _SR("https://magicpin.com/hyderabad/y", "MagicPin"),
        _SR("https://blog.example.com/review", "A food blog"),
        _SR("https://www.annahar-cafe.com/", "Annahar Cafe"),
        _SR("https://directory.example.in/list", "Directory"),
    ]
    # name token 'annahar' appears in domain -> chosen over blog/directory
    url, kind = _enrich_pick(results, "Annahar Cafe")
    assert url == "https://www.annahar-cafe.com/" and kind == "domain"
    # nothing usable -> None (caller records a miss)
    assert _enrich_pick(results[:3], "Obscure Place") == (None, "none")
    # title-only match is allowed but flagged weaker
    url2, kind2 = _enrich_pick(
        [_SR("https://unrelated-domain.example/x", "Cafe Mocha Menu")],
        "Cafe Mocha")
    assert kind2 == "title"


def test_enrich_osm_pois_dedupes_and_bounds(monkeypatch):
    import asyncio
    from app.prospecting import engine

    class _FakeSx:
        name = "searxng"

        def __init__(self, settings):
            pass

        async def search(self, q, max_results=8, timeout=None):
            if "Second" in q:
                return [_SR("https://www.second-place.com/",
                            "Second Place")]
            return [_SR("https://www.real-place.com/", "Real Place")]

    monkeypatch.setattr(engine, "get_connector",
                        lambda n: (lambda s: _FakeSx(s))
                        if n == "searxng" else None)
    pool = [
        {"title": "Real Place", "url": "https://openstreetmap.org/n/1",
         "osm_meta": {"osm_type": "n", "osm_id": 1, "has_website": False}},
        {"title": "Real Place", "url": "https://openstreetmap.org/n/1",
         "osm_meta": {"osm_type": "n", "osm_id": 1, "has_website": False}},
        {"title": "Second Place", "url": "https://openstreetmap.org/n/2",
         "osm_meta": {"osm_type": "n", "osm_id": 2, "has_website": False}},
    ]
    stats: dict = {}

    class _Run:
        status = "running"

    out = asyncio.run(engine._enrich_osm_pois(
        pool, 10, {"geography": "Hyderabad"}, None, stats, _Run()))
    assert stats["osm_pois_unique"] == 2
    assert len(out) == 2
    assert all(c["provider"] == "osm_enrich" for c in out)
    assert all(c["det_name"] for c in out)
    assert out[0]["url"] == "https://www.real-place.com/"
    assert out[0]["domain"] == "real-place.com"
