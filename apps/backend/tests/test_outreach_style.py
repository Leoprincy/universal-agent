"""Sellbird-style outbound work tests: style gate, send window,
humanizer safety checks. Pure functions — no DB required."""
from datetime import datetime, timezone

from app.services import draft_humanizer, email_style, send_window


# ── email_style ──────────────────────────────────────────────────────────

def test_tidy_fixes_typography_only():
    s = "Hi\u00a0Sam,\u2026 it’s “great”\u2014 ok"
    out = email_style.tidy(s)
    assert "\u00a0" not in out and "\u2026" not in out
    assert "\u2014" in out  # dashes are violations, not typography
    assert "it's" in out.replace("’", "'") or "it" in out


def test_check_style_flags_dashes_and_exclamations():
    v = email_style.check_style("Hi — quick note!", "Body — text!")
    assert "em_or_en_dash" in v
    assert "exclamation_mark" in v


def test_check_style_flags_banned_phrases():
    v = email_style.check_style(
        "Quick question", "I hope this finds you well. Reaching out!")
    assert any(c.startswith("banned_phrase") for c in v)
    assert any(c.startswith("subject_banned") for c in v)


def test_check_style_clean_email_passes():
    v = email_style.check_style(
        "frenvi intro",
        "Hi Sam,\n\nWe help teams post hourly work. "
        "Worth a look?")
    assert v == []


def test_cold_email_question_and_word_cap():
    body = "Q1? Q2? " + "word " * 80
    v = email_style.check_style("s", body, cold=True, max_words=60)
    assert "multiple_questions" in v
    assert any(c.startswith("over_word_cap") for c in v)


# ── send_window ──────────────────────────────────────────────────────────

def _utc(y, m, d, h):
    return datetime(y, m, d, h, tzinfo=timezone.utc)


def test_window_disabled_by_default():
    assert send_window.in_window(send_window.window_config({}))
    assert send_window.outside_window({}) is False


def test_window_inside_hours():
    cfg = {"enabled": True, "timezone": "UTC",
           "start_hour": 9, "end_hour": 17, "weekdays_only": False}
    # 2026-12-21 is a Monday; 10:00 UTC inside.
    assert send_window.in_window(cfg, _utc(2026, 12, 21, 10))
    assert not send_window.in_window(cfg, _utc(2026, 12, 21, 3))


def test_window_weekdays_only():
    cfg = {"enabled": True, "timezone": "UTC",
           "start_hour": 9, "end_hour": 17, "weekdays_only": True}
    # 2026-12-19 is a Saturday, 10:00 UTC — inside hours but weekend.
    assert not send_window.in_window(cfg, _utc(2026, 12, 19, 10))


def test_window_timezone_conversion():
    # 14:00 UTC = 19:30 IST — outside a 9-17 IST window.
    cfg = {"enabled": True, "timezone": "Asia/Kolkata",
           "start_hour": 9, "end_hour": 17, "weekdays_only": False}
    assert not send_window.in_window(cfg, _utc(2026, 12, 21, 14))
    # 04:00 UTC = 09:30 IST — inside.
    assert send_window.in_window(cfg, _utc(2026, 12, 21, 4))


def test_window_bad_timezone_falls_back_to_utc():
    cfg = {"enabled": True, "timezone": "Not/AZone",
           "start_hour": 0, "end_hour": 24, "weekdays_only": False}
    assert send_window.in_window(cfg, _utc(2026, 12, 21, 12))


def test_window_reads_project_metadata():
    meta = {"outreach": {"send_window": {
        "enabled": True, "timezone": "UTC",
        "start_hour": 0, "end_hour": 24, "weekdays_only": False}}}
    cfg = send_window.window_config(meta)
    assert cfg["enabled"] is True


# ── draft_humanizer safety checks ────────────────────────────────────────

def test_humanizer_disabled_returns_none(monkeypatch):
    monkeypatch.setenv("UGA_OUTREACH_HUMANIZE", "false")
    draft_humanizer.get_settings.cache_clear()
    try:
        assert draft_humanizer.humanize_draft("Hi there, body.") is None
    finally:
        draft_humanizer.get_settings.cache_clear()


def test_acceptable_rewrite_passes():
    orig = ("Hi Sam,\n\nWe help teams post hourly work in India. "
            "Worth a look?\n\nBest,\nThe Team")
    rw = ("Hi Sam,\n\nWe help teams post hourly work in India. "
          "Worth a look?\n\nBest,\nThe Team")
    assert draft_humanizer._acceptable(orig, rw) is True


def test_acceptable_rejects_dropped_facts():
    orig = "Pricing starts at $50/month. Interested?"
    rw = "Pricing is flexible. Interested?"
    assert draft_humanizer._acceptable(orig, rw) is False


def test_acceptable_rejects_new_dash_and_meta():
    orig = "Hi Sam, quick note about Frenvi."
    assert draft_humanizer._acceptable(orig, "Hi Sam — quick note") is False
    assert draft_humanizer._acceptable(
        orig, "I can't rewrite this, but here's the email") is False
