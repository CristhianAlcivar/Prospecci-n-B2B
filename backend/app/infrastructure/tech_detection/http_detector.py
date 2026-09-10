"""HTTP technology detector (httpx).

Fetches a company's homepage and matches the SIGNATURES catalog against
the page HTML. It sees the PRESENT only: it records when WE detected the
tech (detected_at), not when the company adopted it. Adoption-date history
would need a technographic database (BuiltWith / Wappalyzer).
"""
from __future__ import annotations

import logging

import httpx

from ...application.dto.external import TechDetection
from ...application.ports.tech_detector import TechDetectorPort
from ...domain.clock import utcnow
from .signatures import (
    category_of,
    detect_in_html,
    detect_stack,
    extract_description,
    extract_emails,
    extract_linkedin,
    extract_title,
    extract_visible_text,
    verdict_of,
)

logger = logging.getLogger("prospeccion.tech_detector")

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ProspectBot/0.1; +local)"}


class HttpTechDetector(TechDetectorPort):
    def __init__(self, timeout: float = 12.0) -> None:
        self._timeout = timeout

    def detect(self, domain: str) -> TechDetection:
        now = utcnow()
        clean = domain.strip().rstrip("/")
        if not clean:
            return TechDetection(
                domain=domain, detected_at=now, category="error",
                verdict="dominio vacío", error="empty domain",
            )
        urls = (
            [clean]
            if clean.startswith(("http://", "https://"))
            else [f"https://{clean}", f"http://{clean}"]
        )
        last_exc: Exception | None = None
        for url in urls:
            try:
                resp = httpx.get(
                    url, headers=_HEADERS, timeout=self._timeout, follow_redirects=True
                )
                html = resp.text
                found = detect_in_html(html)
                return TechDetection(
                    domain=clean,
                    detected_at=now,
                    technologies=found,
                    category=category_of(found),
                    verdict=verdict_of(found),
                    title=extract_title(html),
                    description=extract_description(html),
                    stack=detect_stack(html),
                    emails=extract_emails(html),
                    linkedin_url=extract_linkedin(html),
                    page_text=extract_visible_text(html),
                )
            except Exception as exc:  # network / SSL / timeout
                last_exc = exc
        logger.info("tech detect failed for %s: %s", clean, last_exc)
        return TechDetection(
            domain=clean, detected_at=now, category="error",
            verdict=f"no se pudo analizar ({last_exc})", error=str(last_exc),
        )
