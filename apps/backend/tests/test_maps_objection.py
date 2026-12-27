"""Objection classification + Google Maps prospect import tests."""
import os
import uuid

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database.models import Base, Prospect, Project
from app.services import prospect_signals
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
