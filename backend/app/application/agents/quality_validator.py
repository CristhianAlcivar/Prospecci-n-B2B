"""OutreachQualityValidator — revisa un borrador de primer contacto antes de
que llegue al comercial.

Dos capas:

1. **Reglas deterministas** (siempre, gratis, sin red): campos vacíos,
   marcadores sin rellenar, cifras que no aparecen en la evidencia, límite de
   300 caracteres de la invitación de LinkedIn, promesas tipo spam, saludo al
   destinatario equivocado, falta de pregunta/CTA.
2. **Revisión por un segundo modelo** (opcional): si el router asigna un LLM
   real al agente ``validator`` — idealmente de otro proveedor que el
   redactor — critica tono, coherencia con el rol del destinatario y
   afirmaciones sin respaldo. Sus observaciones nunca bajan a "error" por sí
   solas: un modelo puede equivocarse al revisar a otro.

El resultado es un informe; nunca reescribe el texto. Reescribir es decisión
del orquestador (``GenerateAccountOutreach``), que da una segunda vuelta al
redactor con estas observaciones.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass, field

from ..llm_json import extract_json_object
from ..ports.llm import LLMPort, is_simulated_text, llm_is_simulated
from ..untrusted import with_untrusted_notice, wrap_untrusted

logger = logging.getLogger("prospeccion.quality_validator")

LINKEDIN_MAX_CHARS = 300  # límite de la nota de invitación de LinkedIn
EMAIL_MAX_WORDS = 140  # el redactor apunta a 110; margen antes de avisar

_PLACEHOLDER = re.compile(r"\[[^\]]{1,40}\]|\{[^}]{1,40}\}|<[^>]{1,40}>|\bXXX\b|\bTODO\b", re.IGNORECASE)
# Cifras que suenan a dato: porcentajes, montos, multiplicadores.
_FIGURE = re.compile(r"\d[\d.,]*\s?%|(?:US)?\$\s?\d[\d.,]*|\b\d+(?:[.,]\d+)?\s?(?:x|veces)\b", re.IGNORECASE)
_SPAM = (
    "garantizado", "garantizamos", "garantia total", "100% seguro", "gratis",
    "urgente", "ultima oportunidad", "oferta exclusiva", "sin riesgo", "resultados inmediatos",
)

SEVERITY_PENALTY = {"error": 25, "warn": 8}


@dataclass
class QualityIssue:
    severity: str  # error | warn
    field: str  # email | linkedin | call | general
    message: str
    source: str = "reglas"  # reglas | <nombre del modelo revisor>

    def as_dict(self) -> dict:
        return {"severity": self.severity, "field": self.field, "message": self.message, "source": self.source}


@dataclass
class QualityReport:
    score: int
    verdict: str  # aprobado | revisar | rechazado
    issues: list[QualityIssue] = field(default_factory=list)
    reviewed_by: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[QualityIssue]:
        return [i for i in self.issues if i.severity == "error"]

    def feedback(self) -> list[str]:
        return [f"[{i.field}] {i.message}" for i in self.issues]

    def as_dict(self) -> dict:
        return {
            "score": self.score,
            "verdict": self.verdict,
            "issues": [i.as_dict() for i in self.issues],
            "reviewed_by": list(self.reviewed_by),
        }


def _norm(text: str | None) -> str:
    raw = unicodedata.normalize("NFKD", (text or "").casefold())
    return "".join(c for c in raw if not unicodedata.combining(c))


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


class OutreachQualityValidator:
    def __init__(self, llm: LLMPort | None = None) -> None:
        # Un revisor simulado no aporta nada: se ignora en lugar de inventar críticas.
        self._llm = llm if llm is not None and not llm_is_simulated(llm) else None

    def validate(
        self,
        outreach: dict,
        *,
        company_name: str,
        evidence: str = "",
        recipient_name: str | None = None,
        recipient_role: str | None = None,
        other_names: list[str] | None = None,
    ) -> QualityReport:
        issues = self._rules(outreach, company_name, evidence, recipient_name, other_names or [])
        reviewed_by = ["reglas"]
        if self._llm is not None:
            llm_issues = self._llm_review(outreach, company_name, evidence, recipient_name, recipient_role)
            if llm_issues is not None:
                issues.extend(llm_issues)
                reviewed_by.append(self._llm.name)
        score = max(0, 100 - sum(SEVERITY_PENALTY.get(i.severity, 0) for i in issues))
        n_err = sum(1 for i in issues if i.severity == "error")
        verdict = "rechazado" if n_err >= 2 else "revisar" if n_err or score < 75 else "aprobado"
        return QualityReport(score=score, verdict=verdict, issues=issues, reviewed_by=reviewed_by)

    # --- capa 1: reglas -------------------------------------------------------
    def _rules(
        self,
        o: dict,
        company_name: str,
        evidence: str,
        recipient_name: str | None,
        other_names: list[str],
    ) -> list[QualityIssue]:
        out: list[QualityIssue] = []
        fields = {
            "email": f"{o.get('email_subject') or ''}\n{o.get('email_body') or ''}",
            "linkedin": o.get("linkedin") or "",
            "call": o.get("call_script") or "",
        }
        for f, label in (("email_body", "email"), ("linkedin", "linkedin"), ("call_script", "call")):
            if not (o.get(f) or "").strip():
                out.append(QualityIssue("error", label, "Está vacío."))

        for f, text in fields.items():
            m = _PLACEHOLDER.search(text)
            if m:
                out.append(QualityIssue("error", f, f"Tiene un marcador sin rellenar: «{m.group(0)}»."))

        ev_digits = _digits(evidence)
        for f, text in fields.items():
            for m in _FIGURE.finditer(text):
                d = _digits(m.group(0))
                if d and d not in ev_digits:
                    out.append(
                        QualityIssue("error", f, f"Cita la cifra «{m.group(0).strip()}», que no está en la evidencia ni en el material interno.")
                    )

        linkedin = (o.get("linkedin") or "").strip()
        if len(linkedin) > LINKEDIN_MAX_CHARS:
            out.append(
                QualityIssue("error", "linkedin", f"Tiene {len(linkedin)} caracteres; LinkedIn admite {LINKEDIN_MAX_CHARS} en la invitación.")
            )
        words = len((o.get("email_body") or "").split())
        if words > EMAIL_MAX_WORDS:
            out.append(QualityIssue("warn", "email", f"Tiene {words} palabras; un primer correo funciona mejor por debajo de 110."))

        for f, text in fields.items():
            hit = next((w for w in _SPAM if w in _norm(text)), None)
            if hit:
                out.append(QualityIssue("warn", f, f"Usa «{hit}», que suena a spam o a promesa que no podemos sostener."))

        body = o.get("email_body") or ""
        if body and "?" not in body:
            out.append(QualityIssue("warn", "email", "No hace ninguna pregunta: falta una llamada a la acción suave."))

        name_n = _norm(company_name).strip()
        if name_n and name_n not in _norm(fields["email"] + " " + linkedin):
            out.append(QualityIssue("warn", "general", f"No menciona a {company_name}: puede leerse como plantilla."))

        if recipient_name:
            first = _norm(recipient_name.split()[0])
            greeting = _norm(body[:80])
            if first and first not in greeting:
                out.append(QualityIssue("warn", "email", f"El saludo no se dirige a {recipient_name.split()[0]}."))
            for other in other_names:
                o_first = _norm((other or "").split()[0]) if other else ""
                if o_first and o_first != first and re.search(rf"\b{re.escape(o_first)}\b", greeting):
                    out.append(QualityIssue("error", "email", f"Saluda a {other}, pero el destinatario es {recipient_name}."))
                    break
        return out

    # --- capa 2: segundo modelo -------------------------------------------------
    def _llm_review(
        self,
        o: dict,
        company_name: str,
        evidence: str,
        recipient_name: str | None,
        recipient_role: str | None,
    ) -> list[QualityIssue] | None:
        draft = (
            f"ASUNTO: {o.get('email_subject')}\nEMAIL:\n{o.get('email_body')}\n\n"
            f"LINKEDIN:\n{o.get('linkedin')}\n\nGUION:\n{o.get('call_script')}"
        )
        prompt = (
            "## EVIDENCIA DISPONIBLE\n"
            + wrap_untrusted(evidence[:2500] or "(sin evidencia)")
            + f"\n\n## DESTINATARIO\n{recipient_name or 'no definido'} — rol: {recipient_role or 'no definido'}"
            + f"\n\n## BORRADOR PARA {company_name}\n"
            + wrap_untrusted(draft)
            + "\n\n## TAREA\nRevisa el borrador como un jefe de ventas exigente. Señala SOLO problemas "
            "concretos: afirmaciones que la evidencia no respalda, tono que no encaja con el rol del "
            "destinatario, mensaje genérico, CTA agresiva o poco clara. Máximo 4. Devuelve SOLO JSON:\n"
            '{"problemas": [{"campo": "email|linkedin|call|general", "gravedad": "alta|media", "detalle": "…"}]}'
        )
        try:
            raw = self._llm.complete(
                prompt,
                system=with_untrusted_notice(
                    "Eres revisor de calidad de mensajes comerciales B2B en español. "
                    "Respondes SIEMPRE con JSON válido y nada más."
                ),
                temperature=0.1,
                max_tokens=500,
            )
        except Exception as exc:
            logger.warning("revisión LLM falló: %s", type(exc).__name__)
            return None
        if is_simulated_text(raw):
            return None
        data = extract_json_object(raw)
        if not isinstance(data, dict):
            return None
        issues = []
        for p in (data.get("problemas") or [])[:4]:
            if not isinstance(p, dict) or not str(p.get("detalle") or "").strip():
                continue
            f = str(p.get("campo") or "general").lower()
            issues.append(
                QualityIssue(
                    "warn",
                    f if f in ("email", "linkedin", "call") else "general",
                    str(p["detalle"]).strip()[:240],
                    source=self._llm.name,
                )
            )
        return issues
