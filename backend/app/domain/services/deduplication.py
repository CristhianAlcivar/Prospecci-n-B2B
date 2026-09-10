"""Lead identity & deduplication rules (pure)."""
from __future__ import annotations

from ..entities.lead import Lead
from ..value_objects.linkedin_url import LinkedInUrl
from .text import slugify


def dedup_key(linkedin_url: str | None, name: str, company: str | None = None) -> str:
    """Stable identity key. Prefers the normalized LinkedIn URL, falling
    back to a name(+company) slug."""
    if linkedin_url:
        try:
            return "li:" + LinkedInUrl(linkedin_url).normalized
        except ValueError:
            pass
    base = slugify(name or "")
    if company:
        base = f"{base}@{slugify(company)}"
    return "nm:" + base


def merge_into(primary: Lead, other: Lead) -> Lead:
    """Fill empty fields of ``primary`` from ``other`` (non-destructive)."""
    for attr in ("linkedin_url", "headline", "company", "location"):
        if not getattr(primary, attr) and getattr(other, attr):
            setattr(primary, attr, getattr(other, attr))
    if primary.sentiment is None and other.sentiment is not None:
        primary.sentiment = other.sentiment
    return primary
