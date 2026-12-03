from __future__ import annotations

import re

from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.ec_company import EcCompany
from ...domain.repositories.ec_company_repository import (
    DEFAULT_PRODUCT_KEY,
    HIGH_FIT_SCORE,
    EcCompanyFilter,
    EcCompanyInsight,
    EcCompanyRepository,
    StoredProductScore,
)
from ..database.models import EcCompanyModel, EcCompanyScoreModel
from .mappers import ec_company_to_entity, ec_company_to_model

_ORDER_COLUMNS = {
    "revenue": EcCompanyModel.revenue,
    "employees": EcCompanyModel.employees,
    "net_profit": EcCompanyModel.net_profit,
    "assets": EcCompanyModel.assets,
    "name": EcCompanyModel.name,
    # Precomputed fit column: lets the DB rank by fit before the LIMIT cut
    # (ordering by revenue first hid high-fit / mid-revenue companies).
    "genesys_score": EcCompanyModel.genesys_score,
    # Puntuación precalculada del producto activo (join en _apply).
    "priority": EcCompanyScoreModel.priority,
}


# Accented vowels in a search token (see _apply).
_ACCENTED = re.compile("[áéíóúüÁÉÍÓÚÜ]")


class SqlEcCompanyRepository(EcCompanyRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get_by_ruc(self, ruc: str, country: str | None = None) -> EcCompany | None:
        with self._sf() as s:
            stmt = select(EcCompanyModel).where(EcCompanyModel.ruc == ruc.strip())
            if country:
                stmt = stmt.where(EcCompanyModel.country == country.strip().upper())
            row = s.scalars(stmt).first()
            return ec_company_to_entity(row) if row else None

    def scores_for(
        self, keys: list[tuple[str, str]]
    ) -> dict[tuple[str, str], list[StoredProductScore]]:
        out: dict[tuple[str, str], list[StoredProductScore]] = {}
        if not keys:
            return out
        wanted = set(keys)
        rucs = sorted({r for _, r in keys})
        with self._sf() as s:
            rows = s.scalars(
                select(EcCompanyScoreModel).where(EcCompanyScoreModel.ruc.in_(rucs))
            ).all()
        for r in rows:
            if (r.country, r.ruc) not in wanted:
                continue
            out.setdefault((r.country, r.ruc), []).append(
                StoredProductScore(
                    product_key=r.product_key, affinity=r.affinity,
                    economic_capacity=r.economic_capacity, contactability=r.contactability,
                    data_quality=r.data_quality, priority=r.priority, tier=r.tier,
                    confidence=r.confidence, model_version=r.model_version,
                )
            )
        return out

    @staticmethod
    def _score_product(flt: EcCompanyFilter) -> str:
        return flt.product_key or DEFAULT_PRODUCT_KEY

    def _needs_scores(self, flt: EcCompanyFilter) -> bool:
        return bool(flt.product_key or flt.min_tier or flt.safe_order_by == "priority")

    def _join_scores(self, stmt, flt: EcCompanyFilter):
        """LEFT JOIN a la puntuación del producto activo (1:1 por la PK), así
        que las empresas aún sin puntuar siguen apareciendo (con nulos)."""
        return stmt.select_from(EcCompanyModel).outerjoin(
            EcCompanyScoreModel,
            and_(
                EcCompanyScoreModel.country == EcCompanyModel.country,
                EcCompanyScoreModel.ruc == EcCompanyModel.ruc,
                EcCompanyScoreModel.product_key == self._score_product(flt),
            ),
        )

    def _apply(self, stmt, flt: EcCompanyFilter, *, join_scores: bool = False):
        if join_scores or self._needs_scores(flt):
            stmt = self._join_scores(stmt, flt)
        if flt.countries:
            stmt = stmt.where(
                EcCompanyModel.country.in_([c.strip().upper() for c in flt.countries])
            )
        if flt.min_tier == "alta":
            stmt = stmt.where(EcCompanyScoreModel.tier == "alta")
        elif flt.min_tier == "media":
            stmt = stmt.where(EcCompanyScoreModel.tier.in_(("alta", "media")))
        if flt.q:
            q = flt.q.strip()
            if q.isdigit():
                stmt = stmt.where(EcCompanyModel.ruc.like(f"%{q}%"))
            else:
                # Match every significant word against name OR activity, so
                # multi-word Spanish queries tolerate plural/word-order
                # ("centros de llamadas" matches "CENTROS DE LLAMADAS").
                for tok in (t for t in q.lower().split() if len(t) >= 3):
                    # Accented letters become the single-char wildcard: the
                    # registry writes "CAMARÓN" but also "CAMARONES" (the
                    # plural drops the accent), and SQLite's lower() does
                    # not fold "Ó" at all — "camar_n" matches all three.
                    like = f"%{_ACCENTED.sub('_', tok)}%"
                    stmt = stmt.where(
                        func.lower(EcCompanyModel.name).like(like)
                        | func.lower(func.coalesce(EcCompanyModel.activity, "")).like(like)
                    )
        if flt.province:
            stmt = stmt.where(
                func.lower(EcCompanyModel.province).like(f"%{flt.province.strip().lower()}%")
            )
        if flt.ciiu:
            stmt = stmt.where(EcCompanyModel.ciiu_code.like(f"{flt.ciiu.strip()}%"))
        if flt.ciiu_prefixes:
            stmt = stmt.where(
                or_(*(EcCompanyModel.ciiu_code.like(f"{p}%") for p in flt.ciiu_prefixes))
            )
        if flt.activity:
            stmt = stmt.where(
                func.lower(func.coalesce(EcCompanyModel.activity, "")).like(
                    f"%{flt.activity.strip().lower()}%"
                )
            )
        if flt.company_type:
            stmt = stmt.where(
                func.lower(EcCompanyModel.company_type).like(
                    f"%{flt.company_type.strip().lower()}%"
                )
            )
        if flt.min_revenue is not None:
            stmt = stmt.where(EcCompanyModel.revenue >= flt.min_revenue)
        if flt.max_revenue is not None:
            stmt = stmt.where(EcCompanyModel.revenue <= flt.max_revenue)
        if flt.min_employees is not None:
            stmt = stmt.where(EcCompanyModel.employees >= flt.min_employees)
        if flt.max_employees is not None:
            stmt = stmt.where(EcCompanyModel.employees <= flt.max_employees)
        if flt.has_financials is True:
            stmt = stmt.where(EcCompanyModel.revenue.isnot(None))
        elif flt.has_financials is False:
            stmt = stmt.where(EcCompanyModel.revenue.is_(None))
        if flt.legal_status:
            # Exact (case-insensitive) match: "ACTIVA" must not also catch
            # dissolution states whose label merely contains the word.
            stmt = stmt.where(
                func.lower(EcCompanyModel.legal_status)
                == flt.legal_status.strip().lower()
            )
        if flt.exclude_defunct:
            # Exclude only the KNOWN-dead statuses (disolución/liquidación/
            # cancelación/inactiva). legal_status IS NULL must PASS: the
            # ~112k catalogue companies the directory does not cover have an
            # unknown situation, not a dead one — legal_status="ACTIVA"
            # (exact equality) silently erased all of them, because NULL
            # never equals anything.
            stmt = stmt.where(
                EcCompanyModel.legal_status.is_(None)
                | (func.lower(EcCompanyModel.legal_status) == "activa")
            )
        if flt.has_phone is True:
            # Only E.164 numbers ("+593…") count as "has a phone": the
            # directory also carries raw legacy 6-7 digit values without an
            # area code ("452482" is shared by 163 companies) which are not
            # dialable — the "con teléfono" chip must not promise them.
            # (This also weeds out NULLs and empty strings for free.)
            stmt = stmt.where(EcCompanyModel.phone.like("+%"))
        elif flt.has_phone is False:
            # Complement of the above: no phone at all (NULL/empty) OR a raw
            # legacy value that cannot be dialed.
            stmt = stmt.where(
                EcCompanyModel.phone.is_(None)
                | EcCompanyModel.phone.notlike("+%")
            )
        if flt.city:
            # lower()+LIKE instead of ILIKE so the same code works on the
            # SQLite test DB and on Postgres.
            stmt = stmt.where(
                func.lower(func.coalesce(EcCompanyModel.city, "")).like(
                    f"%{flt.city.strip().lower()}%"
                )
            )
        if flt.exclude_rucs:
            stmt = stmt.where(EcCompanyModel.ruc.notin_(list(flt.exclude_rucs)))
        for pattern in flt.exclude_name_patterns:
            stmt = stmt.where(
                func.lower(func.coalesce(EcCompanyModel.name, "")).notlike(pattern)
            )
        return stmt

    def list(self, flt: EcCompanyFilter) -> list[EcCompany]:
        with self._sf() as s:
            stmt = self._apply(select(EcCompanyModel), flt)
            col = _ORDER_COLUMNS[flt.safe_order_by]
            order = col.desc().nullslast() if flt.descending else col.asc().nullsfirst()
            # Desempate por ventas antes que por nombre: si la columna de orden
            # viene vacía (p. ej. ec_company_scores sin calcular), el orden
            # alfabético subía primero los cascarones sin datos ("001 RCBM…").
            tiebreak = (
                [EcCompanyModel.revenue.desc().nullslast()]
                if flt.safe_order_by not in ("revenue", "name")
                else []
            )
            stmt = stmt.order_by(order, *tiebreak, EcCompanyModel.name, EcCompanyModel.id).limit(flt.limit).offset(flt.offset)
            return [ec_company_to_entity(r) for r in s.scalars(stmt).all()]

    def count(self, flt: EcCompanyFilter) -> int:
        with self._sf() as s:
            stmt = self._apply(select(EcCompanyModel.id), flt)
            return int(s.scalar(select(func.count()).select_from(stmt.subquery())) or 0)

    def insight(self, flt: EcCompanyFilter, *, top: int = 6) -> EcCompanyInsight:
        """Panorama del conjunto filtrado COMPLETO (limit/offset no se aplican:
        _apply solo pone WHERE, la paginación vive en ``list``).

        Son 3 consultas sobre el mismo subquery — una de totales y dos
        agrupaciones — en vez de traer miles de filas a Python.
        """
        sub = self._apply(
            select(
                EcCompanyModel.province.label("province"),
                EcCompanyModel.activity.label("activity"),
                EcCompanyModel.phone.label("phone"),
                EcCompanyModel.revenue.label("revenue"),
                EcCompanyModel.employees.label("employees"),
                EcCompanyModel.genesys_score.label("genesys_score"),
                EcCompanyModel.country.label("country"),
                EcCompanyScoreModel.tier.label("tier"),
            ),
            flt,
            join_scores=True,
        ).subquery()
        with self._sf() as s:
            totals = s.execute(
                select(
                    func.count(),
                    # Mismo criterio que has_phone=True: solo E.164 es marcable.
                    # SUM(CASE…) y no COUNT(…) FILTER: el FILTER de SQL exige
                    # SQLite >= 3.30 y estos tests corren sobre SQLite.
                    func.sum(case((sub.c.phone.like("+%"), 1), else_=0)),
                    func.count(sub.c.revenue),
                    func.sum(
                        case((sub.c.genesys_score >= HIGH_FIT_SCORE, 1), else_=0)
                    ),
                    func.sum(sub.c.revenue),
                    func.sum(sub.c.employees),
                    func.count(sub.c.employees),
                ).select_from(sub)
            ).one()
            by_province = s.execute(
                select(sub.c.province, func.count().label("n"))
                .where(sub.c.province.isnot(None))
                .group_by(sub.c.province)
                .order_by(func.count().desc())
                .limit(top)
            ).all()
            by_activity = s.execute(
                select(sub.c.activity, func.count().label("n"))
                .where(sub.c.activity.isnot(None))
                .group_by(sub.c.activity)
                .order_by(func.count().desc())
                .limit(top)
            ).all()
            by_country = s.execute(
                select(sub.c.country, func.count().label("n"))
                .group_by(sub.c.country)
                .order_by(func.count().desc(), sub.c.country)
            ).all()
            high_affinity = s.scalar(
                select(func.count()).select_from(sub).where(sub.c.tier == "alta")
            )
        return EcCompanyInsight(
            total=int(totals[0] or 0),
            with_phone=int(totals[1] or 0),
            with_financials=int(totals[2] or 0),
            high_fit=int(totals[3] or 0),
            revenue_total=float(totals[4]) if totals[4] is not None else None,
            employees_total=int(totals[5]) if totals[5] is not None else None,
            with_employees=int(totals[6] or 0),
            by_province=[(str(r[0]), int(r[1])) for r in by_province],
            by_activity=[(str(r[0]), int(r[1])) for r in by_activity],
            by_country=[(str(r[0]), int(r[1])) for r in by_country],
            high_affinity=int(high_affinity or 0),
        )

    def stats(self) -> dict:
        with self._sf() as s:
            total = s.scalar(select(func.count()).select_from(EcCompanyModel)) or 0
            with_fin = (
                s.scalar(
                    select(func.count())
                    .select_from(EcCompanyModel)
                    .where(EcCompanyModel.revenue.isnot(None))
                )
                or 0
            )
            latest_year = s.scalar(select(func.max(EcCompanyModel.fiscal_year)))
        return {"total": int(total), "with_financials": int(with_fin), "latest_year": latest_year}

    def clear(self) -> int:
        with self._sf() as s:
            s.execute(delete(EcCompanyScoreModel))  # las puntuaciones dependen del catálogo
            removed = s.execute(delete(EcCompanyModel)).rowcount or 0
            s.commit()
        return int(removed)

    def add_many(self, companies: list[EcCompany]) -> int:
        if not companies:
            return 0
        with self._sf() as s:
            s.add_all([ec_company_to_model(c) for c in companies])
            s.commit()
        return len(companies)
