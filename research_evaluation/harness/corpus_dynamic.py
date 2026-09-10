"""Corpus de CONOCIMIENTO DINÁMICO.

Se genera SOLO con datos que ya existen en la base del prototipo. No se inventa
ninguna empresa, cifra, cargo ni fuente:

  * `target_companies` — las 15 cuentas con investigación real del
    CompanyResearchAgent (resumen, razón de encaje, enfoque sugerido, fit_score,
    tecnología detectada) y sus fichas de evidencia web con URL.
  * `ec_companies` — datos abiertos oficiales de la Superintendencia de
    Compañías del Ecuador (RUC, CIIU, provincia, empleados, ingresos, utilidad,
    representante legal, estado legal, año del último balance).

Los datos de SuperCías son públicos y oficiales, lo que permite verificar las
respuestas del sistema contra una referencia comprobable.
"""
from __future__ import annotations

from sqlalchemy import text

from .config import engine
from .corpus_stable import CorpusDoc

# Empresas del registro seleccionadas para el corpus dinámico.
# Criterio (documentado, no arbitrario): sectores del ICP (call center/BPO,
# banca-seguros, telecomunicaciones, salud, retail, logística) con 100+
# empleados y representante legal declarado, MÁS un pequeño grupo de control
# fuera del ICP para poder medir la descalificación correcta.
_ICP_CIIU_PREFIXES = (
    "N8220", "N8291",           # call centers, cobranzas
    "K641", "K649", "K651", "K6512",  # banca, financieras, seguros, prepagada
    "J61",                       # telecomunicaciones
    "Q86",                       # salud
    "H53",                       # correo y courier
    "G47",                       # retail
)
_CONTROL_CIIU_PREFIXES = ("A01", "C10", "A032", "N8010")  # fuera del ICP


def _fmt_money(v: float | None) -> str:
    if v is None:
        return "no declarado"
    return f"USD {v:,.2f}".replace(",", "@").replace(".", ",").replace("@", ".")


def _fmt_int(v: int | None) -> str:
    return "no declarado" if v is None else f"{v:,}".replace(",", ".")


def _registry_doc(row, idx: int, grupo: str) -> CorpusDoc:
    lines = [
        f"FICHA DE REGISTRO MERCANTIL — {row.name}",
        "Fuente: Superintendencia de Compañías, Valores y Seguros del Ecuador "
        "(datos abiertos oficiales).",
        "",
        f"Razón social: {row.name}",
        f"RUC: {row.ruc}",
    ]
    if row.company_type:
        lines.append(f"Tipo de compañía: {row.company_type}")
    if row.ciiu_code:
        lines.append(f"Código CIIU: {row.ciiu_code}")
    if row.activity:
        lines.append(f"Actividad económica principal: {row.activity}")
    if row.province:
        lines.append(f"Provincia: {row.province}")
    if row.city:
        lines.append(f"Ciudad: {row.city}")
    if row.legal_status:
        lines.append(f"Estado legal: {row.legal_status}")
    if row.incorporation_date:
        lines.append(f"Fecha de constitución: {row.incorporation_date}")
    lines.append(f"Número de empleados declarado: {_fmt_int(row.employees)}")
    if row.last_balance_year:
        lines.append(f"Año del último balance presentado: {row.last_balance_year}")
    if row.fiscal_year:
        lines.append(f"Ejercicio fiscal de las cifras: {row.fiscal_year}")
    lines.append(f"Ingresos / ventas: {_fmt_money(row.revenue)}")
    if row.total_income is not None:
        lines.append(f"Ingresos totales: {_fmt_money(row.total_income)}")
    if row.assets is not None:
        lines.append(f"Activos: {_fmt_money(row.assets)}")
    if row.equity is not None:
        lines.append(f"Patrimonio: {_fmt_money(row.equity)}")
    if row.net_profit is not None:
        lines.append(f"Utilidad neta: {_fmt_money(row.net_profit)}")
    if row.subscribed_capital is not None:
        lines.append(f"Capital suscrito: {_fmt_money(row.subscribed_capital)}")
    if row.legal_rep_name:
        titulo = row.legal_rep_title or "Representante legal"
        lines.append(f"Representante legal: {row.legal_rep_name} — cargo: {titulo}")
    if row.phone:
        lines.append(f"Teléfono registrado: {row.phone}")
    lines.append("")
    lines.append(
        f"Grupo en el corpus experimental: {grupo}. "
        "Esta ficha proviene del registro oficial y es información dinámica: "
        "cambia con cada actualización de balances y del directorio de compañías."
    )
    return CorpusDoc(
        doc_id=f"DIN-R-{idx:02d}",
        title=f"Registro SuperCías — {row.name}",
        doc_type="company",
        knowledge_class="dinamico",
        source=f"ec_companies (SuperCías) · RUC {row.ruc}",
        content="\n".join(lines),
    )


def _account_doc(row, idx: int) -> CorpusDoc:
    lines = [
        f"FICHA DE CUENTA INVESTIGADA — {row.name}",
        "Fuente: investigación automática del CompanyResearchAgent del prototipo "
        "sobre el sitio web público de la empresa y resultados de búsqueda accesibles.",
        "",
        f"Empresa: {row.name}",
    ]
    if row.domain:
        lines.append(f"Dominio: {row.domain}")
    if row.industry:
        lines.append(f"Industria: {row.industry}")
    if row.employee_count:
        lines.append(f"Empleados: {_fmt_int(row.employee_count)}")
    elif row.size:
        lines.append(f"Tamaño declarado: {row.size}")
    if row.researched_at:
        lines.append(f"Fecha de la investigación: {row.researched_at.date().isoformat()}")
    lines.append("")
    if row.research_summary:
        lines.append(f"Qué hace la empresa: {row.research_summary}")
    if row.fit_reason:
        lines.append(f"Razón de encaje con el ICP: {row.fit_reason}")
    if row.fit_score is not None:
        lines.append(f"Puntuación de encaje (fit_score) asignada: {row.fit_score} sobre 100")
    if row.suggested_approach:
        lines.append(f"Enfoque de acercamiento sugerido: {row.suggested_approach}")
    lines.append("")
    lines.append("TECNOLOGÍA DE CONTACT CENTER DETECTADA")
    lines.append(f"Categoría tecnológica: {row.tech_category}")
    if row.tech_verdict:
        lines.append(f"Veredicto: {row.tech_verdict}")
    techs = row.technologies or []
    if techs:
        lines.append(f"Tecnologías detectadas en el sitio: {', '.join(techs)}")
    else:
        lines.append("Tecnologías detectadas en el sitio: ninguna.")
    lines.append("")
    lines.append("ESTADO EN EL PIPELINE COMERCIAL")
    lines.append(f"Puntuación de calificación: {row.qualification_score} sobre 100")
    lines.append(f"Estado: {row.status}")
    if row.signals_summary:
        lines.append(f"Resumen de señales: {row.signals_summary}")
    if row.signal_score is not None:
        lines.append(f"Puntuación de señales: {row.signal_score}")
    contacts = row.key_contacts or []
    named = [c for c in contacts if c.get("name")]
    if named:
        lines.append("")
        lines.append("CONTACTOS IDENTIFICADOS")
        for c in named[:6]:
            title = c.get("title") or "cargo no identificado"
            lines.append(f"- {c['name']} — {title}")
    return CorpusDoc(
        doc_id=f"DIN-C-{idx:02d}",
        title=f"Cuenta investigada — {row.name}",
        doc_type="company",
        knowledge_class="dinamico",
        source=f"target_companies · {row.domain or row.name}",
        content="\n".join(lines),
    )


def _evidence_doc(row, idx: int) -> CorpusDoc | None:
    items = row.research_evidence or []
    if not isinstance(items, list) or not items:
        return None
    lines = [
        f"EVIDENCIA WEB RECOLECTADA — {row.name}",
        "Fuente: páginas públicas leídas por el prototipo durante la investigación "
        "de la cuenta. Cada fragmento conserva su URL de origen.",
        "",
    ]
    seen = set()
    n = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        url = (it.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        n += 1
        lines.append(f"[{n}] {it.get('title') or 'Sin título'}")
        lines.append(f"    URL: {url}")
        lines.append(f"    Origen: {it.get('source') or 'desconocido'}")
        snippet = (it.get("snippet") or "").strip()
        if snippet:
            lines.append(f"    Extracto: {snippet[:600]}")
        lines.append("")
    if n == 0:
        return None
    return CorpusDoc(
        doc_id=f"DIN-E-{idx:02d}",
        title=f"Evidencia web — {row.name}",
        doc_type="other",
        knowledge_class="dinamico",
        source=f"target_companies.research_evidence · {row.domain or row.name}",
        content="\n".join(lines).strip(),
    )


def build_dynamic_docs(registry_icp: int = 22, registry_control: int = 4) -> list[CorpusDoc]:
    docs: list[CorpusDoc] = []
    eng = engine()

    with eng.connect() as conn:
        # --- cuentas investigadas (todas las que tienen investigación real) ---
        accounts = conn.execute(text("""
            SELECT name, domain, industry, size, employee_count, research_summary,
                   fit_reason, suggested_approach, fit_score, researched_at,
                   tech_category, tech_verdict, technologies, qualification_score,
                   status, signals_summary, signal_score, key_contacts, research_evidence
            FROM target_companies
            WHERE research_summary IS NOT NULL
            ORDER BY researched_at DESC
        """)).all()
        for i, row in enumerate(accounts, start=1):
            docs.append(_account_doc(row, i))

        ev = 0
        for row in accounts:
            doc = _evidence_doc(row, ev + 1)
            if doc is not None:
                ev += 1
                docs.append(doc)

        # --- registro mercantil: sectores del ICP ---
        icp_like = " OR ".join(f"ciiu_code LIKE '{p}%'" for p in _ICP_CIIU_PREFIXES)
        rows = conn.execute(text(f"""
            SELECT name, ruc, company_type, ciiu_code, activity, province, city,
                   legal_status, incorporation_date, employees, last_balance_year,
                   fiscal_year, revenue, total_income, assets, equity, net_profit,
                   subscribed_capital, legal_rep_name, legal_rep_title, phone
            FROM ec_companies
            WHERE employees >= 100 AND legal_rep_name IS NOT NULL
              AND legal_status = 'ACTIVA' AND revenue IS NOT NULL
              AND ({icp_like})
            ORDER BY employees DESC
            LIMIT :n
        """), {"n": registry_icp}).all()
        idx = 0
        for row in rows:
            idx += 1
            docs.append(_registry_doc(row, idx, "sector del ICP"))

        # --- registro mercantil: control fuera del ICP ---
        ctl_like = " OR ".join(f"ciiu_code LIKE '{p}%'" for p in _CONTROL_CIIU_PREFIXES)
        rows = conn.execute(text(f"""
            SELECT name, ruc, company_type, ciiu_code, activity, province, city,
                   legal_status, incorporation_date, employees, last_balance_year,
                   fiscal_year, revenue, total_income, assets, equity, net_profit,
                   subscribed_capital, legal_rep_name, legal_rep_title, phone
            FROM ec_companies
            WHERE employees >= 500 AND legal_rep_name IS NOT NULL
              AND legal_status = 'ACTIVA' AND revenue IS NOT NULL
              AND ({ctl_like})
            ORDER BY employees DESC
            LIMIT :n
        """), {"n": registry_control}).all()
        for row in rows:
            idx += 1
            docs.append(_registry_doc(row, idx, "control fuera del ICP"))

    return docs
