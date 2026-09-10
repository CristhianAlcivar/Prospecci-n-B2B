# One-off backfill: complete Apollo-censored roster names ("Alfredo") using
# the free signals already stored on the row — the LinkedIn slug and the
# corporate email — via the same strict domain rules the live flows use
# (app/domain/services/person_name_completion.py). Rows whose data came from
# the mock provider are skipped: their emails are invented, and deriving a
# "surname" from them would launder the invention into a real-looking name.
#
# Idempotent by construction: only single-token names are candidates, and a
# completed name has 2+ tokens, so a second run reports 0 changes.
#
# Run inside the backend container (uses its DATABASE_URL):
#   Get-Content backend\scripts\backfill_person_names.py -Raw |
#     docker exec -i prospeccin-b2b-backend-1 python -
# Or locally from backend/ with DATABASE_URL pointing at the published
# Postgres (same env var the other scripts use, e.g. scripts/ingest_supercias.py):
#   .venv\Scripts\python.exe scripts\backfill_person_names.py
from collections import Counter

from sqlalchemy import select

from app.domain.repositories.company_person_repository import CompanyPersonRepository
from app.domain.services.person_name_completion import (
    CONTRADICTION,
    VIA_EMAIL,
    VIA_LINKEDIN,
    derive,
    name_tokens,
)
from app.infrastructure.database.models import CompanyPersonModel
from app.infrastructure.repositories.mappers import company_person_to_entity


def backfill_names(session_factory, people: CompanyPersonRepository) -> Counter:
    """Walk every roster row, derive missing surnames, persist the completed
    ones. Returns the tally the CLI prints. Kept separate from __main__ so
    the tests can drive it against an in-memory SQL repository."""
    counts: Counter = Counter()
    # Read models straight off the table (the repository has no list-all —
    # rosters are per-company by design), but WRITE through the repository so
    # entity→model mapping stays in one place.
    with session_factory() as s:
        rows = [
            company_person_to_entity(r)
            for r in s.scalars(select(CompanyPersonModel)).all()
        ]
    for person in rows:
        if person.source == "mock":
            continue  # invented data — nothing on the row is evidence
        if len(name_tokens(person.name)) != 1:
            continue  # already complete (or blank): never rewrite an identity
        counts["revisadas"] += 1
        outcome = derive(
            person.name, linkedin_url=person.linkedin_url, email=person.email
        )
        if outcome.via == VIA_LINKEDIN:
            counts["via_linkedin"] += 1
        elif outcome.via == VIA_EMAIL:
            counts["via_email"] += 1
        elif outcome.via == CONTRADICTION:
            counts["contradictorias"] += 1
        else:
            counts["sin_senal"] += 1
        if outcome.full_name:
            person.name = outcome.full_name
            people.update(person)
    return counts


if __name__ == "__main__":
    from app.container import Container

    c = Container()
    counts = backfill_names(c.session_factory, c.company_people_repo)
    print(
        f"backfill nombres: {counts['revisadas']} filas de un solo token revisadas, "
        f"{counts['via_linkedin']} completadas via linkedin, "
        f"{counts['via_email']} via email, "
        f"{counts['sin_senal']} sin señal, "
        f"{counts['contradictorias']} contradictorias"
    )
