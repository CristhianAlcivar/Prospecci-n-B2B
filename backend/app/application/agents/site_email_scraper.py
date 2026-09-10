"""SiteEmailScraper — the emails a company PUBLISHES on its own website.

No open Ecuadorian dataset carries an email, and Apollo covers few local
SMEs — but a PyME's own contacto page very often prints one (info@, ventas@,
sometimes a person's direct mailbox). That page is reachable even from this
network: only the search ENGINES block us; fetching the company's site
directly works. So this is the one email source that needs neither a paid
provider nor a working web search.

Pure regex over the pages the crawler already prioritises (contacto /
nosotros first) — no LLM. These are mailboxes the company itself publishes to
be written to, with the URL kept as provenance.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..ports.web_intel import WebIntelPort

_EMAIL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")

# An "@" in page text is not always a mailbox. Asset names (logo@2x.png),
# tracker/example hosts and no-reply mailboxes are noise, not contact channels.
_DENY_DOMAIN_ENDINGS = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js",
)
_DENY_DOMAINS = ("example.com", "sentry.io", "wixpress.com", "sentry-next.wixpress.com")
_DENY_LOCALS = ("noreply", "no-reply", "no_reply", "donotreply")

_MAX_PAGES = 5
_MAX_EMAILS = 6


@dataclass(frozen=True)
class SiteEmail:
    email: str
    source_url: str

    def as_dict(self) -> dict:
        return {"email": self.email, "source_url": self.source_url}


class SiteEmailScraper:
    def __init__(self, web_intel: WebIntelPort | None = None) -> None:
        self._web = web_intel

    def extract(self, domain: str | None) -> list[SiteEmail]:
        if self._web is None or not (domain or "").strip():
            return []
        try:
            # Site pages only — no search queries: the engines are blocked
            # from this network anyway, and the mailboxes live on the site.
            intel = self._web.collect(domain, max_pages=_MAX_PAGES)
        except Exception:  # best-effort: a dead site is "no emails", not a crash
            return []
        dom = domain.strip().lower().removeprefix("www.")
        own: list[SiteEmail] = []
        other: list[SiteEmail] = []
        seen: set[str] = set()
        for page in intel.pages:
            for raw in _EMAIL_RE.findall(page.text or ""):
                email = raw.strip().strip(".").lower()
                if email in seen or not self._usable(email):
                    continue
                seen.add(email)
                bucket = own if email.endswith("@" + dom) or email.endswith("." + dom) else other
                bucket.append(SiteEmail(email=email, source_url=page.url))
        # The company's own mailboxes first; a PyME's gmail still counts, after.
        return [*own, *other][:_MAX_EMAILS]

    @staticmethod
    def _usable(email: str) -> bool:
        local, _, domain = email.rpartition("@")
        if not local or local.split("+", 1)[0] in _DENY_LOCALS:
            return False
        if domain.endswith(_DENY_DOMAIN_ENDINGS) or domain in _DENY_DOMAINS:
            return False
        # A real mailbox ends in a TLD, not in a version/scale number
        # ("logo@2x", "v1@1.5"): the last label must be alphabetic.
        tld = domain.rsplit(".", 1)[-1]
        return tld.isalpha() and len(tld) >= 2
