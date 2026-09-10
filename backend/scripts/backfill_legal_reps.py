# One-off backfill: put the SuperCías legal representative on the roster of
# every prospect that was promoted from the registry BEFORE ProspectEcCompany
# started seeding that row. Without it, companies already in the workspace keep
# an Apollo-only roster (or none at all) until somebody re-prospects them.
#
# The rules — ALL CAPS fixed but token order kept, firms rejected as people,
# the same human not duplicated — are not reimplemented here: the script drives
# ProspectEcCompany._seed_legal_rep, so the backfill and the live flow can never
# disagree.
#
# Idempotent: a second run finds the row already there and reports 0 added.
#
# Run inside the backend container (uses its DATABASE_URL):
#   Get-Content backend\scripts\backfill_legal_reps.py -Raw |
#     docker exec -i prospeccin-b2b-backend-1 python -
# Or locally from backend/ with DATABASE_URL pointing at the published Postgres:
#   .venv\Scripts\python.exe scripts\backfill_legal_reps.py
from collections import Counter

from sqlalchemy import select

from app.infrastructure.database.models import TargetCompanyModel
from app.infrastructure.repositories.mappers import target_company_to_entity


def backfill_legal_reps(session_factory, ec_companies, seed) -> Counter:
    """Seed the registry representative for every company carrying a SuperCías
    RUC. ``seed`` is ProspectEcCompany._seed_legal_rep (company, ec) -> name.

    Kept separate from __main__ so tests can drive it with in-memory repos.
    """
    counts: Counter = Counter()
    with session_factory() as s:
        companies = [
            target_company_to_entity(r)
            for r in s.scalars(select(TargetCompanyModel)).all()
        ]
    for company in companies:
        ruc = ((company.firmographics or {}).get("supercias") or {}).get("ruc")
        if not ruc:
            counts["sin_ruc"] += 1  # not a registry-sourced prospect
            continue
        counts["con_ruc"] += 1
        ec = ec_companies.get_by_ruc(ruc)
        if ec is None:
            counts["ruc_no_encontrado"] += 1
            continue
        if seed(company, ec):
            counts["agregados"] += 1
        else:
            counts["sin_cambio"] += 1
    return counts


if __name__ == "__main__":
    from app.container import Container

    c = Container()
    counts = backfill_legal_reps(
        c.session_factory,
        c.ec_companies_repo,
        c.prospect_ec_company_uc._seed_legal_rep,
    )
    print(
        f"backfill representantes: {counts['con_ruc']} empresas con RUC de SuperCías "
        f"({counts['sin_ruc']} sin RUC, fuera de alcance), "
        f"{counts['agregados']} representantes agregados, "
        f"{counts['sin_cambio']} sin cambio (ya estaban, es una empresa o no hay "
        f"representante en el registro), "
        f"{counts['ruc_no_encontrado']} con RUC que ya no está en el catálogo"
    )
