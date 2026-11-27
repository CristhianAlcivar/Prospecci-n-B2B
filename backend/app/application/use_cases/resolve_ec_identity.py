"""Resuelve la identidad comercial real de una empresa del registro de Ecuador
(SuperCías) antes de buscar a sus empleados.

El registro guarda la RAZÓN SOCIAL legal (p.ej. "TRANSFERUNION S.A."), no el
nombre comercial ni el sitio web. Buscar empleados con la razón social hace que
el proveedor (Apollo, que filtra por dominio) caiga en una empresa homónima
—a menudo extranjera— y devuelva empleados ajenos. Aquí:

  1. se buscan en la web varios dominios candidatos (consultas sesgadas a
     Ecuador: provincia, RUC, "Ecuador");
  2. el LLM elige el dominio del sitio OFICIAL y extrae el NOMBRE COMERCIAL,
     con una confianza y una verificación de que es la empresa ecuatoriana
     (no una homónima de otro país).

Si la confianza es baja, el llamador pide al usuario que confirme el sitio en
lugar de traer un roster equivocado.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..llm_json import clamp_int, extract_json_object
from ..ports.llm import LLMPort
from ..untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.ec_identity")


@dataclass
class EcIdentity:
    commercial_name: str | None = None
    domain: str | None = None
    confidence: int = 0  # 0-100
    verified: bool = False  # confianza suficiente Y es la empresa ecuatoriana
    rationale: str = ""
    candidates: list[str] = field(default_factory=list)
    # ¿hay una señal de país INDEPENDIENTE del LLM? (TLD .ec o el dominio salió
    # de la búsqueda web). Sin ella, el booleano del LLM es la única evidencia.
    ec_corroborated: bool = False


class _CandidateFinder:  # structural typing for WebScrapingProspectSearch
    def find_candidates(
        self, name: str, ruc: str = "", province: str = "", limit: int = 6
    ) -> list[str]: ...


_SYSTEM = (
    "Eres un analista de inteligencia comercial en Ecuador. Conoces los nombres "
    "comerciales (marcas) y los sitios web oficiales de las empresas "
    "ecuatorianas. Respondes SIEMPRE con JSON válido y nada más."
)

_PROMPT = """Una empresa está registrada en la Superintendencia de Compañías de \
Ecuador con esta RAZÓN SOCIAL legal (no necesariamente su nombre comercial):

- Razón social: {name}
- RUC: {ruc}
- Provincia: {province}
- Actividad (CIIU): {activity}

Dominios candidatos hallados en la web (pueden incluir empresas HOMÓNIMAS de \
otros países o directorios; elige con cuidado):
{candidates}

Tu tarea:
1. Identifica el NOMBRE COMERCIAL/marca con el que opera esta empresa ECUATORIANA.
2. Indica el dominio de su sitio web OFICIAL. Debe ser de la empresa ecuatoriana \
correcta (prefiere dominios .ec / .com.ec o que coincidan con la marca y el país). \
Usa preferentemente uno de los candidatos; propón otro dominio solo si estás muy \
seguro de que es el oficial. Si NINGÚN candidato corresponde a esta empresa \
ecuatoriana, deja "dominio" en null.
3. NO inventes. Si no tienes seguridad de que el dominio sea de ESTA empresa de \
Ecuador, baja la confianza y marca "es_empresa_ecuatoriana" en false.

Devuelve SOLO este JSON:
{{
  "nombre_comercial": "marca con la que opera (o la razón social si no hay otra)",
  "dominio": "dominio del sitio oficial (ej. empresa.com.ec) o null",
  "es_empresa_ecuatoriana": true/false,
  "confianza_pct": 0-100,
  "motivo": "1 frase: por qué ese dominio y esa marca"
}}"""


class EcIdentityResolver:
    def __init__(
        self,
        llm: LLMPort,
        candidate_finder: _CandidateFinder,
        *,
        min_confidence: int = 60,
        strong_confidence: int = 90,
    ) -> None:
        self._llm = llm
        self._finder = candidate_finder
        self._min = min_confidence
        # Confianza necesaria para verificar un dominio SIN señal de país
        # independiente (ni .ec ni en candidatos) — el caso de la homónima
        # extranjera (transferunion.com): solo pasa si el LLM está casi seguro.
        self._strong = strong_confidence

    def resolve(
        self, *, name: str, ruc: str = "", province: str = "", activity: str = ""
    ) -> EcIdentity:
        candidates: list[str] = []
        try:
            candidates = self._finder.find_candidates(name, ruc, province)
        except Exception as exc:  # best-effort; the LLM can still answer from knowledge
            logger.warning("candidate search failed for %s: %s", name, exc)

        data = self._ask_llm(name, ruc, province, activity, candidates)
        if not data:
            # Sin LLM/JSON válido: el mejor esfuerzo es el primer candidato, SIN
            # verificar (el llamador pedirá confirmación al usuario).
            return EcIdentity(
                domain=_clean_domain(candidates[0]) if candidates else None,
                candidates=candidates,
            )

        domain = _clean_domain(data.get("dominio"))
        confidence = clamp_int(data.get("confianza_pct"), lo=0, hi=100) or 0
        is_ec = bool(data.get("es_empresa_ecuatoriana"))
        commercial = (str(data.get("nombre_comercial") or "").strip()[:160]) or None
        rationale = str(data.get("motivo") or "").strip()[:240]

        # Defensa en profundidad contra la homónima extranjera (el bug original,
        # p.ej. transferunion.com): el booleano `es_empresa_ecuatoriana` del LLM
        # NO basta. Exigimos una señal de país INDEPENDIENTE del modelo —
        #   * el dominio es .ec / .com.ec, o
        #   * el dominio salió de la búsqueda web (está entre los candidatos)
        # — y solo aceptamos un dominio genérico sin corroborar si el LLM está
        # casi seguro (>= strong). Si no, no verificamos y se pide confirmar.
        ec_corroborated = _is_ec_domain(domain) or (bool(domain) and domain in candidates)
        verified = (
            bool(domain)
            and is_ec
            and confidence >= self._min
            and (ec_corroborated or confidence >= self._strong)
        )
        if domain and is_ec and confidence >= self._min and not verified:
            rationale = (
                f"{rationale} — dominio genérico ({domain}) sin corroboración "
                "ecuatoriana; pido confirmación para no traer empleados de una "
                "empresa homónima."
            ).strip()
        return EcIdentity(
            commercial_name=commercial,
            domain=domain,
            confidence=confidence,
            verified=verified,
            rationale=rationale,
            candidates=candidates,
            ec_corroborated=ec_corroborated,
        )

    def _ask_llm(
        self,
        name: str,
        ruc: str,
        province: str,
        activity: str,
        candidates: list[str],
    ) -> dict | None:
        listed = wrap_untrusted("\n".join(f"- {d}" for d in candidates)) or "- (ninguno)"
        prompt = _PROMPT.format(
            name=name,
            ruc=ruc or "—",
            province=province or "—",
            activity=activity or "—",
            candidates=listed,
        )
        try:
            raw = self._llm.complete(
                prompt, system=with_untrusted_notice(_SYSTEM), temperature=0.0, max_tokens=300
            )
        except Exception as exc:  # provider/network failure -> caller asks user
            logger.warning("identity LLM failed for %s: %s", name, exc)
            return None
        return extract_json_object(raw)


def _is_ec_domain(domain: str | None) -> bool:
    """Una señal de país fuerte e independiente del LLM: los dominios de
    empresas ecuatorianas suelen terminar en .ec (.com.ec, .fin.ec, .gob.ec…)."""
    return bool(domain) and (domain.endswith(".ec") or domain == "ec")


def _clean_domain(value: object) -> str | None:
    if not value or not isinstance(value, str):
        return None
    d = value.strip().lower()
    for prefix in ("https://", "http://"):
        if d.startswith(prefix):
            d = d[len(prefix):]
    if d.startswith("www."):
        d = d[4:]
    d = d.split("/")[0].split("?")[0].strip()
    if not d or "." not in d:
        return None
    return d
