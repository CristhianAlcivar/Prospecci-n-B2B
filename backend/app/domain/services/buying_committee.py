"""Mapa de decisores: comité de compra y organigrama ESTIMADO de una cuenta.

Ordena a las personas que YA conocemos de la empresa (``CompanyPerson``:
pipeline, SuperCías, Apollo, web, demo) según el papel que juegan en la compra
de UN producto del catálogo. Es determinista y puro: no llama a nadie, no
inventa personas, cargos ni datos de contacto.

Dos salidas:

* **Comité de compra** — cada persona recibe un rol (decisor económico, dueño
  del problema, decisor técnico, influenciador, compras/legal u otro) con el
  motivo y la confianza, más los roles que faltan (huecos) y a quién abrir
  primero.
* **Organigrama estimado** — la dirección arriba y debajo un grupo por área,
  cada uno ordenado por nivel. Ningún proveedor (Apollo incluido) entrega
  líneas de reporte, así que la jerarquía se deduce del cargo y se presenta
  siempre como estimada.

Los cargos del producto salen de ``products.yaml`` (``titles``,
``departments`` y los ``titles`` de sus casos de uso): cambiar a quién se le
vende un producto es editar ese archivo, no este.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Protocol

# --- roles ------------------------------------------------------------------

ECONOMIC = "economic_buyer"
PROBLEM_OWNER = "problem_owner"
TECHNICAL = "technical_buyer"
INFLUENCER = "influencer"
PROCUREMENT = "procurement"
OTHER = "other"

ROLE_ORDER = (PROBLEM_OWNER, ECONOMIC, TECHNICAL, INFLUENCER, PROCUREMENT, OTHER)

ROLE_LABELS = {
    ECONOMIC: "Decisor económico",
    PROBLEM_OWNER: "Dueño del problema",
    TECHNICAL: "Decisor técnico",
    INFLUENCER: "Influenciador",
    PROCUREMENT: "Compras / legal",
    OTHER: "Otros",
}

# Qué le importa a cada rol: el ángulo con el que se le escribe.
ROLE_ANGLES = {
    ECONOMIC: "retorno de la inversión, riesgo y prioridad estratégica; mensajes cortos y de negocio",
    PROBLEM_OWNER: "el dolor operativo del día a día de su área y cómo medir la mejora",
    TECHNICAL: "integración con sus sistemas, seguridad, continuidad y esfuerzo de implementación",
    INFLUENCER: "cómo cambia el trabajo diario de su equipo; pedir su opinión, no venderle",
    PROCUREMENT: "proceso de compra, condiciones y cumplimiento",
    OTHER: "contexto general de la cuenta; útil para pedir una referencia interna",
}

# Roles que deben estar cubiertos para avanzar una venta consultiva.
REQUIRED_ROLES = (PROBLEM_OWNER, ECONOMIC, TECHNICAL)

_GAP_TITLES = {
    ECONOMIC: ["Gerente general", "Gerente financiero"],
    TECHNICAL: ["Gerente de tecnología", "Jefe de sistemas"],
}

# --- áreas ------------------------------------------------------------------
# El orden importa: la primera área cuyo término aparezca gana. Las más
# específicas van antes ("Gerente de operaciones de contact center" es
# servicio, no operaciones; "Gerente de marketing digital" es marketing).
_AREAS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("direccion", "Dirección general", (
        "gerente general", "gerencia general", "ceo", "chief executive", "presidente",
        "presidenta", "presidente ejecutivo", "director general", "directora general",
        "general manager", "managing director", "fundador", "fundadora", "cofundador",
        "cofundadora", "founder", "co founder", "owner", "propietario", "propietaria",
        "chairman", "country manager",
    )),
    ("cobranzas", "Cobranzas y cartera", (
        "cobranza", "cobranzas", "cartera", "recuperacion", "collections", "recaudacion",
    )),
    ("servicio", "Servicio y experiencia del cliente", (
        "contact center", "call center", "centro de contacto", "servicio al cliente",
        "atencion al cliente", "experiencia del cliente", "experiencia de cliente",
        "customer experience", "cx", "customer service", "customer success",
        "customer care", "soporte", "support", "postventa",
    )),
    ("marketing", "Marketing", (
        "marketing", "mercadeo", "marca", "comunicacion", "comunicaciones",
        "redes sociales", "social media", "brand",
    )),
    ("compras_legal", "Compras y legal", (
        "compras", "adquisiciones", "procurement", "purchasing", "abastecimiento",
        "legal", "juridico", "juridica", "abogado", "abogada", "compliance", "cumplimiento",
    )),
    ("talento", "Talento humano", (
        "talento humano", "recursos humanos", "rrhh", "human resources", "people",
        "nomina", "capital humano",
    )),
    ("finanzas", "Finanzas y administración", (
        "cfo", "chief financial", "financiero", "financiera", "finanzas", "finance",
        "contralor", "controller", "contabilidad", "contador", "contadora", "tesoreria",
        "tesorero", "administrativo financiero", "administrativa financiera",
    )),
    ("tecnologia", "Tecnología", (
        "cio", "cto", "chief information", "chief technology", "chief digital",
        "tecnologia", "tecnologias", "technology", "sistemas", "informatica", "ti", "it",
        "information technology", "infraestructura", "transformacion digital",
        "ciberseguridad", "seguridad de la informacion", "desarrollo de software",
        "arquitectura de software", "ingenieria de software",
    )),
    ("comercial", "Comercial y ventas", (
        "comercial", "ventas", "sales", "negocios", "business development",
        "cuentas clave", "key account", "account manager", "canales",
    )),
    ("operaciones", "Operaciones", (
        "coo", "chief operating", "operaciones", "operations", "logistica", "produccion",
        "planta", "cadena de suministro", "supply chain",
    )),
)
_OTHER_AREA = ("otras", "Otras áreas")
_AREA_LABELS = {key: label for key, label, _ in _AREAS} | {_OTHER_AREA[0]: _OTHER_AREA[1]}

# --- nivel (seniority) --------------------------------------------------------
# 5 = máxima autoridad de la empresa · 4 = C-level / VP · 3 = gerente/director
# 2 = jefe/coordinador · 1 = resto. Se toma el MAYOR nivel que aparezca.
_RANK_TERMS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (5, (
        "gerente general", "ceo", "chief executive", "presidente", "presidenta",
        "director general", "directora general", "general manager", "managing director",
        "fundador", "fundadora", "cofundador", "cofundadora", "founder", "co founder",
        "owner", "propietario", "propietaria", "chairman", "country manager",
    )),
    (4, (
        "cfo", "cio", "cto", "coo", "cmo", "cco", "cxo", "cdo", "chief", "vicepresidente",
        "vicepresidenta", "vice president", "vp",
    )),
    (3, ("gerente", "director", "directora", "head", "gerencia")),
    (2, (
        "subgerente", "jefe", "jefa", "manager", "coordinador", "coordinadora",
        "supervisor", "supervisora", "lead", "lider", "responsable", "encargado", "encargada",
    )),
)
_APOLLO_RANK = {
    "owner": 5, "founder": 5, "c_suite": 4, "partner": 4, "vp": 4,
    "head": 3, "director": 3, "manager": 2, "senior": 1, "entry": 1, "intern": 1,
}
_RANK_LABELS = {5: "Máxima autoridad", 4: "Alta dirección", 3: "Gerencia", 2: "Jefatura", 1: "Equipo"}


class PersonLike(Protocol):
    id: str
    name: str
    title: str | None
    seniority: str | None
    department: str | None
    email: str | None
    phone: str | None
    linkedin_url: str | None
    source: str


class ProductLike(Protocol):
    key: str
    name: str
    titles: list[str]
    departments: list[str]
    use_cases: list


# --- normalización ------------------------------------------------------------

def _norm(text: str | None) -> str:
    """minúsculas, sin acentos, solo letras/dígitos separados por un espacio,
    con espacios en los extremos para buscar términos con límite de palabra."""
    raw = unicodedata.normalize("NFKD", (text or "").casefold())
    raw = "".join(c for c in raw if not unicodedata.combining(c))
    raw = re.sub(r"[^a-z0-9]+", " ", raw).strip()
    return f" {raw} " if raw else ""


def _has(text: str, term: str) -> bool:
    return f" {_norm(term).strip()} " in text if text else False


def classify_area(*texts: str | None) -> str:
    """Clave de área del primer texto que encaje (cargo antes que departamento)."""
    for text in texts:
        t = _norm((text or "").replace("master_", "").replace("_", " "))
        if not t:
            continue
        for key, _label, terms in _AREAS:
            if any(_has(t, term) for term in terms):
                return key
    return _OTHER_AREA[0]


def seniority_rank(title: str | None, seniority: str | None = None) -> int:
    t = _norm(title)
    rank = 1
    for level, terms in _RANK_TERMS:
        if any(_has(t, term) for term in terms):
            rank = max(rank, level)
            break  # niveles ordenados de mayor a menor: el primero que encaja manda
    return max(rank, _APOLLO_RANK.get((seniority or "").strip().lower(), 1))


# --- resultado ----------------------------------------------------------------

@dataclass
class CommitteeMember:
    person_id: str
    name: str
    title: str | None
    role: str
    role_label: str
    reason: str
    confidence: str  # alta | media | baja
    area: str
    area_label: str
    seniority_rank: int
    seniority_label: str
    source: str
    has_email: bool
    has_phone: bool
    linkedin_url: str | None
    angle: str
    is_demo: bool


@dataclass
class CommitteeGap:
    role: str
    role_label: str
    search_titles: list[str]
    message: str


@dataclass
class OrgArea:
    key: str
    label: str
    member_ids: list[str]


@dataclass
class BuyingCommittee:
    product_key: str
    product_name: str
    members: list[CommitteeMember] = field(default_factory=list)
    gaps: list[CommitteeGap] = field(default_factory=list)
    first_contact_id: str | None = None
    first_contact_reason: str | None = None
    org_top_ids: list[str] = field(default_factory=list)
    org_areas: list[OrgArea] = field(default_factory=list)

    def member(self, person_id: str) -> CommitteeMember | None:
        return next((m for m in self.members if m.person_id == person_id), None)

    def by_role(self, role: str) -> list[CommitteeMember]:
        return [m for m in self.members if m.role == role]


# --- servicio -----------------------------------------------------------------

def _product_titles(product: ProductLike) -> list[str]:
    titles = list(product.titles or [])
    for uc in product.use_cases or []:
        titles.extend(getattr(uc, "titles", None) or [])
    seen: set[str] = set()
    out = []
    for t in titles:
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out


def _product_areas(product: ProductLike) -> set[str]:
    areas = {classify_area(d) for d in product.departments or []}
    areas |= {classify_area(t) for t in _product_titles(product)}
    # Dirección y "otras" no son el área de un problema operativo.
    return areas - {"direccion", _OTHER_AREA[0]}


def build_committee(
    people: Iterable[PersonLike],
    product: ProductLike,
    *,
    excluded_titles: Iterable[str] = (),
) -> BuyingCommittee:
    excluded = [_norm(t).strip() for t in excluded_titles if t]
    product_titles = _product_titles(product)
    product_title_norms = [_norm(t).strip() for t in product_titles]
    product_areas = _product_areas(product)

    members = [
        _classify(p, product_areas, product_title_norms, excluded) for p in people
    ]
    members.sort(key=lambda m: (ROLE_ORDER.index(m.role), -m.seniority_rank, m.name.lower()))

    committee = BuyingCommittee(product_key=product.key, product_name=product.name, members=members)
    committee.gaps = _gaps(committee, product_titles)
    _pick_first_contact(committee)
    _org_chart(committee)
    return committee


def _classify(
    p: PersonLike,
    product_areas: set[str],
    product_title_norms: list[str],
    excluded: list[str],
) -> CommitteeMember:
    title = (p.title or "").strip() or None
    t = _norm(title)
    is_demo = (p.source or "") == "mock"
    registry_only = bool(t) and any(e and f" {e} " == t for e in excluded)

    area = classify_area(title, p.department) if not registry_only else _OTHER_AREA[0]
    rank = seniority_rank(None if registry_only else title, p.seniority)
    from_title = bool(t) and not registry_only and classify_area(title) == area
    matches_product_title = any(pt and f" {pt} " in t for pt in product_title_norms)

    if registry_only:
        role = OTHER
        reason = (
            f"«{title}» es la calidad con la que figura en el registro, no su cargo; "
            "conviene confirmar qué función cumple."
        )
    elif area == "direccion" and rank >= 4:
        role, reason = ECONOMIC, "Máxima autoridad de la empresa: aprueba la inversión."
    elif area == "finanzas" and rank >= 3:
        role, reason = ECONOMIC, "Responsable de finanzas: controla el presupuesto."
    elif area == "tecnologia" and rank >= 3:
        role, reason = TECHNICAL, "Lidera tecnología: valida integración y seguridad."
    elif matches_product_title or area in product_areas:
        if rank >= 3 or matches_product_title and rank >= 2:
            role = PROBLEM_OWNER
            reason = (
                "Su cargo es uno de los compradores del producto."
                if matches_product_title
                else f"Dirige el área donde vive el problema ({_AREA_LABELS[area].lower()})."
            )
        else:
            role = INFLUENCER
            reason = f"Trabaja en el área afectada ({_AREA_LABELS[area].lower()}); influye sin decidir."
    elif area == "compras_legal" and rank >= 2:
        role, reason = PROCUREMENT, "Interviene en el proceso de compra o en el contrato."
    elif area == "tecnologia":
        role, reason = INFLUENCER, "Equipo de tecnología: opina sobre la integración."
    else:
        role = OTHER
        reason = "Sin relación directa con este producto." if title else "Sin cargo conocido."

    if is_demo or not title:
        confidence = "baja"
    elif registry_only or not from_title:
        confidence = "media"  # rol deducido del departamento o del nivel, no del cargo
    else:
        confidence = "alta"

    return CommitteeMember(
        person_id=p.id,
        name=p.name,
        title=title,
        role=role,
        role_label=ROLE_LABELS[role],
        reason=reason,
        confidence=confidence,
        area=area,
        area_label=_AREA_LABELS[area],
        seniority_rank=rank,
        seniority_label=_RANK_LABELS[rank],
        source=p.source or "",
        has_email=bool(p.email),
        has_phone=bool(p.phone),
        linkedin_url=p.linkedin_url,
        angle=ROLE_ANGLES[role],
        is_demo=is_demo,
    )


def _gaps(committee: BuyingCommittee, product_titles: list[str]) -> list[CommitteeGap]:
    gaps = []
    for role in REQUIRED_ROLES:
        real = [m for m in committee.by_role(role) if not m.is_demo]
        if real:
            continue
        titles = product_titles[:4] if role == PROBLEM_OWNER else _GAP_TITLES[role]
        gaps.append(
            CommitteeGap(
                role=role,
                role_label=ROLE_LABELS[role],
                search_titles=titles,
                message=f"Falta {ROLE_LABELS[role].lower()}: busca {', '.join(titles[:3])}.",
            )
        )
    return gaps


def _reach(m: CommitteeMember) -> int:
    return 3 if m.has_email else 2 if m.has_phone else 1 if m.linkedin_url else 0


def _pick_first_contact(committee: BuyingCommittee) -> None:
    """Primero el dueño del problema (siente el dolor y abre la puerta), luego
    el decisor económico, luego el técnico. Dentro del rol: personas reales,
    con canal de contacto y de mayor nivel."""
    for role in (PROBLEM_OWNER, ECONOMIC, TECHNICAL):
        candidates = [m for m in committee.by_role(role) if not m.is_demo]
        if not candidates:
            continue
        best = max(candidates, key=lambda m: (_reach(m), m.seniority_rank, m.confidence == "alta"))
        committee.first_contact_id = best.person_id
        channel = (
            "tiene correo" if best.has_email else "tiene teléfono" if best.has_phone
            else "tiene LinkedIn" if best.linkedin_url else "aún sin canal de contacto"
        )
        why = {
            PROBLEM_OWNER: "es quien vive el problema y puede abrir la conversación",
            ECONOMIC: "no hay dueño del problema identificado y es quien aprueba la inversión",
            TECHNICAL: "es la única pieza del comité identificada",
        }[role]
        committee.first_contact_reason = f"{best.name}: {why} ({channel})."
        return


def _org_chart(committee: BuyingCommittee) -> None:
    by_area: dict[str, list[CommitteeMember]] = {}
    for m in committee.members:
        by_area.setdefault(m.area, []).append(m)
    for group in by_area.values():
        group.sort(key=lambda m: (-m.seniority_rank, m.name.lower()))

    direccion = by_area.pop("direccion", [])
    committee.org_top_ids = [m.person_id for m in direccion if m.seniority_rank >= 4]
    rest_of_direccion = [m for m in direccion if m.seniority_rank < 4]
    if rest_of_direccion:
        by_area["direccion"] = rest_of_direccion

    order = [key for key, _l, _t in _AREAS] + [_OTHER_AREA[0]]
    committee.org_areas = [
        OrgArea(key=k, label=_AREA_LABELS[k], member_ids=[m.person_id for m in by_area[k]])
        for k in order
        if by_area.get(k)
    ]
