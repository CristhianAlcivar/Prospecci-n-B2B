from app.application.use_cases.company_chat import interpret_task, summarize_results
from app.domain.services.sectors import get_sector, match_sector


def test_match_sector_is_whole_word_and_accent_free():
    assert match_sector("Aseguradoras grandes").key == "seguros"
    assert match_sector("clínicas").key == "salud"
    # "seguridad" must not be read as the insurance sector.
    assert match_sector("empresas de seguridad") is None
    # The longest synonym wins over a shorter one sitting inside it.
    assert match_sector("seguros de medicina prepagada").key == "medicina_prepagada"


def test_planner_sector_key_becomes_a_ciiu_filter_and_drops_q():
    flt, lookup = interpret_task(
        {"kind": "sector", "sector": "telecomunicaciones", "q": "telefonía", "province": "Guayas"},
        "telecos en Guayas",
    )
    assert lookup is False
    assert flt.ciiu_prefixes == ("J61",) and flt.q is None
    assert flt.province == "Guayas"


def test_words_sent_as_q_still_resolve_to_the_sector():
    flt, _ = interpret_task({"kind": "sector", "q": "aseguradoras"}, "aseguradoras")
    assert flt.sector == "seguros" and flt.ciiu_prefixes == get_sector("seguros").ciiu


def test_company_lookup_is_never_read_as_a_sector():
    flt, lookup = interpret_task({"kind": "empresa", "q": "SEGUROS SUCRE S.A."}, "x")
    assert lookup is True
    assert flt.q == "SEGUROS SUCRE S.A." and flt.sector is None and not flt.ciiu_prefixes


def test_uncovered_sector_keeps_text_search_and_says_why_it_is_thin():
    flt, _ = interpret_task({"kind": "sector", "sector": "cooperativas"}, "cooperativas")
    assert flt.q == "cooperativa" and not flt.ciiu_prefixes
    answer = summarize_results("", flt, [], 0)
    assert "SEPS" in answer
