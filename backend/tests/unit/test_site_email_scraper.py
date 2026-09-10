"""SiteEmailScraper: mailboxes the company publishes on its own site.

Why it exists: no Ecuadorian open dataset carries an email and Apollo skips
most local SMEs, so the contacto page is the one email source that always
remains — and it needs no search engine (only the engines block this network;
the company's own site answers fine).
"""
from __future__ import annotations

from app.application.agents.site_email_scraper import SiteEmailScraper
from app.application.ports.web_intel import PageContent, WebIntel


class _StubWeb:
    def __init__(self, pages: list[PageContent], raise_it: bool = False) -> None:
        self._pages = pages
        self._raise = raise_it
        self.calls: list[str] = []

    def collect(self, domain: str, *, search_queries=None, max_pages: int = 5) -> WebIntel:
        self.calls.append(domain)
        if self._raise:
            raise RuntimeError("site down")
        assert search_queries is None  # site pages only: engines are dead anyway
        return WebIntel(pages=self._pages)


def _page(url: str, text: str) -> PageContent:
    return PageContent(url=url, title=None, text=text, source="site")


def test_extracts_published_emails_own_domain_first():
    pages = [
        _page(
            "https://acme.com.ec/contacto",
            "Escríbenos a info@acme.com.ec o ventas@acme.com.ec · síguenos",
        ),
        # PyMEs often publish a personal mailbox — it counts, after the own-domain ones.
        _page("https://acme.com.ec/nosotros", "Gerencia: acmegerencia@gmail.com"),
    ]
    out = SiteEmailScraper(_StubWeb(pages)).extract("acme.com.ec")

    assert [e.email for e in out] == [
        "info@acme.com.ec",
        "ventas@acme.com.ec",
        "acmegerencia@gmail.com",
    ]
    assert out[0].source_url == "https://acme.com.ec/contacto"


def test_ignores_asset_names_trackers_and_noreply():
    pages = [
        _page(
            "https://acme.com.ec/",
            "logo@2x.png fondo@3x.webp error@sentry.io noreply@acme.com.ec "
            "v1@1.5 real@acme.com.ec",
        )
    ]
    out = SiteEmailScraper(_StubWeb(pages)).extract("acme.com.ec")

    assert [e.email for e in out] == ["real@acme.com.ec"]


def test_dedupes_and_caps():
    text = " ".join(f"buzon{i}@acme.ec" for i in range(10)) + " info@acme.ec info@acme.ec"
    out = SiteEmailScraper(_StubWeb([_page("https://acme.ec/", text)])).extract("acme.ec")

    assert len(out) == 6  # cap
    assert len({e.email for e in out}) == 6  # no duplicates


def test_no_domain_no_web_intel_or_dead_site_yield_empty():
    assert SiteEmailScraper(None).extract("acme.ec") == []
    assert SiteEmailScraper(_StubWeb([])).extract("") == []
    assert SiteEmailScraper(_StubWeb([], raise_it=True)).extract("acme.ec") == []


def test_www_prefix_still_counts_as_own_domain():
    pages = [_page("https://www.acme.ec/contacto", "info@acme.ec y otro@ajeno.com")]
    out = SiteEmailScraper(_StubWeb(pages)).extract("www.acme.ec")

    assert [e.email for e in out][0] == "info@acme.ec"
