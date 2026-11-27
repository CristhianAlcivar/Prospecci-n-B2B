"""Deterministic reading of a seller's quick note ("Llamé a Ana, le interesó,
quiere propuesta el viernes") into a draft activity.

The offline default of the note interpreter and its safety net when the LLM
fails: keyword rules only, no I/O, fully reproducible. The result is a DRAFT
the seller confirms in the UI, so a miss costs one click, never data.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .sales_process import (
    OUTREACH_ACTIVITY_TYPES,
    STAGES,
    business_today,
    default_due,
    stage_index,
)


@dataclass
class NoteDraft:
    type: str
    summary: str
    outcome: str | None = None
    contact_name: str | None = None
    suggested_stage: str | None = None
    next_step_title: str | None = None
    next_step_due: datetime | None = None


def fold(text: str) -> str:
    """Lowercase without accents: "Reunión" and "reunion" match the same rule."""
    norm = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


# Activity type: the EARLIEST cue in the note wins ("Llamé… quiere propuesta"
# is a call; "Envié la propuesta por correo" is a proposal).
_TYPE_CUES: tuple[tuple[str, str], ...] = (
    (r"\bwhats?app\b|\bwsp\b|\bwasap", "whatsapp"),
    (r"\blinked ?in\b|\binmail\b", "linkedin"),
    (r"\bllam[eéoóa]\w*|\btelefon\w*|\bme llamo\b", "llamada"),
    (r"\breuni\w*|\bvideollamada\b|\bzoom\b|\bmeet\b|\bteams\b|\bvisita\w*", "reunion"),
    (r"\bcorreo\w*|\be-?mail\w*|\bmail\b", "email"),
    (r"\benvi\w* (?:la |una |el )?(?:propuesta|cotizacion|oferta)", "propuesta"),
)

# Outcome: negatives/no-answer are checked BEFORE positives ("no le interesa"
# contains "interesa").
_NO_ANSWER = re.compile(
    r"no contest\w*|no respond\w*|no respondi\w*|sin respuesta|buzon|no atend\w*|"
    r"no cogi\w*|no lo cogi\w*|no la cogi\w*|no hubo respuesta"
)
_NEGATIVE = re.compile(
    r"no (?:le |les )?interes\w*|no esta interesad\w*|no quier\w*|rechaz\w*|"
    r"no (?:le |les )?gust\w*|no es (?:el )?momento|no tienen presupuesto|"
    r"sin presupuesto|eligi\w* (?:a )?otr\w*|se fue con|perdimos"
)
_POSITIVE = re.compile(
    r"interes\w*|le gust\w*|les gust\w*|quiere\w*|quieren|acept\w*|encant\w*|"
    r"de acuerdo|avanz\w*|muy bien|positiv\w*|agend\w*|pidi\w*|solicit\w*"
)
_NEUTRAL = re.compile(r"lo va a pensar|lo van a pensar|evaluar\w*|lo revisar\w*|tal vez|quiza")

# Suggested stage (only ever FORWARD from the current one).
_STAGE_CUES: tuple[tuple[str, str], ...] = (
    (r"\bganamos\b|\bfirm\w* (?:el )?contrato|\bcerramos\b|\bnos adjudic\w*", "ganada"),
    (r"\bperdimos\b|eligi\w* (?:a )?otr\w*|\bse fue con\b", "perdida"),
    (r"\bnegoci\w*|\bdescuento\w*|\bcontrato\b|\bcondiciones comerciales\b", "negociacion"),
    (r"\bpropuesta\w*|\bcotizaci\w*|\bcotizar\b|\boferta\b", "propuesta"),
    (r"\breuni\w*|\bdemo\b|\bvideollamada\b|\bagend\w*", "reunion"),
)

# Next step title, by intent.
_NEXT_CUES: tuple[tuple[str, str], ...] = (
    (r"\bpropuesta\w*|\bcotizaci\w*|\bcotizar\b|\boferta\b", "Enviar propuesta"),
    (r"\bdemo\b", "Preparar demo"),
    (r"\breuni\w*|\bagend\w*|\bvideollamada\b", "Agendar reunión"),
    (r"\bvolver a llamar\b|\bllamar\w*|\bllamo de nuevo\b|\bllamarla\b|\bllamarlo\b", "Volver a llamar"),
    (r"\binformaci\w*|\binfo\b|\bbrochure\b|\bcatalogo\b|\bpresentaci\w*", "Enviar información"),
    (r"\bescrib\w*|\bresponder\b|\bcontestar\b", "Dar seguimiento"),
)

_WEEKDAYS = {
    "lunes": 0,
    "martes": 1,
    "miercoles": 2,
    "jueves": 3,
    "viernes": 4,
    "sabado": 5,
    "domingo": 6,
}
_NUMBER_WORDS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "quince": 15,
}
_IN_N = re.compile(
    r"\ben (\d{1,3}|un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|quince)"
    r" (dia|dias|semana|semanas|mes|meses)\b"
)

# A capitalized name right after "a"/"con" ("Llamé a Ana", "con Ana Pérez").
_NAME = re.compile(
    r"\b(?:a|con|de)\s+((?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)(?:\s+[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)?)"
)
_NOT_NAMES = {
    *(fold(d) for d in _WEEKDAYS),
    "manana", "hoy", "pasado", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "setiembre", "octubre", "noviembre", "diciembre",
    "genesys", "linkedin", "whatsapp", "zoom", "teams", "meet", "gerencia", "ti",
}


def _first_cue(folded: str, cues: tuple[tuple[str, str], ...]) -> str | None:
    best: tuple[int, str] | None = None
    for pattern, value in cues:
        m = re.search(pattern, folded)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), value)
    return best[1] if best else None


def _any_cue(folded: str, cues: tuple[tuple[str, str], ...]) -> str | None:
    """First RULE that matches (rules are ordered by priority)."""
    for pattern, value in cues:
        if re.search(pattern, folded):
            return value
    return None


def detect_type(folded: str) -> str:
    return _first_cue(folded, _TYPE_CUES) or "nota"


def detect_outcome(folded: str) -> str | None:
    if _NO_ANSWER.search(folded):
        return "sin_respuesta"
    if _NEGATIVE.search(folded):
        return "negativo"
    if _NEUTRAL.search(folded):
        return "neutral"
    if _POSITIVE.search(folded):
        return "positivo"
    return None


def detect_contact_name(text: str) -> str | None:
    for m in _NAME.finditer(text):
        name = m.group(1)
        words = name.split()
        while words and fold(words[-1]) in _NOT_NAMES:
            words.pop()
        if words and fold(words[0]) not in _NOT_NAMES:
            return " ".join(words)
    return None


def detect_due_date(folded: str, today: date) -> date | None:
    """Relative dates a seller types: hoy, mañana, pasado mañana, el viernes,
    la próxima semana, en 3 días / en dos semanas / en un mes."""
    if re.search(r"\bpasado manana\b", folded):
        return today + timedelta(days=2)
    # "mañana" as a day, not "en la mañana" / "por la mañana" (time of day).
    if re.search(r"(?<!la )(?<!esta )\bmanana\b", folded):
        return today + timedelta(days=1)
    m = _IN_N.search(folded)
    if m:
        raw, unit = m.group(1), m.group(2)
        n = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
        days = {"dia": 1, "dias": 1, "semana": 7, "semanas": 7, "mes": 30, "meses": 30}[unit]
        return today + timedelta(days=n * days)
    for name, weekday in _WEEKDAYS.items():
        if re.search(rf"\b{name}\b", folded):
            delta = (weekday - today.weekday()) % 7
            return today + timedelta(days=delta or 7)  # "el viernes" said on Friday = next one
    if re.search(r"\b(?:proxima|siguiente) semana\b|\bsemana que viene\b", folded):
        return today + timedelta(days=7)
    if re.search(r"\bfin de mes\b", folded):
        nxt = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        return nxt - timedelta(days=1)
    if re.search(r"\bhoy\b", folded):
        return today
    return None


def suggest_stage(folded: str, *, activity_type: str, current_stage: str | None) -> str | None:
    """A stage cue, only if it moves the account FORWARD. A plain outreach
    touch on an untouched account suggests "contacto"."""
    cue = _any_cue(folded, _STAGE_CUES)
    if cue is None and activity_type in OUTREACH_ACTIVITY_TYPES:
        cue = "contacto"
    return forward_only(cue, current_stage)


def forward_only(stage: str | None, current_stage: str | None) -> str | None:
    if stage not in STAGES:
        return None
    if current_stage not in STAGES:
        return stage
    if current_stage in ("ganada", "perdida"):
        return None  # a closed account is reopened by hand, not by a note
    if stage == "perdida":
        return stage
    return stage if stage_index(stage) > stage_index(current_stage) else None


def interpret_note(
    text: str, *, now: datetime, current_stage: str | None = None
) -> NoteDraft:
    clean = " ".join((text or "").split())
    folded = fold(clean)
    kind = detect_type(folded)
    due_day = detect_due_date(folded, business_today(now))
    title = _any_cue(folded, _NEXT_CUES)
    if kind == "propuesta" and title == "Enviar propuesta":
        title = "Dar seguimiento a la propuesta"  # it was just sent
    if title is None and due_day is not None:
        title = "Dar seguimiento"
    summary = clean[:1].upper() + clean[1:2000] if clean else ""
    return NoteDraft(
        type=kind,
        summary=summary,
        outcome=detect_outcome(folded),
        contact_name=detect_contact_name(clean),
        suggested_stage=suggest_stage(folded, activity_type=kind, current_stage=current_stage),
        next_step_title=title,
        next_step_due=default_due(due_day) if due_day else None,
    )

