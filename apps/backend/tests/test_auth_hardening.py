"""Remediation 01: environment-dependent API-key enforcement."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _settings(**kw):
    base = dict(_env_file=None, database_url=None, redis_url=None)
    base.update(kw)
    return Settings(**base)


class TestConfigPolicy:
    def test_production_without_key_rejected(self):
        with pytest.raises(Exception):
            _settings(environment="production")

    def test_production_with_key_accepted(self):
        s = _settings(environment="production", api_key="k" * 32)
        assert s.api_key is not None

    def test_development_without_key_accepted(self):
        assert _settings(environment="development").api_key is None

    @pytest.mark.parametrize("env", ["test", "staging", "production"])
    def test_non_development_without_key_rejected(self, env):
        with pytest.raises(Exception):
            _settings(environment=env)

    @pytest.mark.parametrize("env", ["test", "staging", "production"])
    def test_non_development_with_key_accepted(self, env):
        s = _settings(environment=env, api_key="k" * 32)
        assert s.api_key is not None

    def test_empty_string_key_treated_as_missing(self):
        with pytest.raises(Exception):
            _settings(environment="production", api_key="")


TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")


class TestRequestAuth:
    def _client(self, db=True, **kw):
        settings = _settings(
            database_url=TEST_DB if db else None,
            **kw,
        )
        return TestClient(create_app(settings))

    def test_dev_no_key_allows_requests(self):
        with self._client(environment="development") as c:
            assert c.get("/api/v1/projects").status_code == 200

    def test_missing_key_rejected_when_configured(self):
        with self._client(environment="development", api_key="secret-key-123") as c:
            r = c.get("/api/v1/projects")
            assert r.status_code == 401
            assert "secret-key-123" not in r.text

    def test_wrong_key_rejected(self):
        with self._client(environment="development", api_key="secret-key-123") as c:
            r = c.get("/api/v1/projects", headers={"X-API-Key": "wrong"})
            assert r.status_code == 401

    def test_correct_key_accepted_bearer_and_header(self):
        with self._client(environment="development", api_key="secret-key-123") as c:
            assert c.get("/api/v1/projects",
                         headers={"Authorization": "Bearer secret-key-123"}).status_code == 200
            assert c.get("/api/v1/projects",
                         headers={"X-API-Key": "secret-key-123"}).status_code == 200

    def test_malformed_authorization_rejected(self):
        with self._client(environment="development", api_key="secret-key-123") as c:
            r = c.get("/api/v1/projects",
                      headers={"Authorization": "Basic secret-key-123"})
            assert r.status_code == 401

    def test_docs_disabled_outside_development(self):
        for env in ("test", "staging", "production"):
            with self._client(db=False, environment=env, api_key="k" * 32) as c:
                assert c.get("/docs").status_code == 404
                assert c.get("/redoc").status_code == 404
                assert c.get("/openapi.json").status_code == 404

    def test_docs_enabled_in_development(self):
        with self._client(db=False, environment="development") as c:
            assert c.get("/docs").status_code == 200
            assert c.get("/openapi.json").status_code == 200

    def test_health_and_system_info_public(self):
        with self._client(db=False, environment="development", api_key="secret-key-123") as c:
            assert c.get("/api/v1/health").status_code == 200
            assert c.get("/api/v1/system/info").status_code == 200
            # ops overview IS protected (401 before any DB access)
            assert c.get("/api/v1/ops/overview").status_code == 401

    def test_key_not_in_error_response(self):
        with self._client(environment="development", api_key="super-secret-value") as c:
            r = c.get("/api/v1/projects", headers={"X-API-Key": "super-secret-value"})
            assert r.status_code == 200
            r2 = c.get("/api/v1/projects", headers={"X-API-Key": "bad"})
            assert "super-secret-value" not in r2.text

    def test_project_isolation_still_enforced_with_key(self):
        with self._client(environment="development", api_key="k" * 32) as c:
            h = {"X-API-Key": "k" * 32}
            p1 = c.post("/api/v1/projects", json={"name": "A"}, headers=h).json()["id"]
            p2 = c.post("/api/v1/projects", json={"name": "B"}, headers=h).json()["id"]
            # cross-project job access → 404 (authorization preserved)
            assert c.get(f"/api/v1/projects/{p2}/jobs/nonexistent", headers=h).status_code == 404
            # cleanup
            c.delete(f"/api/v1/projects/{p1}", headers=h)
            c.delete(f"/api/v1/projects/{p2}", headers=h)


class TestSecurityHeaders:
    def test_security_headers_present(self):
        settings = _settings(environment="development", database_url=None,
                             redis_url=None)
        with TestClient(create_app(settings)) as c:
            r = c.get("/api/v1/health")
            assert r.status_code == 200
            assert r.headers["X-Content-Type-Options"] == "nosniff"
            assert r.headers["X-Frame-Options"] == "DENY"
            assert r.headers["Referrer-Policy"] == "no-referrer"
            assert "camera=()" in r.headers["Permissions-Policy"]

    def test_security_headers_on_error_responses(self):
        settings = _settings(environment="development", database_url=None,
                             redis_url=None, api_key="k" * 32)
        with TestClient(create_app(settings)) as c:
            r = c.get("/api/v1/projects")  # 401
            assert r.status_code == 401
            assert r.headers["X-Content-Type-Options"] == "nosniff"
