"""Unit tests for keyword-driven passage selection (application.passages)."""
from __future__ import annotations

from app.application.passages import keyword_hits, normalize, select_passages

_MENU = "Inicio | Personas | Empresas | Banca digital | Ayuda | Contáctanos | " * 20
_BODY = (
    "Nuestro Contact Center atiende 24/7 con más de 300 asesores en Quito y Guayaquil. "
    "También respondemos por WhatsApp al 099 999 9999."
)


def test_short_text_comes_back_whole():
    assert select_passages("Hola  mundo", ["x"], 100) == "Hola mundo"


def test_picks_the_relevant_passage_instead_of_the_menu():
    text = _MENU + _BODY + " Términos y condiciones. " * 40
    out = select_passages(text, ["contact center", "asesores", "whatsapp"], 400)
    assert "300 asesores" in out
    assert "WhatsApp" in out
    assert len(out) <= 400 + 10  # budget (+ separators)


def test_matching_ignores_accents_and_case():
    assert normalize("Atención AL Cliente") == "atencion al cliente"
    assert keyword_hits("Línea de ATENCIÓN", ["linea", "atencion"]) == 2


def test_short_keywords_respect_word_boundaries():
    # "ti" must not fire inside "tienda" / "tiempo".
    assert keyword_hits("tienda abierta todo el tiempo", ["ti"]) == 0
    assert keyword_hits("gerente de TI", ["ti"]) == 1
    # plural / short suffixes still match
    assert keyword_hits("muchas quejas", ["queja"]) == 1


def test_no_keyword_hit_falls_back_to_head():
    text = "a " * 1000
    assert select_passages(text, ["genesys"], 50) == text.strip()[:50]
    assert select_passages(text, [], 50) == text.strip()[:50]


def test_none_and_empty_are_safe():
    assert select_passages(None, ["x"]) == ""
    assert select_passages("", None) == ""
