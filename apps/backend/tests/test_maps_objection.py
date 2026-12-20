"""Objection classification + Google Maps prospect import tests."""
import os
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.models import Base, Prospect, Project
from app.services import maps_scraper, prospect_signals
from app.services.email_parse import parse_raw_message
from app.services.reply_classifier import classify_reply

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark_db = pytest.mark.skipif(not TEST_DB, reason="no test db")


# ── Objection classification (pure) ───────────────────────────────────────

def _cls(body, subject="Re: intro"):
    raw = (f"From: p@acme.com\r\nTo: o@uga.local\r\nSubject: {subject}\r\n"
           f"Content-Type: text/plain\r\n\r\n{body}").encode()
    return classify_reply(parse_raw_message(raw))


def test_objection_competitor():
    c = _cls("We already use HubSpot for this, no need.")
    assert c.klass == "objection"
    assert c.flags.get("objection_type") == "competitor"
    assert float(c.confidence) >= 0.75


def test_objection_complexity():
    c = _cls("Sounds complicated. We don't have time to implement "
             "anything new this quarter.")
    assert c.klass == "objection"
    assert c.flags.get("objection_type") == "complexity"


def test_objection_need():
    c = _cls("I'm not sure this is relevant for us, to be honest.")
    # 'relevant for us' → fit/need family; must be objection or other,
    # never interested.
    assert c.klass in ("objection", "other")


def test_hard_decline_not_objection():
    c = _cls("Not interested, please remove me.")
    assert c.klass == "unsubscribe"


def test_decline_without_optout_not_objection():
    c = _cls("We're not interested.")
    assert c.klass != "objection"


def test_price_objection_stays_out_of_objection_class():
    # Money objections must not be auto-handled as objections — the
    # human-required guard catches them downstream anyway.
    c = _cls("It's too expensive for us right now.")
    assert c.klass != "objection"


def test_plain_question_unaffected():
    c = _cls("How does pricing work?")
    assert c.klass == "question"


# ── Signal observations (pure) ────────────────────────────────────────────

def test_maps_entry_observations():
    entry = {
        "title": "Cafe Athens", "review_rating": 4.2,
        "review_count": 120, "web_site": "https://cafe.example.com",
        "phone": "+30 210 000 0000", "emails": ["hi@cafe.example.com"],
        "order_online": [{"link": "https://order.example.com"}],
        "owner": {"name": "Yiannis"},
        "price_range": "$$", "timezone": "Europe/Athens",
        "category": "Cafe", "categories": ["Cafe", "Coffee shop"],
    }
    obs = {o.code: o for o in prospect_signals.maps_entry_observations(
        entry, rank=3)}
    assert obs["MAPS_POSITION"].value == 3
    assert obs["REVIEW_RATING"].value == 4.2
    assert obs["REVIEW_COUNT"].value == 120
    assert obs["NO_WEBSITE"].value is False
    assert obs["EMAIL_FOUND"].value is True
    assert obs["PHONE_ONLY"].value is False
    assert obs["HAS_ONLINE_ORDERING"].value is True
    assert obs["HAS_OWNER_INFO"].value is True
    assert obs["PRICE_RANGE"].value == "$$"
    assert obs["MAPS_TIMEZONE"].value == "Europe/Athens"
    assert obs["CATEGORY"].value == "Cafe"


def test_maps_entry_no_website_signals():
    entry = {"title": "Diner", "phone": "123", "web_site": "",
             "emails": []}
    obs = {o.code: o for o in prospect_signals.maps_entry_observations(
        entry, rank=1)}
    assert obs["NO_WEBSITE"].value is True
    assert obs["PHONE_ONLY"].value is True
    assert obs["EMAIL_FOUND"].value is False


def test_record_signals_unknown_code_skipped():
    class _P:
        id = "p1"
        project_id = "pr1"
        metadata_json = {}
    p = _P()
    n = prospect_signals.record_signals(
        None, p, [
            prospect_signals.SignalObservation("REVIEW_COUNT", 5,
                                               source="t"),
            prospect_signals.SignalObservation("NOT_A_SIGNAL", 1,
                                               source="t"),
        ], evidence=False)
    assert n == 1
    assert p.metadata_json["signals"]["REVIEW_COUNT"]["value"] == 5


def test_run_scrape_disabled(monkeypatch):
    monkeypatch.setenv("UGA_MAPS_SCRAPER_MODE", "off")
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        r = maps_scraper.run_scrape(["cafes in Athens"])
        assert r["ok"] is False
        assert r["error"] == "maps_scraper_disabled"
    finally:
        get_settings.cache_clear()


def test_run_scrape_empty_queries(monkeypatch):
    monkeypatch.setenv("UGA_MAPS_SCRAPER_MODE", "off")
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        r = maps_scraper.run_scrape(["  ", ""])
        assert r["ok"] is False
        assert r["error"] == "no_queries"
    finally:
        get_settings.cache_clear()


# ── Import into prospects (DB) ────────────────────────────────────────────

@pytest.fixture()
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S()
    yield s
    s.close()
    eng.dispose()


@pytest.fixture()
def project(session):
    p = Project(id=str(uuid.uuid4()), name="Maps",
                slug=f"maps-{uuid.uuid4().hex[:8]}")
    session.add(p)
    session.commit()
    yield p
    # cascade removes prospects via project delete
    session.delete(p)
    session.commit()


@pytestmark_db
def test_import_results_creates_prospects_with_signals(session, project):
    entries = [
        {"title": "Cafe Test", "web_site": "https://cafetest.example.com",
         "category": "Cafe", "review_rating": 4.5, "review_count": 88,
         "phone": "+30 1", "emails": ["owner@cafetest.example.com"],
         "address": {"city": "Athens"}},
        {"title": "NoSite Diner", "phone": "+30 2", "web_site": "",
         "emails": [], "address": {"city": "Athens"}},
    ]
    stats = maps_scraper.import_results(
        session, project.id, entries, actor="test")
    session.commit()
    assert stats["created"] == 2
    prospects = session.scalars(select(Prospect).where(
        Prospect.project_id == project.id)).all()
    assert len(prospects) == 2
    by_name = {p.name: p for p in prospects}
    cafe = by_name["Cafe Test"]
    assert cafe.normalized_domain == "cafetest.example.com"
    assert cafe.discovery_source == "google_maps"
    sig = prospect_signals.get_signals(cafe)
    assert sig["REVIEW_RATING"]["value"] == 4.5
    assert sig["EMAIL_FOUND"]["value"] is True
    assert sig["MAPS_POSITION"]["value"] == 1
    diner = by_name["NoSite Diner"]
    dsig = prospect_signals.get_signals(diner)
    assert dsig["NO_WEBSITE"]["value"] is True
    assert dsig["PHONE_ONLY"]["value"] is True


@pytestmark_db
def test_import_results_dedupes_by_domain(session, project):
    entry = {"title": "Cafe Test", "web_site": "https://www.cafetest.example.com",
             "category": "Cafe", "review_count": 10}
    maps_scraper.import_results(session, project.id, [entry], actor="t")
    session.commit()
    # Second run, same domain, updated rating — should update, not dup.
    entry2 = dict(entry, review_rating=4.9, review_count=11)
    stats = maps_scraper.import_results(session, project.id, [entry2],
                                        actor="t")
    session.commit()
    assert stats["created"] == 0
    assert stats["updated"] == 1
    rows = session.scalars(select(Prospect).where(
        Prospect.project_id == project.id,
        Prospect.normalized_domain == "cafetest.example.com")).all()
    assert len(rows) == 1
    sig = prospect_signals.get_signals(rows[0])
    assert sig["REVIEW_RATING"]["value"] == 4.9
