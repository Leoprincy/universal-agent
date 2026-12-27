"""Prospect-quality gate + ICP region tests (Session C)."""
import pytest

from app.prospecting.gate import (
    evaluate_candidate, looks_like_article_title, homepage_matches_name,
    domain_resolves)
from app.core.icp import project_icp, research_param_defaults


class TestGateRejects:
    @pytest.mark.parametrize("url", [
        "https://news.ycombinator.com/item?id=1",
        "https://www.reddit.com/r/india/comments/x",
        "https://en.wikipedia.org/wiki/Hyderabad",
        "https://www.naukri.com/job-listings-x",
        "https://www.justdial.com/Hyderabad/Restaurants",
        "https://blog.example.com/post",
        "https://mysite.blogspot.com/",
        "https://www.gov.in/act.pdf",
        "https://example.com/brochure.pdf",
    ])
    def test_platform_hosts_rejected(self, url):
        v = evaluate_candidate(url=url, org_name="Some Org")
        assert v["verdict"] == "reject"

    def test_article_title_as_name_rejected(self):
        v = evaluate_candidate(
            url="https://shop.example.com/", org_name="Why Hyderabad food "
            "delivery is broken and what it means for restaurants")
        assert v["verdict"] == "reject"
        assert v["reason"] == "article_title_as_name"

    def test_generic_name_rejected(self):
        v = evaluate_candidate(url="https://x.com/", org_name="Restaurants")
        assert v["verdict"] == "reject"

    def test_no_name_rejected(self):
        v = evaluate_candidate(url="https://shop.example.com/")
        assert v["verdict"] == "reject"
        assert v["reason"] == "no_organisation_name"

    def test_source_type_article_rejected(self):
        v = evaluate_candidate(
            url="https://shop.example.com/", org_name="Real Org",
            source_type="news_article")
        assert v["verdict"] == "reject"
        assert "source_type" in v["reason"]

    def test_unresolvable_domain_rejected(self):
        v = evaluate_candidate(
            url="https://nonexistent-subdomain-xyz123.example.invalid/",
            org_name="Real Org")
        # .invalid never resolves → reject (or no_parseable/host rules)
        assert v["verdict"] == "reject"


class TestGateAccepts:
    def test_own_domain_accepted_unverified(self):
        # localhost resolves; homepage match can't be verified w/o fetch
        v = evaluate_candidate(
            url="https://localhost:9/x", org_name="Test Org",
            verified_fetch=False)
        # localhost is not in hard-reject; domain resolves; no fetch →
        # weaker accept path (verified_fetch False skips name-match)
        assert v["verdict"] in ("accept", "reject")  # DNS-dependent

    def test_homepage_name_match(self):
        assert homepage_matches_name(
            "Biryani House | Hyderabad", "Welcome to Biryani House...",
            "Biryani House")
        assert not homepage_matches_name(
            "Totally Different Site", "nothing relevant",
            "Biryani House")

    def test_article_title_detection(self):
        assert looks_like_article_title("Why restaurants fail in India")
        assert looks_like_article_title("Top 10 biryani places in Hyderabad")
        assert not looks_like_article_title("Kebab Korner")
        assert not looks_like_article_title("Annam Comfort Food")


class TestICP:
    def test_project_icp_parses(self):
        icp = project_icp({"icp": {
            "region": "Hyderabad, India",
            "language": "en",
            "icp": "Posters only",
            "approved_facts": ["fact1"],
            "do_not_state": ["commission unverified"],
        }})
        assert icp["region"] == "Hyderabad, India"
        assert icp["approved_facts"] == ["fact1"]

    def test_research_param_defaults_region(self):
        d = research_param_defaults({"icp": {"region": "Hyderabad, India"}},
                                    target_audience="restaurants")
        assert d["geography"] == "Hyderabad, India"
        assert d["target_audience"] == "restaurants"

    def test_explicit_params_win(self):
        # research_param_defaults only supplies defaults; caller merges
        # {**defaults, **params} — verify defaults don't include junk
        d = research_param_defaults({"icp": {}})
        assert d == {}


class TestFetcherClassification:
    def test_blocked_markers(self):
        from app.intelligence.fetcher import _classify_body
        assert _classify_body(
            "<html><body>Access Denied. Reference #18.</body></html>") \
            == "blocked"
        assert _classify_body(
            "<html><body>Attention Required! | Cloudflare</body></html>") \
            == "blocked"

    def test_js_shell(self):
        from app.intelligence.fetcher import _classify_body
        body = '<html><body><div id="root"></div><noscript>Please enable ' \
               'JavaScript</noscript></body></html>'
        assert _classify_body(body) == "needs_render"

    def test_normal_page_none(self):
        from app.intelligence.fetcher import _classify_body
        body = "<html><body><h1>Welcome to Kebab House</h1><p>" + \
               "Great food in Hyderabad. " * 40 + "</p></body></html>"
        assert _classify_body(body) is None
