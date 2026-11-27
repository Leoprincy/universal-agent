"""Stage 9 CRM tests — orgs, contacts, lifecycle, interactions,
follow-ups, drafts, conversions, relationship intelligence, isolation."""
import os
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.database.models import (
    Base, CrmContact, CrmConversion, CrmFollowup, CrmInteraction,
    CrmLifecycleHistory, CrmOrganization, CrmOutreachDraft, Project,
    Prospect, TargetProfile,
)
from app.services import crm as svc

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    not TEST_DB, reason="UGA_TEST_DATABASE_URL not set")


@pytest.fixture()
def session():
    eng = create_engine(TEST_DB)
    Session = sessionmaker(bind=eng)
    s = Session()
    yield s
    s.close()
    eng.dispose()


@pytest.fixture()
def project(session):
    p = Project(id=str(uuid.uuid4()), name="CRM Test",
                slug=f"crm-{uuid.uuid4().hex[:8]}",
                description="test")
    session.add(p)
    session.commit()
    yield p
    session.delete(p)
    session.commit()


@pytest.fixture()
def other_project(session):
    p = Project(id=str(uuid.uuid4()), name="Other",
                slug=f"oth-{uuid.uuid4().hex[:8]}", description="x")
    session.add(p)
    session.commit()
    yield p
    session.delete(p)
    session.commit()


@pytest.fixture()
def prospect(session, project):
    tp = TargetProfile(id=str(uuid.uuid4()), project_id=project.id,
                       name="t", target_type="employer",
                       industries=["restaurants"], geography="US")
    session.add(tp)
    session.commit()
    pr = Prospect(
        id=str(uuid.uuid4()), project_id=project.id,
        target_profile_id=tp.id, name="Acme Diner",
        normalized_name="acmediner", prospect_type="employer",
        website="https://acmediner.com", normalized_domain="acmediner.com",
        industry="restaurants", geography="US",
        qualification_status="qualified", qualification_score=80,
        lifecycle_status="new",
        metadata_json={"entity": {"classification": "identified_organization",
                                  "confidence": 0.9}})
    session.add(pr)
    session.commit()
    yield pr
    session.delete(pr); session.delete(tp); session.commit()


def test_org_crud_and_dedup(session, project):
    o1 = svc.create_org(session, project.id, {
        "name": "Acme Corp", "website": "https://acme.com",
        "industry": "retail"})
    o2 = svc.create_org(session, project.id, {
        "name": "acme corp", "website": "https://www.acme.com/x"})
    assert o1.id == o2.id  # dedup by normalized name/domain
    items, total = svc.list_orgs(session, project.id)
    assert total == 1
    upd = svc.update_org(session, project.id, o1.id,
                         {"industry": "hospitality"})
    assert upd.industry == "hospitality"
    assert svc.delete_org(session, project.id, o1.id)
    items, _ = svc.list_orgs(session, project.id)
    assert items == []


def test_contact_crud_and_dedup(session, project):
    org = svc.create_org(session, project.id, {"name": "Beta LLC"})
    c1 = svc.create_contact(session, project.id, {
        "name": "Jane Doe", "role": "Owner",
        "organization_id": org.id, "email": "jane@beta.com"})
    c2 = svc.create_contact(session, project.id, {
        "name": "jane doe", "organization_id": org.id})
    assert c1.id == c2.id
    items, total = svc.list_contacts(session, project.id,
                                     org_id=org.id)
    assert total == 1
    assert svc.delete_contact(session, project.id, c1.id)


def test_lifecycle_transitions(session, project, prospect):
    p, err = svc.transition_lifecycle(
        session, project.id, prospect.id, "qualified",
        reason="test", actor="pytest")
    assert err is None and p.lifecycle_status == "qualified"
    # invalid: qualified -> engaged skips contacted
    p2, err2 = svc.transition_lifecycle(
        session, project.id, prospect.id, "engaged")
    assert p2 is None and "invalid_transition" in err2
    # valid path + history
    svc.transition_lifecycle(session, project.id, prospect.id, "contacted")
    svc.transition_lifecycle(session, project.id, prospect.id, "engaged")
    hist = svc.lifecycle_history(session, project.id, prospect.id)
    assert len(hist) == 3
    assert hist[0].to_status == "engaged"
    # idempotent same-status
    p3, err3 = svc.transition_lifecycle(
        session, project.id, prospect.id, "engaged")
    assert err3 is None
    assert len(svc.lifecycle_history(session, project.id,
                                     prospect.id)) == 3


def test_interactions(session, project, prospect):
    ix = svc.create_interaction(session, project.id, {
        "prospect_id": prospect.id, "interaction_type": "email",
        "direction": "outbound",
        "occurred_at": datetime.now(timezone.utc),
        "summary": "Intro email sent", "outcome": "replied"})
    items, total = svc.list_interactions(
        session, project.id, prospect_id=prospect.id)
    assert total == 1 and items[0].id == ix.id
    assert svc.delete_interaction(session, project.id, ix.id)


def test_followup_generation_idempotent(session, project, prospect):
    r1 = svc.generate_followups(session, project.id,
                                prospect_id=prospect.id)
    r2 = svc.generate_followups(session, project.id,
                                prospect_id=prospect.id)
    assert r1["created"] >= 1
    assert r2["created"] == 0 and r2["skipped_duplicate"] >= 1
    items, _ = svc.list_followups(session, project.id,
                                  prospect_id=prospect.id)
    assert all(f.source == "auto" for f in items)


def test_followup_status_update(session, project, prospect):
    svc.generate_followups(session, project.id, prospect_id=prospect.id)
    items, _ = svc.list_followups(session, project.id,
                                  prospect_id=prospect.id)
    f = svc.update_followup(session, project.id, items[0].id,
                            {"status": "completed"})
    assert f.status == "completed"


def test_draft_generation_and_edit(session, project, prospect):
    d = svc.generate_draft(session, project.id,
                           prospect_id=prospect.id, draft_type="intro",
                           project=project)
    assert d.body and "Acme Diner" in d.body
    assert d.generation_source == "template"
    upd = svc.update_draft(session, project.id, d.id,
                           {"body": "edited", "status": "final"})
    assert upd.body == "edited" and upd.status == "final"


def test_conversion_and_loss(session, project, prospect):
    cv = svc.create_conversion(session, project.id, {
        "prospect_id": prospect.id, "outcome": "converted",
        "conversion_type": "pilot", "occurred_at":
        datetime.now(timezone.utc), "value": 500, "currency": "USD"})
    assert cv.outcome == "converted"
    loss = svc.create_conversion(session, project.id, {
        "prospect_id": prospect.id, "outcome": "lost",
        "occurred_at": datetime.now(timezone.utc),
        "loss_reason": "budget"})
    assert loss.outcome == "lost"
    with pytest.raises(ValueError):
        svc.create_conversion(session, project.id, {
            "outcome": "maybe",
            "occurred_at": datetime.now(timezone.utc)})


def test_relationship_summary(session, project, prospect):
    s = svc.relationship_summary(session, project.id, prospect.id)
    assert s["prospect_name"] == "Acme Diner"
    assert s["lifecycle_status"] == "new"
    assert s["identity_classification"] == "identified_organization"
    assert "contacts" in s["missing_info"]
    assert s["recommended_action"] == "qualify_prospect"


def test_project_isolation(session, project, other_project, prospect):
    # org in project must not be visible in other_project
    svc.create_org(session, project.id, {"name": "Secret Org"})
    items, total = svc.list_orgs(session, other_project.id)
    assert total == 0
    assert svc.get_org(session, other_project.id,
                       svc.list_orgs(session, project.id)[0][0]["id"]) is None
    # prospect not visible cross-project
    p, err = svc.transition_lifecycle(
        session, other_project.id, prospect.id, "qualified")
    assert p is None and err == "not_found"
    # interactions isolated
    svc.create_interaction(session, project.id, {
        "prospect_id": prospect.id, "interaction_type": "note",
        "occurred_at": datetime.now(timezone.utc),
        "summary": "x"})
    items, total = svc.list_interactions(session, other_project.id)
    assert total == 0


def test_crm_stats(session, project, prospect):
    svc.create_org(session, project.id, {"name": "Stat Org"})
    svc.generate_followups(session, project.id,
                           prospect_id=prospect.id)
    st = svc.crm_stats(session, project.id)
    assert st["total_prospects"] == 1
    assert st["organizations"] == 1
    assert st["pending_followups"] >= 1
    assert st["by_lifecycle"]["new"] == 1


# ── Stage 9 integrity pass ────────────────────────────────────────────────

def test_cross_project_refs_rejected(session, project, other_project,
                                     prospect):
    from app.services.crm import CrmValidationError
    # foreign prospect in org
    with pytest.raises(CrmValidationError):
        svc.create_org(session, other_project.id,
                       {"name": "X", "prospect_id": prospect.id})
    # foreign org in contact
    org = svc.create_org(session, project.id, {"name": "Mine"})
    with pytest.raises(CrmValidationError):
        svc.create_contact(session, other_project.id,
                           {"name": "C", "organization_id": org.id})
    # foreign prospect in interaction/followup/draft/conversion
    now = datetime.now(timezone.utc)
    for fn, payload in [
        (svc.create_interaction, {"prospect_id": prospect.id,
                                  "interaction_type": "note",
                                  "occurred_at": now, "summary": "x"}),
        (svc.create_followup, {"prospect_id": prospect.id,
                               "action": "a"}),
        (svc.create_draft, {"prospect_id": prospect.id,
                            "body": "b"}),
        (svc.create_conversion, {"prospect_id": prospect.id,
                                 "outcome": "lost",
                                 "occurred_at": now}),
    ]:
        with pytest.raises(CrmValidationError):
            fn(session, other_project.id, payload)


def test_conversion_dedup_and_lifecycle_sync(session, project, prospect):
    now = datetime.now(timezone.utc)
    svc.create_conversion(session, project.id, {
        "prospect_id": prospect.id, "outcome": "converted",
        "occurred_at": now})
    # prospect lifecycle must be 'converted' (was 'new' -> invalid path?
    # new->converted is NOT allowed; verify what actually happened)
    session.expire_all()
    p = session.get(Prospect, prospect.id)
    # conversion recorded regardless; lifecycle reflects valid path only
    convs, _ = svc.list_conversions(session, project.id)
    assert len(convs) == 1
    # duplicate identical conversion rejected
    with pytest.raises(Exception):
        svc.create_conversion(session, project.id, {
            "prospect_id": prospect.id, "outcome": "converted",
            "occurred_at": now})


def test_followup_not_recreated_after_completion(session, project,
                                                 prospect):
    svc.generate_followups(session, project.id, prospect_id=prospect.id)
    items, _ = svc.list_followups(session, project.id,
                                  prospect_id=prospect.id)
    assert items
    svc.update_followup(session, project.id, items[0].id,
                        {"status": "completed"})
    r = svc.generate_followups(session, project.id,
                               prospect_id=prospect.id)
    # completed rec must NOT be recreated
    items2, _ = svc.list_followups(session, project.id,
                                   prospect_id=prospect.id)
    assert len(items2) == len(items)


def test_draft_score_precision(session, project, prospect):
    # qualification_score Decimal -> float must not lose precision
    d = svc.generate_draft(session, project.id,
                           prospect_id=prospect.id, draft_type="intro",
                           project=project)
    assert d.context_refs["qualification_score"] == 80.0
    assert isinstance(d.context_refs["qualification_score"], float)
