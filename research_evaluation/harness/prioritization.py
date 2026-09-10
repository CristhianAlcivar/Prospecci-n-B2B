"""Priorización comercial S = 100 × (w1·ICP + w2·INT + w3·MAD + w4·EVI + w5·REC).

ESTADO EN EL PROTOTIPO (auditado): el sistema ya tiene un modelo de puntuación
explicable (`AccountScoringPolicy`), pero con CUATRO dimensiones —perfil ICP 40,
tamaño 20, señales 30, tecnología 10— y no con las cinco del artículo. Faltaban
MAD (madurez digital), EVI (calidad de evidencia) y REC (actualidad). Este
módulo implementa las cinco de forma parametrizable SIN tocar la política del
prototipo, que sigue en producción.

PESOS: PROVISIONALES. No han sido validados por especialistas. Se declaran en
`config.py` y pueden sustituirse sin cambiar el código. Suman 1.0.

Las cinco dimensiones se derivan de datos reales de la base, con una regla
explícita y determinista cada una:

  ICP  ajuste al perfil de cliente ideal — se reutiliza la componente ICP de la
       política real del prototipo, normalizada a 0-1, más el cumplimiento del
       umbral de tamaño del ICP (50 empleados).
  INT  señales de intención — un CCaaS de la competencia es una señal
       tecnográfica de gasto activo y desplazable; se combina con el
       `signal_score` registrado cuando existe.
  MAD  madurez digital — presencia de plataforma CX y de stack tecnológico
       detectado en el sitio.
  EVI  calidad de evidencia — cuánta evidencia verificable respalda la ficha
       (registro oficial con RUC y cifras, evidencia web con URL, investigación).
  REC  actualidad de los datos — antigüedad de la investigación y del último
       balance, con decaimiento lineal.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from dataclasses import dataclass, field
from datetime import date

from .config import CONFIG, DIR_METRICS, DIR_QUERIES, engine
from app.domain.services.account_scoring import AccountScoringPolicy  # noqa: E402

OUT_CSV = DIR_METRICS / "prioritization_metrics.csv"
OUT_SCORES = DIR_METRICS / "prioritization_scores.csv"

# Fecha de corte del experimento (para REC). Se fija explícitamente para que el
# cálculo sea reproducible en cualquier momento posterior.
FECHA_CORTE = date(2026, 8, 11)

BANDS = ("A+", "A", "B", "C")


@dataclass
class Dimensions:
    ICP: float = 0.0
    INT: float = 0.0
    MAD: float = 0.0
    EVI: float = 0.0
    REC: float = 0.0

    def as_dict(self) -> dict:
        return {k: round(v, 4) for k, v in self.__dict__.items()}


@dataclass
class PriorityResult:
    entidad: str
    S: float
    banda: str
    dimensiones: Dimensions
    aportes: dict = field(default_factory=dict)


def band_of(S: float) -> str:
    """Mismos umbrales que la política real del prototipo (85 / 70 / 50)."""
    if S >= 85:
        return "A+"
    if S >= 70:
        return "A"
    if S >= 50:
        return "B"
    return "C"


# --- dimensiones ----------------------------------------------------------
_policy = AccountScoringPolicy()


def dim_icp(industry: str | None, activity: str | None, employees: int | None) -> float:
    """0-1. Reutiliza la componente ICP real del prototipo (máx. 40) y añade el
    umbral de tamaño del ICP (50 empleados), que es criterio explícito del ICP."""
    pts = _policy._icp_points(industry, activity)  # 40 | 16 | 12
    sector = pts / 40.0
    if employees is None:
        tam = 0.5           # desconocido: neutro, no se penaliza de más
    elif employees >= 200:
        tam = 1.0           # tamaño ideal declarado en el ICP
    elif employees >= 50:
        tam = 0.75          # cumple el mínimo
    else:
        tam = 0.15          # por debajo del mínimo: descalificador de tamaño
    return round(0.6 * sector + 0.4 * tam, 4)


def dim_int(tech_category: str, signal_score: int | None, fit_score: int | None) -> float:
    """0-1. Señales de intención observables hoy en el prototipo."""
    base = {"competitor": 0.85, "none": 0.35, "target": 0.25,
            "error": 0.30, "unknown": 0.30}.get(tech_category, 0.30)
    if signal_score:
        base = max(base, min(1.0, signal_score / 100.0))
    if fit_score is not None:
        base = max(0.0, min(1.0, base + (fit_score - 50) / 250.0))
    return round(base, 4)


def dim_mad(technologies: list | None, tech_category: str, has_site: bool) -> float:
    """0-1. Madurez digital observable: plataforma CX y presencia web."""
    techs = technologies or []
    if tech_category in ("competitor", "target"):
        base = 0.85            # opera una plataforma CX en la nube
    elif tech_category == "none":
        base = 0.40            # sitio analizable pero sin CCaaS
    else:
        base = 0.30            # no se pudo analizar
    base += min(0.10, 0.02 * len(techs))
    if not has_site:
        base -= 0.15           # sin dominio propio conocido
    return round(max(0.0, min(1.0, base)), 4)


def dim_evi(
    tiene_registro: bool, tiene_cifras: bool, n_urls: int,
    tiene_investigacion: bool, tech_ok: bool,
) -> float:
    """0-1. Cuánta evidencia verificable respalda la ficha."""
    score = 0.0
    if tiene_registro:
        score += 0.30         # RUC + CIIU + estado legal oficiales
    if tiene_cifras:
        score += 0.20         # cifras financieras del registro
    if tiene_investigacion:
        score += 0.20
    if tech_ok:
        score += 0.10         # la detección de tecnología se pudo ejecutar
    score += min(0.20, 0.05 * n_urls)  # evidencia web con URL trazable
    return round(min(1.0, score), 4)


def dim_rec(researched_at: date | None, last_balance_year: int | None) -> float:
    """0-1. Actualidad, con decaimiento lineal desde la fecha de corte."""
    partes = []
    if researched_at is not None:
        dias = (FECHA_CORTE - researched_at).days
        partes.append(max(0.0, 1.0 - dias / 180.0))   # 6 meses hasta 0
    if last_balance_year is not None:
        anios = FECHA_CORTE.year - last_balance_year
        partes.append(max(0.0, 1.0 - anios / 3.0))    # 3 años hasta 0
    if not partes:
        return 0.0
    return round(sum(partes) / len(partes), 4)


def score(dims: Dimensions, weights: dict | None = None) -> PriorityResult:
    w = weights or CONFIG.prioritization_weights
    total_w = sum(w.values())
    if abs(total_w - 1.0) > 1e-9:
        raise ValueError(f"los pesos deben sumar 1.0, suman {total_w}")
    aportes = {k: round(100 * w[k] * getattr(dims, k), 2) for k in w}
    S = round(sum(aportes.values()), 2)
    return PriorityResult("", S, band_of(S), dims, aportes)


# --- construcción de la tabla de empresas ---------------------------------
def company_features() -> dict[str, dict]:
    """Rasgos reales de cada empresa del corpus, desde la base del prototipo."""
    from sqlalchemy import text

    feats: dict[str, dict] = {}
    with engine().connect() as conn:
        for row in conn.execute(text("""
            SELECT name, domain, industry, employee_count, size, tech_category,
                   technologies, fit_score, signal_score, research_summary,
                   researched_at, research_evidence
            FROM target_companies WHERE research_summary IS NOT NULL
        """)):
            ev = row.research_evidence or []
            urls = len({e.get("url") for e in ev if isinstance(e, dict) and e.get("url")})
            feats[row.name.strip().upper()] = {
                "name": row.name,
                "industry": row.industry,
                "activity": row.industry,
                "employees": row.employee_count,
                "tech_category": row.tech_category or "unknown",
                "technologies": row.technologies or [],
                "fit_score": row.fit_score,
                "signal_score": row.signal_score,
                "has_site": bool(row.domain),
                "tiene_registro": False,
                "tiene_cifras": False,
                "n_urls": urls,
                "tiene_investigacion": bool(row.research_summary),
                "tech_ok": (row.tech_category or "") not in ("error", "", "unknown"),
                "researched_at": row.researched_at.date() if row.researched_at else None,
                "last_balance_year": None,
            }

        # Fusionar con el registro oficial para las empresas del corpus.
        manifest = json.loads((DIR_QUERIES / "corpus_manifest.json").read_text("utf-8"))
        rucs = [d["source"].split("RUC ")[-1].strip()
                for d in manifest if d["doc_id"].startswith("DIN-R-")]
        for row in conn.execute(text("""
            SELECT name, ruc, activity, ciiu_code, employees, revenue,
                   last_balance_year, legal_status
            FROM ec_companies WHERE ruc = ANY(:rucs)
        """), {"rucs": rucs}):
            key = row.name.strip().upper()
            base = feats.get(key, {})
            feats[key] = {
                **{
                    "name": row.name, "industry": row.activity, "activity": row.activity,
                    "employees": row.employees, "tech_category": "unknown",
                    "technologies": [], "fit_score": None, "signal_score": None,
                    "has_site": False, "n_urls": 0, "tiene_investigacion": False,
                    "tech_ok": False, "researched_at": None,
                },
                **base,
                "tiene_registro": True,
                "tiene_cifras": row.revenue is not None,
                "last_balance_year": row.last_balance_year,
                # El registro manda para tamaño y actividad: es la fuente oficial.
                "employees": row.employees or base.get("employees"),
                "activity": row.activity or base.get("activity"),
            }
    return feats


def score_company(f: dict) -> PriorityResult:
    dims = Dimensions(
        ICP=dim_icp(f.get("industry"), f.get("activity"), f.get("employees")),
        INT=dim_int(f.get("tech_category", "unknown"), f.get("signal_score"),
                    f.get("fit_score")),
        MAD=dim_mad(f.get("technologies"), f.get("tech_category", "unknown"),
                    f.get("has_site", False)),
        EVI=dim_evi(f.get("tiene_registro", False), f.get("tiene_cifras", False),
                    f.get("n_urls", 0), f.get("tiene_investigacion", False),
                    f.get("tech_ok", False)),
        REC=dim_rec(f.get("researched_at"), f.get("last_balance_year")),
    )
    res = score(dims)
    res.entidad = f["name"]
    return res


def main() -> int:
    feats = company_features()
    results = {k: score_company(v) for k, v in feats.items()}
    with OUT_SCORES.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["entidad", "ICP", "INT", "MAD", "EVI", "REC", "S", "banda",
                    "aporte_ICP", "aporte_INT", "aporte_MAD", "aporte_EVI", "aporte_REC",
                    "pesos", "estado_pesos"])
        for r in sorted(results.values(), key=lambda x: -x.S):
            d = r.dimensiones
            w.writerow([r.entidad, d.ICP, d.INT, d.MAD, d.EVI, d.REC, r.S, r.banda,
                        r.aportes["ICP"], r.aportes["INT"], r.aportes["MAD"],
                        r.aportes["EVI"], r.aportes["REC"],
                        json.dumps(CONFIG.prioritization_weights),
                        CONFIG.prioritization_weights_status])
    print(f"Puntuaciones S de {len(results)} empresas en {OUT_SCORES}")
    print(f"Pesos usados ({CONFIG.prioritization_weights_status}): "
          f"{CONFIG.prioritization_weights}")
    for r in sorted(results.values(), key=lambda x: -x.S)[:10]:
        d = r.dimensiones
        print(f"  {r.S:6.2f} {r.banda:2s}  ICP={d.ICP:.2f} INT={d.INT:.2f} "
              f"MAD={d.MAD:.2f} EVI={d.EVI:.2f} REC={d.REC:.2f}  {r.entidad[:44]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
