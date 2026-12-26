"""Backfill / reindex command.

Usage:
    python -m app.rag.backfill --project <id-or-slug> [--source-type X]
    python -m app.rag.backfill --all

Runs the same indexer the worker job uses, synchronously, against the
configured database. Safe to re-run — content_hash makes it idempotent.
"""
from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.database.models import Project
from app.rag import indexer


def _session() -> Session:
    settings = get_settings()
    if not settings.database_url:
        raise SystemExit("UGA_DATABASE_URL is not configured")
    engine = create_engine(settings.database_url.get_secret_value()
                           if hasattr(settings.database_url, "get_secret_value")
                           else str(settings.database_url))
    return sessionmaker(bind=engine)()


def _resolve_project(session: Session, ref: str) -> Project:
    project = session.scalars(select(Project).where(
        (Project.id == ref) | (Project.slug == ref))).first()
    if project is None:
        raise SystemExit(f"project not found: {ref}")
    return project


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.rag.backfill")
    parser.add_argument("--project", help="project id or slug")
    parser.add_argument("--all", action="store_true",
                        help="index every project")
    parser.add_argument("--source-type", action="append", dest="source_types",
                        help="limit to a source type (repeatable)")
    args = parser.parse_args(argv)
    if not args.project and not args.all:
        parser.error("pass --project or --all")

    session = _session()
    try:
        projects = ([ _resolve_project(session, args.project) ]
                    if args.project else
                    session.scalars(select(Project)).all())
        settings = get_settings()
        rc = 0
        for project in projects:
            run = indexer.run_index(
                session, project.id, settings,
                source_types=args.source_types, trigger="backfill")
            print(json.dumps({
                "project": project.slug or project.id,
                "run_id": run.id, "status": run.status,
                "documents_seen": run.documents_seen,
                "documents_written": run.documents_written,
                "chunks_written": run.chunks_written,
                "chunks_deleted": run.chunks_deleted,
                "errors": run.errors,
            }))
            if run.status == "failed":
                rc = 1
        return rc
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
