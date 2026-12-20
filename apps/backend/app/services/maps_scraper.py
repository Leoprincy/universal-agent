"""Google Maps prospect discovery via the gosom/google-maps-scraper tool.

The scraper is an external MIT-licensed Go binary (or its Docker image
``gosom/google-maps-scraper``). UGA shells out to it, parses the JSONL
output, and imports results as :class:`Prospect` rows with signal
observations. The tool is never imported as code — it runs as a
subprocess exactly like an external CLI dependency.

Modes (``UGA_MAPS_SCRAPER_MODE``):
- ``auto``   — docker when the docker CLI is reachable, else binary
- ``docker`` — always ``docker run`` the configured image
- ``binary`` — run ``UGA_MAPS_SCRAPER_BIN`` directly (e.g. a Linux or
               Windows build mounted into the worker)
- ``off``    — disabled; every call returns ``{"ok": False, ...}``
"""
from __future__ import annotations

import http.client
import json
import logging
import os
import shutil
import socket
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import Prospect, ProspectEvidence
from app.prospecting.engine import normalize_domain, normalize_name
from app.services import prospect_signals as signals

logger = logging.getLogger(__name__)

DEFAULT_IMAGE = "gosom/google-maps-scraper:latest"


class MapsScraperError(RuntimeError):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _resolve_mode(settings) -> str:
    mode = (getattr(settings, "maps_scraper_mode", "auto") or "auto"
            ).strip().lower()
    if mode == "auto":
        # Docker Engine API over the unix socket — no docker CLI needed.
        return "docker" if _docker_available() else "binary"
    return mode


def _docker_available() -> bool:
    """Worker has no docker CLI — availability means the socket exists
    and the Engine API answers a /version ping."""
    try:
        return _docker_api("GET", "/version", timeout=10) is not None
    except Exception:
        return False


class _UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: str, timeout: int = 30):
        super().__init__("localhost", timeout=timeout)
        self._socket_path = socket_path

    def connect(self):  # noqa: D102 - stdlib hook
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._socket_path)


def _docker_api(method: str, path: str, *, body: Optional[dict] = None,
                timeout: int = 30) -> Optional[dict]:
    """Minimal Docker Engine API client over the unix socket."""
    sock_path = os.environ.get("UGA_DOCKER_SOCK", "/var/run/docker.sock")
    if not Path(sock_path).exists():
        return None
    conn = _UnixHTTPConnection(sock_path, timeout=timeout)
    try:
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"}
        if payload is not None:
            headers["Content-Length"] = str(len(payload))
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        if resp.status >= 400:
            logger.warning("docker api %s %s -> %s: %s", method, path,
                           resp.status, raw[:300])
            return None
        return json.loads(raw) if raw else {}
    finally:
        conn.close()


def _docker_run_detached(image: str, args: list[str],
                         volume: str, timeout: int,
                         playwright_volume: str = "uga-maps-playwright"
                         ) -> tuple[bool, str]:
    """Create+start a sibling container via the Engine API. The caller
    mounts ``volume`` at /work; args are the container argv (after image).
    Returns (ok, error)."""
    spec = {
        "Image": image,
        "Cmd": args,
        "HostConfig": {
            "Binds": [f"{volume}:/work",
                      f"{playwright_volume}:/opt"],
            "AutoRemove": False,
        },
        "Labels": {"uga.maps_scraper": "1"},
    }
    created = _docker_api("POST", "/containers/create", body=spec,
                          timeout=30)
    if not created or "Id" not in created:
        # Image may not be pulled yet — pull (streamed progress; we only
        # need completion) then retry create once.
        try:
            from urllib.parse import quote
            name, _, tag = image.rpartition(":")
            if not name:
                name, tag = image, "latest"
            _docker_api(
                "POST",
                "/images/create?fromImage="
                f"{quote(name, safe='')}&tag={quote(tag, safe='')}",
                body={}, timeout=600)
        except Exception as exc:
            logger.warning("maps_scraper image pull failed: %s", exc)
        created = _docker_api("POST", "/containers/create", body=spec,
                              timeout=30)
        if not created or "Id" not in created:
            return False, "container_create_failed"
    cid = created["Id"]
    started = _docker_api("POST", f"/containers/{cid}/start",
                          timeout=30)
    if started is None:
        _docker_api("DELETE", f"/containers/{cid}?force=true")
        return False, "container_start_failed"
    deadline = time.time() + timeout
    while time.time() < deadline:
        info = _docker_api("GET", f"/containers/{cid}/json", timeout=15)
        if info and not info.get("State", {}).get("Running", True):
            code = info.get("State", {}).get("ExitCode")
            _docker_api("DELETE", f"/containers/{cid}?force=true")
            return (code == 0, f"exit_{code}" if code else "")
        time.sleep(5)
    _docker_api("POST", f"/containers/{cid}/kill", timeout=15)
    _docker_api("DELETE", f"/containers/{cid}?force=true")
    return False, "container_timeout"


def run_scrape(queries: Sequence[str], *,
               email: bool = False,
               depth: int = 1,
               lang: Optional[str] = None,
               timeout: Optional[int] = None) -> dict[str, Any]:
    """Run one scrape job. Returns {"ok", "results": [...], "error"?}.

    ``results`` is a list of scraper Entry dicts (JSONL parsed).
    Raises MapsScraperError only for local invocation failures; scraper
    exit codes are reported in the result dict.
    """
    settings = get_settings()
    clean = [q.strip() for q in queries if q and q.strip()]
    if not clean:
        return {"ok": False, "error": "no_queries", "results": []}
    mode = _resolve_mode(settings)
    if mode == "off":
        return {"ok": False, "error": "maps_scraper_disabled",
                "results": []}
    max_q = int(getattr(settings, "maps_scraper_max_queries", 10) or 10)
    clean = clean[:max_q]
    depth = max(1, min(int(depth or 1), 10))
    timeout = timeout or int(
        getattr(settings, "maps_scraper_timeout_seconds", 900) or 900)

    workdir = getattr(settings, "maps_scraper_workdir", "") or ""
    own_tmp = False
    docker_volume = (getattr(settings, "maps_scraper_docker_volume", "")
                     or "uga-maps-work")
    if mode == "docker":
        if not _docker_available():
            if getattr(settings, "maps_scraper_bin", ""):
                mode = "binary"
            else:
                return {"ok": False, "error": "docker_unavailable",
                        "results": []}
        # Docker mode shares a named volume with the spawned scraper
        # container: worker sees it at /work (compose mounts it), the
        # sibling mounts the same volume name at /work.
        workdir = "/work"
        Path(workdir).mkdir(parents=True, exist_ok=True)
    else:
        workdir = workdir or tempfile.mkdtemp(prefix="uga-maps-")
        own_tmp = not getattr(settings, "maps_scraper_workdir", "")

    out_rel = "results.jsonl"
    try:
        qpath = Path(workdir) / "queries.txt"
        qpath.write_text("\n".join(clean) + "\n", encoding="utf-8")
        out_path = Path(workdir) / out_rel
        if out_path.exists():
            out_path.unlink()

        docker_err = None
        stderr_tail = ""
        if mode == "docker":
            image = (getattr(settings, "maps_scraper_image", "")
                     or DEFAULT_IMAGE)
            argv = [
                "-input", "/work/queries.txt",
                "-json", "-results", f"/work/{out_rel}",
                "-depth", str(depth),
                "-exit-on-inactivity", "10m",
            ]
        else:
            binary = (getattr(settings, "maps_scraper_bin", "") or "").strip()
            if not binary:
                return {"ok": False, "error": "no_scraper_binary",
                        "results": []}
            argv = [
                "-input", str(qpath),
                "-json", "-results", str(out_path),
                "-depth", str(depth),
                "-exit-on-inactivity", "10m",
            ]
        if lang:
            argv += ["-lang", lang]
        if email:
            argv.append("-email")

        logger.info("maps_scrape start mode=%s queries=%d", mode,
                    len(clean))
        if mode == "docker":
            pw_volume = (getattr(
                settings, "maps_scraper_playwright_volume", "")
                or "uga-maps-playwright")
            ok_run, docker_err = _docker_run_detached(
                image, argv, docker_volume, timeout,
                playwright_volume=pw_volume)
            rc = 0 if ok_run else 1
        else:
            try:
                proc = subprocess.run(
                    [binary, *argv], capture_output=True, text=True,
                    timeout=timeout, cwd=workdir)
                rc = proc.returncode
                stderr_tail = (proc.stderr or "")[-500:]
            except subprocess.TimeoutExpired:
                return {"ok": False, "error": "scrape_timeout",
                        "results": _read_jsonl(out_path)}
            except OSError as exc:
                return {"ok": False, "error": f"spawn_failed:{exc}",
                        "results": []}
        results = _read_jsonl(out_path)
        ok = rc == 0 and bool(results)
        err = docker_err or (None if ok else (
            "scrape_failed" if rc != 0 else "no_results"))
        return {
            "ok": ok,
            "mode": mode,
            "returncode": rc,
            "results": results,
            "result_count": len(results),
            "stderr_tail": stderr_tail,
            "error": err,
        }
    finally:
        if own_tmp:
            shutil.rmtree(workdir, ignore_errors=True)
        else:
            # Shared workdir (named volume or configured path): remove
            # per-run files so scrapes don't accumulate.
            for f in ("queries.txt", out_rel):
                try:
                    (Path(workdir) / f).unlink(missing_ok=True)
                except OSError:
                    pass


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8",
                                   errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict):
                out.append(rec)
    except OSError:
        pass
    return out


# ── Import into prospects ─────────────────────────────────────────────────

def _entry_email(entry: dict[str, Any]) -> Optional[str]:
    for e in entry.get("emails") or []:
        e = (e or "").strip()
        if "@" in e:
            return e.lower()
    return None


def import_results(session: Session, project_id: str,
                   results: Sequence[dict[str, Any]], *,
                   target_profile_id: Optional[str] = None,
                   actor: str = "maps_scraper",
                   run_id: Optional[str] = None) -> dict[str, int]:
    """Upsert scraper results as prospects + signal observations.

    Dedupe: normalized_domain when a website exists, else
    normalized_name + city. Existing prospects get refreshed signals
    and missing fields filled — never overwritten review state.
    """
    stats = {"created": 0, "updated": 0, "skipped": 0}
    now = _utcnow()
    for rank, entry in enumerate(results, start=1):
        name = (entry.get("title") or "").strip()
        if not name:
            stats["skipped"] += 1
            continue
        website = (entry.get("web_site") or "").strip() or None
        domain = normalize_domain(website) if website else None
        nname = normalize_name(name)
        addr = entry.get("address") or {}
        city = (addr.get("city") if isinstance(addr, dict) else None) \
            or (entry.get("complete_address") or {}).get("city")
        email = _entry_email(entry)

        prospect = None
        if domain:
            prospect = session.scalar(select(Prospect).where(
                Prospect.project_id == project_id,
                Prospect.normalized_domain == domain))
        if prospect is None and nname:
            prospect = session.scalar(select(Prospect).where(
                Prospect.project_id == project_id,
                Prospect.normalized_name == nname,
                Prospect.location == (city or entry.get("address"))))

        obs = signals.maps_entry_observations(entry, rank=rank)
        if email:
            obs.append(signals.SignalObservation(
                "EMAIL_FOUND", True, source="google_maps",
                metadata={"email": email}))

        if prospect is None:
            prospect = Prospect(
                id=str(uuid.uuid4()), project_id=project_id,
                target_profile_id=target_profile_id,
                name=name[:300], normalized_name=nname,
                prospect_type="organization",
                website=website, normalized_domain=domain,
                description=(entry.get("description") or "")[:4000]
                or None,
                industry=(entry.get("category")
                          or ((entry.get("categories") or [None])[0])),
                geography=city, location=city,
                discovery_source="google_maps",
                first_discovered_at=now, last_discovered_at=now,
                qualification_status="discovered",
                verification_status="unverified",
                metadata_json={})
            session.add(prospect)
            session.flush()
            stats["created"] += 1
        else:
            # Fill gaps only — never clobber human review state.
            changed = False
            for attr, val in (
                    ("website", website), ("normalized_domain", domain),
                    ("industry", prospect.industry or (
                        entry.get("category")
                        or ((entry.get("categories") or [None])[0]))),
                    ("geography", prospect.geography or city),
                    ("location", prospect.location or city),
                    ("description",
                     prospect.description or (
                         (entry.get("description") or "")[:4000] or None))):
                if val and not getattr(prospect, attr):
                    setattr(prospect, attr, val)
                    changed = True
            if changed:
                prospect.updated_at = now
            stats["updated"] += 1

        if run_id:
            meta = dict(prospect.metadata_json or {})
            runs = list(meta.get("discovery_runs") or [])
            if run_id not in runs:
                runs.append(run_id)
                meta["discovery_runs"] = runs[-20:]
                prospect.metadata_json = meta

        signals.record_signals(session, prospect, obs,
                               evidence=True)

        # Contactable email → evidence row for reviewers.
        if email:
            session.add(ProspectEvidence(
                id=str(uuid.uuid4()),
                prospect_id=prospect.id,
                project_id=project_id,
                source_url=website or entry.get("link"),
                source_title="public email (maps scrape)",
                source_provider="google_maps",
                evidence_type="contact",
                evidence_text=email,
                fetched_at=now,
                verification_status="unverified",
                metadata_json={"email": email}))
    session.flush()
    return stats


def scrape_and_import(session_factory, settings, *,
                      project_id: str, queries: Sequence[str],
                      target_profile_id: Optional[str] = None,
                      email: bool = False, depth: int = 1,
                      actor: str = "maps_scraper") -> dict[str, Any]:
    """Job-friendly entry point: own session, run scrape, import."""
    result = run_scrape(queries, email=email, depth=depth)
    if not result.get("results"):
        return {"ok": False, "error": result.get("error"),
                "result_count": 0, **{k: result.get(k) for k in
                                      ("mode", "returncode")}}
    with session_factory() as session:
        stats = import_results(
            session, project_id, result["results"],
            target_profile_id=target_profile_id, actor=actor)
        session.commit()
    return {"ok": True, "result_count": len(result["results"]),
            **stats}
