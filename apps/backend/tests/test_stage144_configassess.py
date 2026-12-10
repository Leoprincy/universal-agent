"""Stage 14.4 security configuration & exposure assessment tests.

All network access is monkeypatched — checks run against controlled
fixtures, never live targets.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

TEST_DB = os.environ.get("UGA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not TEST_DB, reason="no test db")

from app.database.models import (
    Project,
    SecurityAuthorizationScope,
    SecurityConfigAssessmentRun,
    SecurityConfigFinding,
    SecurityInventoryAsset,
)


@pytest.fixture
def session():
    eng = create_engine(TEST_DB)
    S = sessionmaker(bind=eng)
    s = S(); yield s; s.close(); eng.dispose()


@pytest.fixture
def project(session):
    p = Project(name="s144-" + uuid.uuid4().hex[:8],
                slug="s144-" + uuid.uuid4().hex[:8], owner="test")
    session.add(p); session.commit(); session.refresh(p)
    yield p


def _scope(session, project_id, **kw):
    from app.security import service as sec
    base = dict(
        name="scope-" + uuid.uuid4().hex[:6],
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["security_config_assessment",
                         "security_vuln_scan"],
        prohibited_types=["exploit"],
        authorization_ref="AUTH-144",
        actor="tester",
    )
    base.update(kw)
    return sec.create_scope(session, project_id, **base)


def _activate(session, scope):
    from app.security import service as sec
    sec.transition_scope(session, scope, "approve", "approver")
    session.commit()


def _asset(session, project_id, identifier="app.example.com",
           scope_id=None, asset_type="subdomain"):
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, project_id, asset_type=asset_type,
        identifier=identifier, source="user_provided",
        scope_id=scope_id, actor="t")
    session.commit()
    return a


def _ctx(asset, host="app.example.com", name="app.example.com"):
    from app.security import configassess as ca
    return ca.CheckCtx(session=None, asset=asset, host=host,
                       name=name, timeout=5.0)


def _ok_http(status=200, headers=None, body=b"ok"):
    return {"status": status,
            "headers": {k.lower(): v for k, v in
                        (headers or {}).items()},
            "body_sample": body, "body_len": len(body),
            "final_url": "https://app.example.com/",
            "error": None}


def _err_http(msg="ConnectError: refused"):
    return {"status": None, "headers": {}, "body_sample": b"",
            "body_len": 0, "final_url": "", "error": msg}


def _no_net(monkeypatch):
    """Make every network helper fail → unable_to_verify."""
    from app.security import configassess as ca
    monkeypatch.setattr(ca, "_http_get",
                        lambda *a, **k: _err_http())
    monkeypatch.setattr(ca, "_dns_query",
                        lambda *a, **k: {"answers": [],
                                         "status": None,
                                         "error": "timeout"})
    monkeypatch.setattr(ca, "_tls_probe",
                        lambda *a, **k: {"ok": False, "error": "x",
                                         "tls_version": None,
                                         "cipher": None, "cert": {}})
    monkeypatch.setattr(ca, "_tls_version_accepted",
                        lambda *a, **k: None)
    monkeypatch.setattr(ca, "_throttle", lambda: None)


def _run(session, project_id, scope_id, **kw):
    from app.security import configassess as ca
    run = ca.request_config_assessment(
        session, project_id, scope_id=scope_id, actor="tester", **kw)
    session.commit()
    return run


def _exec(session, run_id):
    from app.security import configassess as ca
    return ca.execute_config_assessment(session, run_id)


# ── check unit tests ──────────────────────────────────────────────────────


def test_tls_certificate_valid(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    future = (datetime.now(timezone.utc) + timedelta(days=300)
              ).strftime("%b %d %H:%M:%S %Y GMT")
    past = (datetime.now(timezone.utc) - timedelta(days=30)
            ).strftime("%b %d %H:%M:%S %Y GMT")
    monkeypatch.setattr(ca, "_tls_probe", lambda *a, **k: {
        "ok": True, "tls_version": "TLSv1.3", "cipher": "TLS_AES_256",
        "cert": {"notBefore": past, "notAfter": future,
                 "issuer": ((("commonName", "Test CA"),),),
                 "subject": ((("commonName", "app.example.com"),),)},
        "error": None})
    o = ca._check_tls_certificate(ctx)
    assert o.result == "passed"
    assert o.evidence["days_until_expiry"] > 200


def test_tls_certificate_expired(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    past = (datetime.now(timezone.utc) - timedelta(days=10)
            ).strftime("%b %d %H:%M:%S %Y GMT")
    monkeypatch.setattr(ca, "_tls_probe", lambda *a, **k: {
        "ok": True, "tls_version": "TLSv1.3", "cipher": "x",
        "cert": {"notBefore": "Jan 01 00:00:00 2020 GMT",
                 "notAfter": past, "issuer": (), "subject": ()},
        "error": None})
    o = ca._check_tls_certificate(ctx)
    assert o.result == "failed" and o.severity == "high"


def test_tls_certificate_expiring_soon(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    soon = (datetime.now(timezone.utc) + timedelta(days=10)
            ).strftime("%b %d %H:%M:%S %Y GMT")
    monkeypatch.setattr(ca, "_tls_probe", lambda *a, **k: {
        "ok": True, "tls_version": "TLSv1.3", "cipher": "x",
        "cert": {"notBefore": "Jan 01 00:00:00 2020 GMT",
                 "notAfter": soon, "issuer": (), "subject": ()},
        "error": None})
    o = ca._check_tls_certificate(ctx)
    assert o.result == "warning" and o.severity == "medium"


def test_tls_handshake_failure_is_unable(monkeypatch, session,
                                          project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_tls_probe", lambda *a, **k: {
        "ok": False, "error": "ConnectionRefused", "tls_version": None,
        "cipher": None, "cert": {}})
    o = ca._check_tls_certificate(ctx)
    assert o.result == "unable_to_verify"


def test_tls_legacy_accepted_fails(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    import ssl as _ssl
    monkeypatch.setattr(
        ca, "_tls_version_accepted",
        lambda host, port, v: v == _ssl.TLSVersion.TLSv1)
    o = ca._check_tls_legacy(ctx)
    assert o.result == "failed" and o.severity == "high"
    assert "TLSv1.0" in o.detail


def test_tls_legacy_refused_passes(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_tls_version_accepted",
                        lambda *a, **k: False)
    o = ca._check_tls_legacy(ctx)
    assert o.result == "passed"


def test_https_redirect_passed(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
        status=301, headers={"location": "https://app.example.com/"}))
    o = ca._check_https_redirect(ctx)
    assert o.result == "passed"


def test_https_redirect_plain_http_fails(monkeypatch, session,
                                         project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get",
                        lambda url, **k: _ok_http(status=200))
    o = ca._check_https_redirect(ctx)
    assert o.result == "failed" and o.severity == "medium"


def test_security_headers_missing(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
        headers={"content-type": "text/html"}))
    o = ca._check_security_headers(ctx)
    assert o.result == "warning" and o.severity == "medium"
    assert "strict-transport-security" in o.evidence["missing"]


def test_security_headers_all_present(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    hdrs = {h: "x" for h in ca.SECURITY_HEADERS}
    monkeypatch.setattr(ca, "_http_get",
                        lambda url, **k: _ok_http(headers=hdrs))
    o = ca._check_security_headers(ctx)
    assert o.result == "passed"


def test_cookie_flags_weak(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
        headers={"set-cookie":
                 "session=abc; Path=/\nother=xyz; Path=/; Secure"}))
    o = ca._check_cookie_flags(ctx)
    assert o.result == "warning"
    assert o.evidence["flags"]["total"] == 2
    assert o.evidence["flags"]["httponly"] == 0


def test_cookie_flags_strong(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
        headers={"set-cookie":
                 "sid=abc; Path=/; Secure; HttpOnly; SameSite=Lax"}))
    o = ca._check_cookie_flags(ctx)
    assert o.result == "passed"


def test_cookie_flags_none_not_applicable(monkeypatch, session,
                                          project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get",
                        lambda url, **k: _ok_http())
    o = ca._check_cookie_flags(ctx)
    assert o.result == "not_applicable"


def test_cors_wildcard_with_credentials_fails(monkeypatch, session,
                                              project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
        headers={"access-control-allow-origin": "*",
                 "access-control-allow-credentials": "true"}))
    o = ca._check_cors_policy(ctx)
    assert o.result == "failed" and o.severity == "medium"


def test_cors_no_headers_not_applicable(monkeypatch, session,
                                        project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get",
                        lambda url, **k: _ok_http())
    o = ca._check_cors_policy(ctx)
    assert o.result == "not_applicable"


def test_server_disclosure(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
        headers={"server": "nginx/1.18.0",
                 "x-powered-by": "PHP/8.1"}))
    o = ca._check_server_disclosure(ctx)
    assert o.result == "warning" and o.severity == "low"
    assert "nginx/1.18.0" in o.evidence["headers"]["server"]


def _doh(answers_by_key):
    def fake(name, qtype):
        key = (name.lower(), qtype)
        return {"answers": answers_by_key.get(key, []),
                "status": 200, "error": None}
    return fake


def test_dnssec_signed(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_dns_query", _doh(
        {("app.example.com", "DS"): [{"data": "1 1 1"}]}))
    o = ca._check_dnssec(ctx)
    assert o.result == "passed"


def test_dnssec_unsigned_warns(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_dns_query", _doh({}))
    o = ca._check_dnssec(ctx)
    assert o.result == "warning" and o.severity == "low"


def test_caa_present(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_dns_query", _doh(
        {("app.example.com", "257"): [{"data": "0 issue \"ca\""}]}))
    o = ca._check_caa(ctx)
    assert o.result == "passed"


def test_spf_missing_warns(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_dns_query", _doh({}))
    o = ca._check_spf(ctx)
    assert o.result == "warning" and o.severity == "medium"


def test_spf_present(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_dns_query", _doh(
        {("app.example.com", "TXT"): [
            {"data": "\"v=spf1 -all\""}]}))
    o = ca._check_spf(ctx)
    assert o.result == "passed"


def test_dmarc_present(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_dns_query", _doh(
        {("_dmarc.app.example.com", "TXT"): [
            {"data": "\"v=DMARC1; p=none\""}]}))
    o = ca._check_dmarc(ctx)
    assert o.result == "passed"


def test_dkim_found_on_selector(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_dns_query", _doh(
        {("google._domainkey.app.example.com", "TXT"): [
            {"data": "\"v=DKIM1; p=MIIB\""}]}))
    o = ca._check_dkim(ctx)
    assert o.result == "passed"
    assert "google" in o.detail


def test_sensitive_paths_hit_fails(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)

    def fake(url, **k):
        if url.endswith("/.git/HEAD"):
            return _ok_http(body=b"ref: refs/heads/main\n")
        if url.endswith("/.env"):
            return _ok_http(status=404)
        return _ok_http(status=404, body=b"")
    monkeypatch.setattr(ca, "_http_get", fake)
    o = ca._check_sensitive_paths(ctx)
    assert o.result == "failed" and o.severity == "high"
    assert o.evidence["hits"][0]["path"] == "/.git/HEAD"


def test_sensitive_paths_clean_passes(monkeypatch, session,
                                       project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get",
                        lambda url, **k: _ok_http(status=404,
                                                  body=b""))
    o = ca._check_sensitive_paths(ctx)
    assert o.result == "passed"


def test_admin_interface_found_warns(monkeypatch, session, project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)

    def fake(url, **k):
        if url.endswith("/admin"):
            return _ok_http(body=b"<html>Admin login password</html>")
        return _ok_http(status=404, body=b"")
    monkeypatch.setattr(ca, "_http_get", fake)
    o = ca._check_admin_interface(ctx)
    assert o.result == "warning" and o.confidence == "medium"
    assert o.evidence["found"][0]["path"] == "/admin"


def test_admin_interface_protected_passes(monkeypatch, session,
                                           project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
        status=403 if "/admin" in url or "wp-admin" in url
        else 404, body=b""))
    o = ca._check_admin_interface(ctx)
    assert o.result == "passed"


def test_http_error_is_unable_not_vuln(monkeypatch, session,
                                       project):
    from app.security import configassess as ca
    a = _asset(session, project.id)
    ctx = _ctx(a)
    monkeypatch.setattr(ca, "_http_get", lambda *a, **k: _err_http())
    for fn in (ca._check_security_headers, ca._check_https_redirect,
               ca._check_sensitive_paths, ca._check_admin_interface):
        o = fn(ctx)
        assert o.result == "unable_to_verify", fn.__name__


# ── orchestration ─────────────────────────────────────────────────────────


def test_request_blocked_without_permitted_type(session, project):
    scope = _scope(session, project.id,
                   permitted_types=["security_vuln_scan"])
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    run = _run(session, project.id, scope.id,
               asset_ids=[a.id],
               check_ids=["http.security_headers"])
    assert run.status == "blocked"
    assert "not permitted" in (run.error or "")


def test_unknown_check_id_rejected(session, project):
    scope = _scope(session, project.id)
    _activate(session, scope)
    _asset(session, project.id, scope_id=scope.id)
    from app.security import configassess as ca
    with pytest.raises(Exception) as ei:
        _run(session, project.id, scope.id,
             check_ids=["bogus.check"])
    assert "unknown" in str(ei.value).lower() or \
        getattr(ei.value, "code", "") == "unknown_checks"


def test_out_of_scope_asset_rejected(session, project):
    scope = _scope(session, project.id)
    _activate(session, scope)
    # asset belongs to a *different* scope → not tied to this one
    other = _scope(session, project.id, name="other")
    _activate(session, other)
    a = _asset(session, project.id, identifier="evil.example.org",
               scope_id=other.id)
    from app.security import configassess as ca
    with pytest.raises(Exception):
        _run(session, project.id, scope.id, asset_ids=[a.id])


def test_execute_mixed_results(session, project, monkeypatch):
    _no_net(monkeypatch)
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    # patch only the header check to succeed-ish
    from app.security import configassess as ca
    real = ca._check_security_headers

    def fake_headers(ctx):
        monkeypatch.setattr(ca, "_http_get", lambda url, **k: _ok_http(
            headers={h: "x" for h in ca.SECURITY_HEADERS}))
        return real(ctx)

    run = _run(session, project.id, scope.id, asset_ids=[a.id],
               check_ids=["http.security_headers", "email.spf"])
    assert run.status == "authorized"
    # patch check fn post-request so execute uses the fake
    monkeypatch.setattr(ca.CHECKS["http.security_headers"],
                        "run", fake_headers)
    res = _exec(session, run.id)
    assert res["status"] in ("completed", "partial")
    findings = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project.id)).all()
    assert len(findings) == 2
    states = {f.check_id: f.result for f in findings}
    assert states["http.security_headers"] == "passed"
    assert states["email.spf"] == "unable_to_verify"
    # a failed/unreachable check is NOT a vulnerability
    assert all(f.severity != "high" or f.result == "failed"
               for f in findings)


def test_execute_cancelled(session, project, monkeypatch):
    _no_net(monkeypatch)
    from app.security import configassess as ca
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    run = _run(session, project.id, scope.id, asset_ids=[a.id],
               check_ids=["email.spf"])
    run.cancel_requested_at = datetime.now(timezone.utc)
    session.commit()
    res = _exec(session, run.id)
    assert res["status"] == "cancelled"
    assert run.status == "cancelled"


def test_cancel_mid_run_preserves_stats(session, project, monkeypatch):
    """Regression for the historical lost-write: a cancel landing after
    the first check must persist stats_json counters and the completed
    finding — never discard them."""
    _no_net(monkeypatch)
    from app.security import configassess as ca
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    run = _run(session, project.id, scope.id, asset_ids=[a.id],
               check_ids=["email.spf", "dns.caa"])

    real = ca.CHECKS["email.spf"].run

    def cancelling_spf(c):
        # cancel lands while the first check runs; the check still
        # completes and persists its finding before the next gate
        r = c.session.scalar(select(SecurityConfigAssessmentRun)
                             .where(SecurityConfigAssessmentRun.id
                                    == run.id))
        r.cancel_requested_at = datetime.now(timezone.utc)
        c.session.flush()
        return real(c)

    monkeypatch.setattr(ca.CHECKS["email.spf"], "run", cancelling_spf)
    res = _exec(session, run.id)
    session.commit()
    assert res["status"] == "cancelled"
    session.expire_all()
    fresh = session.get(SecurityConfigAssessmentRun, run.id)
    assert fresh.status == "cancelled"
    stats = fresh.stats_json or {}
    # the cancelled second check never passed the gate, so it is not
    # counted in totals — only the completed first check is recorded
    assert stats.get("checks_completed") == 1
    assert stats.get("checks_total") == 1
    findings = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.run_id == run.id)).all()
    assert len(findings) == 1
    assert findings[0].result == "unable_to_verify"


def test_execute_kill_switch_blocks(session, project, monkeypatch):
    _no_net(monkeypatch)
    from app.security import configassess as ca
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    run = _run(session, project.id, scope.id, asset_ids=[a.id],
               check_ids=["email.spf"])
    proj = session.get(Project, project.id)
    proj.metadata_json = {**(proj.metadata_json or {}),
                          "security_disabled": True}
    session.commit()
    res = _exec(session, run.id)
    assert res["status"] == "blocked"
    proj.metadata_json = {**(proj.metadata_json or {}),
                          "security_disabled": False}
    session.commit()


def test_rate_limit_blocks_second_request(session, project):
    scope = _scope(session, project.id,
                   max_requests_per_minute=1)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    r1 = _run(session, project.id, scope.id, asset_ids=[a.id],
              check_ids=["email.spf"])
    assert r1.status == "authorized"
    r2 = _run(session, project.id, scope.id, asset_ids=[a.id],
              check_ids=["dns.caa"])
    assert r2.status == "blocked"


def test_repeat_assessment_updates_not_duplicates(session, project,
                                                  monkeypatch):
    _no_net(monkeypatch)
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    for _ in range(2):
        run = _run(session, project.id, scope.id, asset_ids=[a.id],
                   check_ids=["email.spf"])
        _exec(session, run.id)
    findings = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project.id)).all()
    assert len(findings) == 1
    assert findings[0].checked_at is not None


def test_check_exception_becomes_unable_and_partial(session, project,
                                                    monkeypatch):
    _no_net(monkeypatch)
    from app.security import configassess as ca
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)

    def boom(ctx):
        raise RuntimeError("boom")

    monkeypatch.setitem(ca.CHECKS, "test.boom", ca.CheckDef(
        id="test.boom", title="boom", description="x",
        asset_types=frozenset({"subdomain"}), method="http_get",
        severity="low", remediation=None, run=boom))
    run = _run(session, project.id, scope.id, asset_ids=[a.id],
               check_ids=["test.boom"])
    res = _exec(session, run.id)
    assert res["status"] == "partial"
    f = session.scalar(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.check_id == "test.boom"))
    assert f.result == "unable_to_verify"


def test_scope_revalidation_at_execution(session, project, monkeypatch):
    _no_net(monkeypatch)
    from app.security import configassess as ca
    from app.security import service as sec
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    run = _run(session, project.id, scope.id, asset_ids=[a.id],
               check_ids=["email.spf"])
    sec.transition_scope(session, scope, "revoke", "admin")
    session.commit()
    res = _exec(session, run.id)
    assert res["status"] == "blocked"


def test_finding_status_management(session, project, monkeypatch):
    _no_net(monkeypatch)
    scope = _scope(session, project.id)
    _activate(session, scope)
    a = _asset(session, project.id, scope_id=scope.id)
    run = _run(session, project.id, scope.id, asset_ids=[a.id],
               check_ids=["email.spf"])
    _exec(session, run.id)
    f = session.scalar(select(SecurityConfigFinding).where(
        SecurityConfigFinding.project_id == project.id))
    from app.security import configassess as ca
    ca.set_finding_status(session, f, status="acknowledged",
                          actor="t")
    session.commit()
    assert f.status == "acknowledged"
    with pytest.raises(Exception):
        ca.set_finding_status(session, f, status="bogus")
    with pytest.raises(Exception):
        ca.set_finding_status(session, f, status="false_positive")


def test_non_domain_asset_skips_dns_checks(session, project,
                                           monkeypatch):
    _no_net(monkeypatch)
    scope = _scope(session, project.id,
                   authorized_targets=[
                       {"type": "ip", "value": "93.184.216.34"}])
    _activate(session, scope)
    a = _asset(session, project.id, identifier="93.184.216.34",
               scope_id=scope.id, asset_type="ip")
    run = _run(session, project.id, scope.id, asset_ids=[a.id])
    res = _exec(session, run.id)
    findings = session.scalars(
        select(SecurityConfigFinding).where(
            SecurityConfigFinding.project_id == project.id)).all()
    # DNS/email checks are not applicable to IP assets — they must not
    # produce findings at all (filtered by asset type)
    dns = [f for f in findings
           if f.check_id.startswith(("dns.", "email."))]
    assert dns == []
    # web-applicable checks did run and failed safe
    assert findings
    assert all(f.result == "unable_to_verify" for f in findings)
    assert res["status"] in ("completed", "partial")


# ── API-level ─────────────────────────────────────────────────────────────


def _client():
    from fastapi.testclient import TestClient
    from app.core.config import Settings
    from app.main import create_app
    settings = Settings(
        _env_file=None, environment="development",
        database_url=TEST_DB, redis_url=None, api_key=None,
        model_provider="mock", model_call_timeout_seconds=5)
    return TestClient(create_app(settings))


def test_api_config_flow(session, monkeypatch):
    _no_net(monkeypatch)
    slug = "s144api-" + uuid.uuid4().hex[:8]
    p = Project(name=slug, slug=slug, owner="default")
    session.add(p); session.commit()
    from app.security import service as sec
    scope = sec.create_scope(
        session, p.id, name="api-scope",
        authorized_targets=[{"type": "domain", "value": "example.com"}],
        permitted_types=["security_config_assessment"],
        actor="t")
    sec.transition_scope(session, scope, "approve", "ap")
    from app.security import discovery as disc
    a, _ = disc.upsert_asset(
        session, p.id, asset_type="subdomain",
        identifier="app.example.com", source="user_provided",
        scope_id=scope.id, actor="t")
    session.commit()

    base = f"/api/v1/projects/{p.id}/security"
    with _client() as client:
        checks = client.get(f"{base}/config-checks")
        assert checks.status_code == 200
        assert checks.json()["total"] == 14

        run = client.post(f"{base}/config-assessments", json={
            "scope_id": scope.id, "asset_ids": [a.id],
            "check_ids": ["email.spf"]})
        assert run.status_code == 201, run.text
        rid = run.json()["id"]
        assert run.json()["status"] == "authorized"

        # worker path would execute; simulate via service for API
        # coverage (worker is not running under TestClient)
        from app.security import configassess as ca
        ca.execute_config_assessment(session, rid)
        session.commit()

        findings = client.get(f"{base}/config-findings")
        assert findings.status_code == 200
        assert findings.json()["total"] == 1
        fid = findings.json()["items"][0]["id"]

        patch = client.patch(f"{base}/config-findings/{fid}",
                             json={"status": "acknowledged"})
        assert patch.status_code == 200
        assert patch.json()["status"] == "acknowledged"

        posture = client.get(f"{base}/config-posture")
        assert posture.status_code == 200
        assert posture.json()["total"] == 1

        export = client.get(f"{base}/config-findings/export")
        assert export.status_code == 200
        assert export.json()["finding_count"] == 1

        listing = client.get(f"{base}/config-assessments")
        assert listing.status_code == 200
        assert listing.json()["total"] >= 1
