from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..services.person_name_completion import fuller_name
from ..value_objects.identifiers import new_id

# How real each source is, best first. Lower = more trustworthy. Mirrored (as
# an ORDER BY) in infrastructure/repositories/company_person_repo.py — the two
# encode the same judgement, so a change here needs the same change there.
# ``supercias`` (Ecuador's official registry, Fase 1) is ranked before anyone
# produces it so the day it lands it does not sort as "unknown".
SOURCE_QUALITY = ("pipeline", "supercias", "apollo", "web")
MOCK = "mock"

# Fields that carry provider/scraper VALUES, as opposed to identity (name),
# bookkeeping (id, created_at) or provenance (source, details). These are what
# a merge picks the best of, field by field.
_VALUE_FIELDS = (
    "title",
    "seniority",
    "department",
    "location",
    "email",
    "phone",
    "linkedin_url",
    "photo_url",
    "headline",
)


def source_quality(source: str | None) -> int:
    """Lower = more trustworthy. An unranked label still beats ``mock``: a
    source we haven't classified may well be real, invented filler never is."""
    if source == MOCK:
        return len(SOURCE_QUALITY) + 1
    try:
        return SOURCE_QUALITY.index(source or "")
    except ValueError:
        return len(SOURCE_QUALITY)


@dataclass
class CompanyPerson:
    """One employee on a target company's roster (Apollo-style 'People' tab).

    Distinct from ``KeyContact`` (the few decision-makers the pipeline saves
    as leads): this is the broader employee directory filled by the company
    enrichment provider.

    Two different questions get asked about where a row came from, and one
    field cannot answer both because they diverge the moment a row is enriched:

    * ``source`` — provenance of the data the row holds RIGHT NOW. Mutable, by
      design: Apollo enriching a scraped row makes the values on it Apollo's,
      and the UI badge plus the SQL ranking must say so (a placeholder filled
      with real data is no longer a placeholder; ``mock`` filler must never
      pass itself off as real).
    * ``discovered_by`` — the channel that FOUND this person. Immutable: the
      web scraper found them, and no later enrichment changes that fact.

    The roster refresh decides what it may delete from ``discovered_by``, never
    from ``source``: keying ownership off the mutable label meant one click on
    "Traer contactos" relabelled a scraped row ``apollo`` and the next refresh
    deleted it as its own — evidence (``source_url``) and all.

    ``discovered_by`` lives inside the ``details`` JSON rather than in a column
    of its own: it needs no schema migration, and the HTTP schema reads named
    keys out of ``details``, so it stays invisible to the API and the badge.
    """

    workspace_id: str
    company_id: str
    name: str
    title: str | None = None
    seniority: str | None = None
    department: str | None = None
    location: str | None = None
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    photo_url: str | None = None
    headline: str | None = None
    # Rich extras (Apollo): {functions, employment_history, twitter, github,
    # email_status}, plus the provenance key {discovered_by} stamped below.
    details: dict = field(default_factory=dict)
    source: str = MOCK  # pipeline | supercias | apollo | web | mock
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)

    def __post_init__(self) -> None:
        # Stamp the discovery channel once, at birth, where it is still known
        # for free: every producer builds a row with source = the channel that
        # just found the person. Doing it here (rather than at each call site)
        # is what makes the guarantee hold for channels this entity has never
        # heard of. Stamped only when absent: rows rebuilt from the DB already
        # carry it, and re-reading one must never re-stamp a relabelled source
        # over the original channel — that is the whole bug this field exists
        # to kill. The dict is copied so a caller's literal is never mutated.
        self.details = dict(self.details or {})
        if not self.details.get("discovered_by"):
            self.details["discovered_by"] = self._legacy_discovered_by()

    def _legacy_discovered_by(self) -> str:
        """Best guess for rows stored before ``discovered_by`` existed.

        ``source`` is the honest default — for every unenriched row it IS the
        discovery channel. The exception is a row the old relabelling code
        already rewrote to ``apollo``: ``source_url`` is proof the scraper is
        the one who found them (nothing else writes it), so trust it over the
        label and keep those rows un-deletable.
        """
        if self.source != "web" and (self.details or {}).get("source_url"):
            return "web"
        return self.source

    @property
    def discovered_by(self) -> str:
        """The channel that found this person. Immune to relabelling."""
        return (self.details or {}).get("discovered_by") or self.source

    def absorb(self, other: "CompanyPerson") -> "CompanyPerson":
        """Fold a duplicate of the same human into this row, in place.

        The rule is best-value-per-field, NOT first-row-wins: whoever ranks
        better supplies each field and the other backfills what it left blank,
        so a real email can never lose to a ``None`` just because the row
        holding it was built second.

        This row is always the survivor (the caller picks it for a reason —
        typically it owns the id and the evidence a fresh pass cannot rebuild),
        so ``discovered_by`` is deliberately carried over untouched: absorbing
        somebody else's data must never move ownership of the row.
        """
        keep_discovered_by = self.discovered_by

        # Invented filler is not data. Blank-filling a real row from a mock row
        # would launder made-up values into a row the UI badges as real, which
        # is the one thing the badge exists to prevent — so a mock duplicate
        # contributes nothing and is simply dropped by the caller's dedupe.
        if other.source == MOCK and self.source != MOCK:
            return self

        better, worse = (
            (self, other)
            if source_quality(self.source) <= source_quality(other.source)
            else (other, self)
        )
        for f in _VALUE_FIELDS:
            setattr(self, f, getattr(better, f) or getattr(worse, f))

        # Same precedence for the extras, per key: the better row's non-empty
        # values win, the worse row backfills the rest (e.g. a scraped row's
        # source_url survives an Apollo overlay that has no such key).
        merged = {**(worse.details or {})}
        merged.update(
            {k: v for k, v in (better.details or {}).items() if v not in (None, "", [], {})}
        )
        merged["discovered_by"] = keep_discovered_by
        self.details = merged

        # The badge names who actually supplied the values. A better-ranked row
        # that turned out to be empty (a key_contact with just a name) supplied
        # nothing, so it must not lend its label to the other row's data.
        contributed = any(getattr(better, f) for f in _VALUE_FIELDS)
        self.source = better.source if contributed else worse.source
        return self

    def merge_duplicate(self, other: "CompanyPerson") -> "CompanyPerson":
        """``absorb`` for a duplicate that is WRITTEN differently ("Ribadeneira
        Jaramillo Alejandro" from the registry, "Alejandro Ribadeneira
        Jaramillo" off the company's own site): besides the values, the row
        takes whichever spelling says more. The registry's verbatim filing
        stays in ``details["registry_name"]`` either way."""
        name = fuller_name(
            self.name, other.name, current_is_registry=self.discovered_by == "supercias"
        )
        # "Representante Legal" is the capacity the tax registry files someone
        # under, not their job: when another channel knows the actual position
        # ("Gerente General"), that is the title a salesperson needs to see.
        legal_capacity = (self.title or "").strip().lower() == "representante legal"
        title = other.title if legal_capacity and other.title else None
        self.absorb(other)
        self.name = name
        if title:
            self.details["registry_title"] = self.title
            self.title = title
        return self
