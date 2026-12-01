"""Apollo.io company enrichment adapter (Apollo-style company profile).

Two endpoints:
  * ``GET /organizations/enrich?domain=`` — firmographics: industry, size,
    annual revenue, funding rounds, founded year, HQ, socials.
  * ``POST /mixed_people/api_search`` with ``q_organization_domains_list`` —
    the company's employee roster (emails come locked; reveal them per-lead
    via the existing /people/match enrichment).

NOTE: requires a PAID Apollo plan with API access. Shapes follow Apollo's
public docs — verify against your plan when you plug in a real key.
"""
from __future__ import annotations

import logging

import httpx

from ...application.dto.external import (
    EmployeeDirectory,
    EmployeeRecord,
    OrganizationProfile,
)
from ...application.ports.company_enrichment import CompanyEnrichmentPort

logger = logging.getLogger("prospeccion.apollo")

_PER_PAGE = 100  # Apollo's max page size
_MAX_PAGES = 3  # roster cap per enrich call (credits/latency guard)


class ApolloCompanyEnrichment(CompanyEnrichmentPort):
    def __init__(self, api_key: str, base_url: str = "https://api.apollo.io/api/v1") -> None:
        self._key = api_key
        self._base = base_url.rstrip("/")

    def _headers(self) -> dict:
        return {
            "X-Api-Key": self._key,
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
        }

    # --- firmographics ------------------------------------------------
    def enrich_organization(
        self, *, domain: str, name: str
    ) -> OrganizationProfile | None:
        if not (domain or "").strip():
            return None  # the endpoint keys on the domain; nothing to ask
        try:
            resp = httpx.get(
                f"{self._base}/organizations/enrich",
                headers=self._headers(),
                params={"domain": domain},
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:  # network / auth / quota
            logger.warning("Apollo org enrich failed for %s: %s", domain, exc)
            return None

        org = data.get("organization") or {}
        if not org:
            return None
        return self._to_profile(org, domain=domain, name=name)

    @staticmethod
    def _to_profile(org: dict, *, domain: str, name: str) -> OrganizationProfile:
        location = ", ".join(
            x for x in (org.get("city"), org.get("state"), org.get("country")) if x
        )
        revenue = org.get("annual_revenue_printed")
        if not revenue and org.get("annual_revenue") is not None:
            revenue = f"US$ {org['annual_revenue']:,}"
        funding_events = [
            {
                "date": e.get("date"),
                "type": e.get("type"),
                "amount": e.get("amount"),
                "currency": e.get("currency"),
                "investors": e.get("investors"),
                "news_url": e.get("news_url"),
            }
            for e in (org.get("funding_events") or [])
            if isinstance(e, dict)
        ]
        market_cap = org.get("market_cap")
        # Tech stack: prefer the categorized list, fall back to plain names.
        technologies: list[dict] = []
        for t in org.get("current_technologies") or []:
            if isinstance(t, dict) and t.get("name"):
                technologies.append(
                    {"name": t["name"], "category": t.get("category") or None}
                )
        if not technologies:
            technologies = [
                {"name": n, "category": None}
                for n in (org.get("technology_names") or [])
                if isinstance(n, str)
            ]
        social = {
            "twitter": org.get("twitter_url"),
            "facebook": org.get("facebook_url"),
            "blog": org.get("blog_url"),
            "crunchbase": org.get("crunchbase_url"),
        }
        return OrganizationProfile(
            name=org.get("name") or name,
            domain=org.get("primary_domain") or domain,
            industry=org.get("industry"),
            description=org.get("short_description"),
            employee_count=org.get("estimated_num_employees"),
            annual_revenue=revenue,
            founded_year=org.get("founded_year"),
            location=location or org.get("raw_address"),
            phone=(org.get("primary_phone") or {}).get("sanitized_number")
            or org.get("phone"),
            website_url=org.get("website_url"),
            linkedin_url=org.get("linkedin_url"),
            logo_url=org.get("logo_url"),
            total_funding=org.get("total_funding_printed"),
            latest_funding_stage=org.get("latest_funding_stage"),
            latest_funding_date=org.get("latest_funding_round_date"),
            funding_events=funding_events,
            publicly_traded_symbol=org.get("publicly_traded_symbol"),
            market_cap=str(market_cap) if market_cap is not None else None,
            keywords=[k for k in (org.get("keywords") or []) if isinstance(k, str)][:25],
            technologies=technologies[:60],
            departments={
                k: v
                for k, v in (org.get("departmental_head_count") or {}).items()
                if isinstance(v, (int, float)) and v
            },
            secondary_industries=[
                s for s in (org.get("secondary_industries") or []) if isinstance(s, str)
            ],
            social={k: v for k, v in social.items() if v},
            industry_codes={
                "sic": org.get("sic_codes") or [],
                "naics": org.get("naics_codes") or [],
            },
            alexa_ranking=org.get("alexa_ranking"),
            source="apollo",
            confidence=0.9,
            raw={"id": org.get("id")},
        )

    # --- employee roster ----------------------------------------------
    def list_employees(
        self, *, domain: str, name: str, limit: int = 100
    ) -> EmployeeDirectory:
        if not (domain or "").strip():
            # Without a domain the body's org filter is [None]/[""], which
            # Apollo silently drops — and an UNFILTERED people search answers
            # with random popular profiles. Live case: a domainless Ecuadorian
            # retailer got 88 strangers (LinkedIn celebrities included) on its
            # roster, and the one-click then paid credits revealing their
            # emails. An explicit error keeps the roster untouched and tells
            # the user what is actually missing.
            return EmployeeDirectory(
                provider="apollo",
                error=(
                    "la empresa no tiene dominio web confirmado: sin él la "
                    "búsqueda de empleados traería gente de otras empresas"
                ),
            )
        employees: list[EmployeeRecord] = []
        total = 0
        page = 1
        while len(employees) < limit and page <= _MAX_PAGES:
            body = {
                "page": page,
                "per_page": min(_PER_PAGE, limit),
                "q_organization_domains_list": [domain],
            }
            try:
                resp = httpx.post(
                    f"{self._base}/mixed_people/api_search",
                    headers=self._headers(),
                    json=body,
                    timeout=30.0,
                )
                resp.raise_for_status()
                data = resp.json()
            except Exception as exc:
                logger.warning("Apollo employee search failed for %s: %s", domain, exc)
                if employees:
                    break  # keep what we already fetched
                return EmployeeDirectory(provider="apollo", error=str(exc))

            people = data.get("people") or []
            employees.extend(self._to_employee(p) for p in people)
            total = int(
                (data.get("pagination") or {}).get("total_entries", len(employees)) or 0
            )
            if not people or len(employees) >= total:
                break
            page += 1

        return EmployeeDirectory(
            employees=employees[:limit], total=max(total, len(employees)), provider="apollo"
        )

    # --- targeted search by title (fill buying-committee gaps) ----------
    def find_people(
        self,
        *,
        domain: str,
        name: str,
        titles: list[str],
        limit: int = 10,
        linkedin_url: str | None = None,
    ) -> EmployeeDirectory:
        if not (domain or "").strip():
            # Same guard as list_employees: without the domain filter Apollo
            # answers with people from other companies.
            return EmployeeDirectory(
                provider="apollo",
                error="la empresa no tiene dominio web confirmado",
            )
        clean = [t for t in (titles or []) if (t or "").strip()]
        if not clean:
            return EmployeeDirectory(provider="apollo", error="no hay cargos que buscar")
        body = {
            "page": 1,
            "per_page": min(max(limit, 1), _PER_PAGE),
            "q_organization_domains_list": [domain],
            "person_titles": clean,
            # Apollo also returns similar titles ("Jefe de Sistemas" for
            # "Gerente de tecnología"), which is what filling a role needs.
            "include_similar_titles": True,
        }
        try:
            resp = httpx.post(
                f"{self._base}/mixed_people/api_search",
                headers=self._headers(),
                json=body,
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning("Apollo title search failed for %s: %s", domain, exc)
            return EmployeeDirectory(provider="apollo", error=str(exc))
        people = data.get("people") or []
        employees = [self._to_employee(p) for p in people][:limit]
        total = int((data.get("pagination") or {}).get("total_entries", len(employees)) or 0)
        return EmployeeDirectory(employees=employees, total=total, provider="apollo")

    # --- deep per-person match (job history, socials, verified email) -----
    def match_person(
        self,
        *,
        name: str,
        linkedin_url: str | None = None,
        company: str | None = None,
        person_id: str | None = None,
    ) -> EmployeeRecord | None:
        body: dict = {"reveal_personal_emails": True}
        # The Apollo person id (from the roster search) gives a precise match;
        # name/linkedin/company are the weaker fallbacks.
        if person_id:
            body["id"] = person_id
        if name:
            body["name"] = name
            parts = name.split()
            if len(parts) >= 2:
                body["first_name"], body["last_name"] = parts[0], parts[-1]
        if linkedin_url:
            body["linkedin_url"] = linkedin_url
        if company:
            body["organization_name"] = company
        try:
            resp = httpx.post(
                f"{self._base}/people/match",
                headers=self._headers(),
                json=body,
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            logger.warning("Apollo people/match failed for %s: %s", name, exc)
            return None
        person = data.get("person") or {}
        if not person:
            return None
        rec = self._to_employee(person)
        # The match endpoint reveals contact info the search hides.
        phones = person.get("phone_numbers") or []
        if phones and isinstance(phones[0], dict):
            rec.phone = phones[0].get("sanitized_number") or phones[0].get("raw_number")
        return rec

    @staticmethod
    def _to_employee(p: dict) -> EmployeeRecord:
        location = ", ".join(
            x for x in (p.get("city"), p.get("state"), p.get("country")) if x
        )
        departments = p.get("departments") or []
        # Locked results may omit `name` but still carry the split fields.
        name = p.get("name") or " ".join(
            x for x in (p.get("first_name"), p.get("last_name")) if x
        )
        history = []
        for h in p.get("employment_history") or []:
            if not isinstance(h, dict):
                continue
            history.append(
                {
                    "company": h.get("organization_name"),
                    "title": h.get("title"),
                    "start": h.get("start_date"),
                    "end": h.get("end_date"),
                    "current": bool(h.get("current")),
                }
            )
        return EmployeeRecord(
            name=name or "(sin nombre)",
            title=p.get("title"),
            seniority=p.get("seniority"),
            department=departments[0] if departments else None,
            location=location or None,
            email=p.get("email"),  # usually locked on search
            linkedin_url=p.get("linkedin_url"),
            photo_url=p.get("photo_url"),
            headline=p.get("headline"),
            functions=[f for f in (p.get("functions") or []) if isinstance(f, str)],
            employment_history=history[:8],
            twitter_url=p.get("twitter_url"),
            github_url=p.get("github_url"),
            email_status=p.get("email_status"),
            source="apollo",
            raw={"id": p.get("id")},
        )
