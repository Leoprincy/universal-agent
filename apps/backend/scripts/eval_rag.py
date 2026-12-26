"""Stage 24 RAG evaluation — 40 questions over real project data.

Measures, per question:
  - recall@5 for vector-only, FTS-only and hybrid (RRF) retrieval
  - answer status (answered / insufficient / error), latency
  - grounding heuristic: answered questions must carry citations and
    surface expected terms; refuse-expected questions must say
    "I don't have that in the data."

Usage:
    python scripts/eval_rag.py --project frenvi-demo \
        --questions scripts/rag_eval_questions.json
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.database.models import Project
from app.rag import ask as rag_ask
from app.rag import indexer, retrieve, store
from app.rag.embeddings import embed_one, embedding_literal


def _engine_session():
    settings = get_settings()
    url = settings.database_url
    if hasattr(url, "get_secret_value"):
        url = url.get_secret_value()
    eng = create_engine(str(url))
    return eng, sessionmaker(bind=eng)()


def _resolve(session, ref):
    p = session.scalars(select(Project).where(
        (Project.id == ref) | (Project.slug == ref))).first()
    if p is None:
        raise SystemExit(f"project not found: {ref}")
    return p


def _leg_hits(session, project_id, question, settings, mode):
    """Return hydrated top-k chunk dicts for one retrieval mode."""
    k = settings.rag_top_k
    where, params = retrieve._base_where(project_id, None, None, None,
                                         None)
    cand = k * retrieve.CANDIDATE_MULTIPLIER
    ids = []
    if mode == "vector":
        qv = embedding_literal(embed_one(question, settings))
        ids = [cid for cid, _ in retrieve._vector_search(
            session, project_id, qv, where, params, cand,
            settings.rag_min_vector_score)][:k]
    elif mode == "fts":
        ids = [cid for cid, _ in retrieve._fts_search(
            session, project_id, question, where, params, cand)][:k]
    hydrated = retrieve._hydrate(session, ids)
    return [hydrated[i] for i in ids if i in hydrated]


def _hit(expected_terms, chunks):
    """recall@5: any expected term appears in a top-k chunk text/title."""
    if not expected_terms:
        return None
    for c in chunks:
        if isinstance(c, dict):
            hay = (c.get("text") or "") + " " + (c.get("title") or "")
        else:
            hay = (getattr(c, "text", "") or "") + " " + (
                getattr(c, "title", "") or "")
        hay = hay.lower()
        if any(t.lower() in hay for t in expected_terms):
            return True
    return False


_STOP = {"the", "and", "for", "with", "that", "this", "from", "have",
         "what", "was", "were", "are", "does", "did", "about", "their",
         "they", "them", "when", "where", "which", "while", "would",
         "could", "should", "there", "been", "being", "into", "over"}


def _content_words(text):
    return {w.strip(".,;:!?()[]'\"").lower()
            for w in (text or "").split()
            if len(w.strip(".,;:!?()[]'\"")) >= 5
            and w.strip(".,;:!?()[]'\"").lower() not in _STOP}


def _grounded(res, chunks, expect):
    """Grounding check.

    refuse-expected: correct iff the pipeline refused (insufficient gate
    or the model itself said it doesn't have the data).
    answer-expected: correct iff answered with citations AND the answer's
    content words mostly appear in the retrieved chunk texts (i.e. the
    answer plausibly came from the data, not the model's priors).
    """
    answer = (res.get("answer") or "")
    refused = ("don't have" in answer.lower()
               or res.get("status") == "insufficient")
    if expect == "refuse":
        return refused
    if res.get("status") != "answered" or refused:
        return False
    if not res.get("citations"):
        return False
    words = _content_words(answer)
    if not words:
        return False
    corpus = " ".join(
        (getattr(c, "text", "") or "") + " " + (getattr(c, "title", "") or "")
        for c in chunks).lower()
    hits = sum(1 for w in words if w in corpus)
    return hits / len(words) >= 0.3


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--questions", required=True)
    ap.add_argument("--out", default="scripts/rag_eval_results.json")
    ap.add_argument("--skip-index", action="store_true")
    ap.add_argument("--retrieval-only", action="store_true",
                    help="measure recall/latency only, skip LLM answers")
    args = ap.parse_args()

    questions = json.loads(Path(args.questions).read_text(
        encoding="utf-8"))
    eng, session = _engine_session()
    settings = get_settings()
    project = _resolve(session, args.project)

    # ── indexing speed ────────────────────────────────────────────────
    if not args.skip_index:
        t0 = time.monotonic()
        run = indexer.run_index(session, project.id, settings,
                                trigger="eval")
        index_secs = time.monotonic() - t0
        print(f"index: status={run.status} docs={run.documents_written} "
              f"chunks={run.chunks_written} "
              f"del={run.chunks_deleted} err={run.errors} "
              f"time={index_secs:.1f}s")
    else:
        index_secs = 0.0

    results = []
    for i, q in enumerate(questions, 1):
        question = q["q"]
        terms = q.get("expect_terms") or []
        expect = q.get("expect", "answer")
        row = {"i": i, "q": question, "expect": expect}

        # retrieval legs + hybrid recall@5
        t0 = time.monotonic()
        vec = _leg_hits(session, project.id, question, settings, "vector")
        row["vec_recall"] = _hit(terms, vec)
        row["vec_ms"] = int((time.monotonic() - t0) * 1000)

        t0 = time.monotonic()
        fts = _leg_hits(session, project.id, question, settings, "fts")
        row["fts_recall"] = _hit(terms, fts)
        row["fts_ms"] = int((time.monotonic() - t0) * 1000)

        t0 = time.monotonic()
        hyb = retrieve.retrieve(session, project.id, question, settings,
                                top_k=settings.rag_top_k)
        row["hybrid_recall"] = _hit(terms, hyb)
        row["hybrid_ms"] = int((time.monotonic() - t0) * 1000)

        # grounded answer (+ retrieval chunks for the grounding check)
        if args.retrieval_only:
            row["answer_ms"] = 0
            row["status"] = "skipped"
            row["refused"] = None
            row["grounded"] = None
            row["citations"] = 0
            row["answer_preview"] = ""
            results.append(row)
            print(f"[{i:2d}/40] {question[:60]!r:62} "
                  f"vec={row['vec_recall']} fts={row['fts_recall']} "
                  f"hyb={row['hybrid_recall']} (retrieval only)")
            continue
        t0 = time.monotonic()
        chunks_for_grounding = retrieve.retrieve(
            session, project.id, question, settings,
            top_k=settings.rag_top_k)
        res = rag_ask.answer_question(session, project.id, question,
                                      settings)
        row["answer_ms"] = int((time.monotonic() - t0) * 1000)
        row["status"] = res.get("status")
        row["refused"] = ("don't have" in (res.get("answer") or "").lower()
                          or res.get("status") == "insufficient")
        row["grounded"] = _grounded(res, chunks_for_grounding, expect)
        row["citations"] = len(res.get("citations") or [])
        row["answer_preview"] = (res.get("answer") or "")[:300]
        results.append(row)
        print(f"[{i:2d}/40] {question[:60]!r:62} "
              f"vec={row['vec_recall']} fts={row['fts_recall']} "
              f"hyb={row['hybrid_recall']} ans={row['status']} "
              f"grounded={row['grounded']} {row['answer_ms']}ms")

    # ── aggregate ─────────────────────────────────────────────────────
    def _rate(key):
        vals = [r[key] for r in results if r[key] is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    answerable = [r for r in results if r["expect"] == "answer"]
    refusable = [r for r in results if r["expect"] == "refuse"]
    summary = {
        "project": project.slug,
        "questions": len(results),
        "index_seconds": round(index_secs, 1),
        "recall_at_5": {
            "vector": _rate("vec_recall"),
            "fts": _rate("fts_recall"),
            "hybrid": _rate("hybrid_recall"),
        },
        "answerable": len(answerable),
        "refuse_expected": len(refusable),
        "answered_ok": (None if args.retrieval_only else
                        sum(1 for r in answerable
                            if r["status"] == "answered")),
        "grounded_ok": (None if args.retrieval_only else
                        sum(1 for r in answerable if r["grounded"])),
        "refusals_ok": (None if args.retrieval_only else
                        sum(1 for r in refusable if r["refused"])),
        "latency_ms": {
            "retrieve_p50": int(statistics.median(
                [r["hybrid_ms"] for r in results])),
            "answer_p50": int(statistics.median(
                [r["answer_ms"] for r in results])),
            "answer_mean": int(statistics.mean(
                [r["answer_ms"] for r in results])),
        },
    }
    out = {"summary": summary, "results": results}
    Path(args.out).write_text(json.dumps(out, indent=2),
                              encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, indent=2))
    print(f"\nresults -> {args.out}")
    session.close()
    eng.dispose()


if __name__ == "__main__":
    main()
