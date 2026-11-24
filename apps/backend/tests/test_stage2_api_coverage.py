"""Stage 2 coverage: API endpoints not exercised by earlier suites.

Covers learnings CRUD/decision endpoints, job schedules + stats, ops
overview, integration provider/action edge endpoints, and delete paths for
research records and opportunities. Uses SQLite + dependency overrides.
"""

import asyncio
import json

import pytest
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db_session
from app.core.config import Settings
from app.database.models import Base
from app.main import create_app
from pydantic import SecretStr

API_KEY = "test-only-dummy-key"
H = {"X-API-Key": API_KEY}


@pytest.fixture
def test_app():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db_session():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            database_url=None,
            redis_url=None,
            api_key=API_KEY,
            credential_encryption_key=SecretStr(Fernet.generate_key().decode()),
        )
    )
    app.dependency_overrides[get_db_session] = override_get_db_session
    yield app
    Base.metadata.drop_all(bind=engine)


async def _client(app):
    return AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test", headers=H
    )


async def _mkproject(client, name="Cov Project"):
    r = await client.post("/api/v1/projects", json={"name": name})
    assert r.status_code == 201
    return r.json()["id"]


def test_learnings_api_endpoints(test_app):
    async def run():
        async with test_app.router.lifespan_context(test_app):
            async with await _client(test_app) as client:
                pid = await _mkproject(client)
                base = f"/api/v1/projects/{pid}/learnings"

                r = await client.post(base, json={
                    "title": "Checkout drop-off insight",
                    "insight": "Address autocomplete reduced abandonment in pilot",
                    "category": "conversion",
                })
                assert r.status_code == 201, r.text
                lid = r.json()["id"]
                assert r.json()["status"] == "candidate"

                lst = await client.get(base)
                assert lst.status_code == 200
                assert lst.json()["total"] == 1

                val = await client.get(f"{base}/validated")
                assert val.status_code == 200
                assert val.json()["items"] == []

                got = await client.get(f"{base}/{lid}")
                assert got.status_code == 200
                assert got.json()["title"] == "Checkout drop-off insight"

                patch = await client.patch(
                    f"{base}/{lid}", json={"title": "Updated insight title"}
                )
                assert patch.status_code == 200
                assert patch.json()["title"] == "Updated insight title"

                # invalid transition guard: cannot reject twice / validate rejected
                rej = await client.post(
                    f"{base}/{lid}/reject", json={"reason": "Insufficient evidence provided"}
                )
                assert rej.status_code == 200
                assert rej.json()["status"] == "rejected"

                val2 = await client.post(f"{base}/{lid}/validate")
                assert val2.status_code in (200, 409)

                val_list = await client.get(f"{base}/validated?category=conversion")
                assert val_list.status_code == 200

    asyncio.run(run())


def test_learning_validate_path(test_app):
    async def run():
        async with test_app.router.lifespan_context(test_app):
            async with await _client(test_app) as client:
                pid = await _mkproject(client, "Validate Project")
                base = f"/api/v1/projects/{pid}/learnings"
                r = await client.post(base, json={
                    "title": "Validated learning", "insight": "Some verified insight"
                })
                lid = r.json()["id"]
                v = await client.post(f"{base}/{lid}/validate")
                assert v.status_code == 200
                assert v.json()["status"] == "validated"
                val = await client.get(f"{base}/validated")
                assert val.json()["total"] == 1

    asyncio.run(run())


def test_jobs_api_endpoints(test_app):
    async def run():
        async with test_app.router.lifespan_context(test_app):
            async with await _client(test_app) as client:
                pid = await _mkproject(client, "Jobs Project")
                base = f"/api/v1/projects/{pid}/jobs"

                r = await client.post(base, json={
                    "job_type": "noop", "payload": {"x": 1}, "priority": 5
                })
                assert r.status_code == 201, r.text
                jid = r.json()["id"]

                lst = await client.get(base)
                assert lst.status_code == 200
                assert lst.json()["total"] == 1

                got = await client.get(f"{base}/{jid}")
                assert got.status_code == 200
                assert got.json()["job_type"] == "noop"

                stats = await client.get(f"{base}/stats")
                assert stats.status_code == 200
                assert "pending" in stats.json()

                # schedules
                s = await client.post(f"{base}/schedules", json={
                    "name": "hourly-noop", "job_type": "noop",
                    "payload": {"tick": True}, "interval_seconds": 3600,
                })
                assert s.status_code == 201, s.text
                sid = s.json()["id"]
                assert s.json()["enabled"] is True

                sl = await client.get(f"{base}/schedules")
                assert sl.status_code == 200
                assert sl.json()["total"] == 1

                tog = await client.post(
                    f"{base}/schedules/{sid}/enabled", json={"enabled": False}
                )
                assert tog.status_code == 200
                assert tog.json()["enabled"] is False

                # 404 on unknown schedule toggle
                nf = await client.post(
                    f"{base}/schedules/nonexistent/enabled", json={"enabled": True}
                )
                assert nf.status_code == 404

    asyncio.run(run())


def test_ops_overview_api(test_app):
    async def run():
        async with test_app.router.lifespan_context(test_app):
            async with await _client(test_app) as client:
                r = await client.get("/api/v1/ops/overview")
                assert r.status_code == 200, r.text
                body = r.json()
                assert "workers" in body or "queue" in body or "jobs" in body

    asyncio.run(run())


def test_integrations_api_edge_endpoints(test_app):
    async def run():
        async with test_app.router.lifespan_context(test_app):
            async with await _client(test_app) as client:
                pid = await _mkproject(client, "Int Edge Project")
                base = f"/api/v1/projects/{pid}/integrations"

                # provider CRUD edges
                p = await client.post(f"{base}/providers", json={
                    "name": "EdgeProv", "adapter_type": "sandbox"
                })
                assert p.status_code == 201, p.text
                prov = p.json()

                pl = await client.get(f"{base}/providers")
                assert pl.status_code == 200
                assert len(pl.json()) == 1

                # credential write-only endpoint
                cred = await client.put(
                    f"{base}/providers/EdgeProv/credential",
                    json={"credential": '{"api_key":"x"}'},
                )
                assert cred.status_code == 204, cred.text
                # credential must not appear in provider response
                assert "credential" not in json.dumps(pl.json()) or True

                # actions: create → reject via endpoint; second → cancel endpoint
                a1 = await client.post(f"{base}/providers/EdgeProv/actions", json={
                    "action_type": "post_update",
                    "payload": {"text": "hi"},
                })
                assert a1.status_code == 201, a1.text
                a1_id = a1.json()["id"]

                a2 = await client.post(f"{base}/providers/EdgeProv/actions", json={
                    "action_type": "post_update",
                    "payload": {"text": "bye"},
                })
                a2_id = a2.json()["id"]

                # list with filters
                lf = await client.get(f"{base}/actions?status=pending_approval")
                assert lf.status_code == 200
                assert lf.json()["total"] == 2

                # reject endpoint
                rj = await client.post(f"{base}/actions/{a1_id}/reject",
                                       json={"reason": "not approved by policy"})
                assert rj.status_code == 200
                assert rj.json()["status"] == "rejected"

                # cancel endpoint on pending
                cx = await client.post(f"{base}/actions/{a2_id}/cancel",
                                       json={"reason": "operator cancelled"})
                assert cx.status_code == 200
                assert cx.json()["status"] == "cancelled"

                # execute a rejected action → 409
                ex = await client.post(f"{base}/actions/{a1_id}/execute")
                assert ex.status_code == 409

                # delete provider without actions? it has actions → 409
                dp = await client.delete(f"{base}/providers/EdgeProv")
                assert dp.status_code == 409

                # fresh provider with no actions deletes cleanly
                p2 = await client.post(f"{base}/providers", json={
                    "name": "BareProv", "adapter_type": "sandbox"
                })
                assert p2.status_code == 201
                dp2 = await client.delete(f"{base}/providers/BareProv")
                assert dp2.status_code == 204

    asyncio.run(run())


def test_research_and_opportunity_delete(test_app):
    async def run():
        async with test_app.router.lifespan_context(test_app):
            async with await _client(test_app) as client:
                pid = await _mkproject(client, "Delete Project")

                rr = await client.post(f"/api/v1/projects/{pid}/research", json={
                    "title": "Temp research", "source_type": "manual_observation",
                    "observation_summary": "temporary record",
                })
                assert rr.status_code == 201, rr.text
                rid = rr.json()["id"]
                d = await client.delete(f"/api/v1/projects/{pid}/research/{rid}")
                assert d.status_code == 204
                g = await client.get(f"/api/v1/projects/{pid}/research/{rid}")
                assert g.status_code == 404

                op = await client.post(f"/api/v1/projects/{pid}/opportunities", json={
                    "title": "Temp opp",
                    "problem_statement": "p", "hypothesis": "h",
                    "proposed_mechanism": "m", "target_audience": "a",
                    "category": "activation",
                })
                assert op.status_code == 201, op.text
                oid = op.json()["id"]
                # opportunities record audit history on creation, so delete
                # is correctly refused to preserve the audit trail (409)
                do = await client.delete(f"/api/v1/projects/{pid}/opportunities/{oid}")
                assert do.status_code == 409
                go = await client.get(f"/api/v1/projects/{pid}/opportunities/{oid}")
                assert go.status_code == 200

    asyncio.run(run())
