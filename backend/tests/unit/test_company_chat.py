"""Unit tests for the conversational search over the Ecuador catalogue."""
from __future__ import annotations

from app.application.use_cases.company_chat import CompanySearchChat
from app.domain.entities.ec_company import EcCompany
from app.infrastructure.llm.fake import FakeLLM


class _CaptureRepo:
    """Minimal EcCompanyRepository stand-in that records the last filter."""

    def __init__(self, items: list[EcCompany]) -> None:
        self.items = items
        self.last_filter = None

    def list(self, flt):
        self.last_filter = flt
        return self.items

    def count(self, flt):
        self.last_filter = flt
        return len(self.items)


class _StubLLM:
    name = "stub"

    def __init__(self, reply: str) -> None:
        self._reply = reply
        self.calls = 0  # lets tests assert the LLM was (not) consulted

    def complete(self, prompt, *, system=None, temperature=0.3, max_tokens=600):
        self.calls += 1
        return self._reply


def _company(name="CONTACT CENTER GUAYAS SA", **kw) -> EcCompany:
    return EcCompany(ruc="0990098765001", name=name, **kw)


def test_llm_json_is_parsed_into_filter():
    repo = _CaptureRepo([_company(revenue=8_000_000.0, employees=520)])
    llm = _StubLLM(
        '{"q":"call center","province":"Guayas","min_revenue":1000000,'
        '"min_employees":50,"order_by":"employees","intent":"BPOs grandes en Guayas"}'
    )
    chat = CompanySearchChat(llm, repo)

    res = chat.execute("BPOs en Guayas con ventas sobre 1M y más de 50 empleados")

    flt = res.filter
    # A catalogue sector filters by CIIU code, not by the words.
    assert flt.sector == "call_center" and flt.ciiu_prefixes == ("N8220",)
    assert flt.q is None
    assert flt.province == "Guayas"
    assert flt.min_revenue == 1_000_000
    assert flt.min_employees == 50
    assert flt.order_by == "employees"
    assert flt.descending is True
    assert res.intent == "BPOs grandes en Guayas"
    assert res.total == 1
    assert "Encontré 1" in res.answer


def test_fallback_uses_message_as_query_when_llm_non_json():
    repo = _CaptureRepo([])
    # FakeLLM never returns JSON → keyword fallback.
    chat = CompanySearchChat(FakeLLM(), repo)

    res = chat.execute("centros de contacto en Quito")

    assert repo.last_filter.q == "centros de contacto en Quito"
    assert res.total == 0
    assert "No encontré" in res.answer


def test_invalid_order_by_falls_back_to_revenue():
    repo = _CaptureRepo([_company(revenue=5_000_000.0)])
    chat = CompanySearchChat(_StubLLM('{"order_by":"hackme; DROP","q":"software"}'), repo)

    res = chat.execute("software")

    assert res.filter.order_by == "revenue"  # sanitized
    assert res.filter.sector == "software"


def test_text_amount_is_coerced():
    repo = _CaptureRepo([])
    chat = CompanySearchChat(
        _StubLLM('{"min_revenue":"1,000,000","min_employees":"100"}'), repo
    )

    res = chat.execute("grandes")

    assert res.filter.min_revenue == 1_000_000
    assert res.filter.min_employees == 100


# --- named-company lookup (kind = "empresa") ---------------------------------


def test_company_name_intent_keeps_query_verbatim():
    """kind=empresa → q stays literal and invented numeric bounds are dropped."""
    repo = _CaptureRepo(
        [_company(name="TRANSFERUNION S.A.", revenue=2_500_000.0, province="Guayas")]
    )
    llm = _StubLLM(
        # The LLM tags the intent and (wrongly) invents a revenue floor; the
        # use case must keep the name verbatim and discard that bound.
        '{"kind":"empresa","q":"TRANSFERUNION S.A.","min_revenue":1000000,'
        '"intent":"Buscar TRANSFERUNION S.A."}'
    )
    chat = CompanySearchChat(llm, repo)

    res = chat.execute("busca TRANSFERUNION S.A.")

    flt = res.filter
    assert flt.q == "TRANSFERUNION S.A."  # not translated to sector keywords
    assert flt.min_revenue is None  # hallucinated bound dropped
    assert flt.min_employees is None
    assert flt.order_by == "revenue"  # repo has no relevance ranking
    assert res.lookup is True
    # Natural single-company phrasing instead of "Encontré 1 compañías…".
    assert res.answer.startswith("Encontré TRANSFERUNION S.A.")
    assert "1 compañías" not in res.answer


def test_lookup_answer_mentions_extra_homonyms():
    repo = _CaptureRepo(
        [
            _company(name="BANCO PICHINCHA C.A.", revenue=900_000_000.0),
            _company(name="PICHINCHA SISTEMAS ACOVI C.A."),
        ]
    )
    chat = CompanySearchChat(
        _StubLLM('{"kind":"empresa","q":"banco pichincha"}'), repo
    )

    res = chat.execute("banco pichincha")

    assert res.answer.startswith("Encontré BANCO PICHINCHA C.A.")
    assert "1 coincidencia más" in res.answer


def test_lookup_zero_results_suggests_checking_name():
    repo = _CaptureRepo([])
    chat = CompanySearchChat(_StubLLM('{"kind":"empresa","q":"ACME XYZ"}'), repo)

    res = chat.execute("busca ACME XYZ")

    assert "No encontré “ACME XYZ”" in res.answer
    assert "razón social" in res.answer


def test_lookup_without_a_query_falls_back_to_sector_phrasing():
    """kind=empresa with q=null (the prompt allows it) must NOT enter lookup
    mode: with no query the repo returns the whole catalogue revenue-first,
    and the lookup phrasing would confidently present its top row as "the"
    company for a message that named nobody."""
    repo = _CaptureRepo(
        [_company(name="CORPORACION FAVORITA C.A.", revenue=2_690_000_000.0)]
    )
    chat = CompanySearchChat(
        _StubLLM('{"kind":"empresa","q":null,"intent":"empresa sin nombre"}'), repo
    )

    res = chat.execute("busca la empresa de mi primo")

    assert res.lookup is False
    assert not res.answer.startswith("Encontré CORPORACION FAVORITA")
    assert "Encontré 1 compañías" in res.answer  # generic phrasing, not lookup


# --- deterministic RUC shortcut (no LLM involved) ----------------------------


def test_bare_ruc_message_bypasses_llm():
    repo = _CaptureRepo([_company(name="TRANSFERUNION S.A.")])
    llm = _StubLLM('{"kind":"sector","q":"financieras"}')  # would be wrong
    chat = CompanySearchChat(llm, repo)

    res = chat.execute("0990098765001")

    assert llm.calls == 0  # never consulted: the RUC IS the query
    assert repo.last_filter.q == "0990098765001"
    assert res.lookup is True
    assert res.answer.startswith("Encontré TRANSFERUNION S.A.")


def test_ruc_with_filler_words_still_bypasses_llm():
    repo = _CaptureRepo([_company()])
    llm = _StubLLM("{}")
    chat = CompanySearchChat(llm, repo)

    chat.execute("busca el RUC 0990098765001")

    assert llm.calls == 0
    assert repo.last_filter.q == "0990098765001"


def test_ruc_inside_a_real_sentence_still_goes_through_llm():
    """Extra substantive words mean the user asked for more than the RUC."""
    repo = _CaptureRepo([])
    llm = _StubLLM('{"kind":"empresa","q":"0990098765001"}')
    chat = CompanySearchChat(llm, repo)

    chat.execute("compara 0990098765001 con sus competidores de Guayas")

    assert llm.calls == 1


def test_sector_intent_still_translates_and_keeps_bounds():
    """kind=sector resolves to the catalogue sector and keeps numeric filters."""
    repo = _CaptureRepo([_company(revenue=8_000_000.0, employees=520)])
    chat = CompanySearchChat(
        _StubLLM(
            '{"kind":"sector","q":"centros de llamadas","province":"Guayas",'
            '"min_employees":50}'
        ),
        repo,
    )

    res = chat.execute("call centers en Guayas con más de 50 empleados")

    assert res.filter.sector == "call_center"
    assert res.filter.q is None
    assert res.filter.min_employees == 50
    assert res.lookup is False
    assert "Encontré 1 compañías" in res.answer


# --- legal status / city / phone / genesys_score -----------------------------


def test_explicit_situation_passes_exact_status_through():
    """When the user names a concrete situation the LLM emits legal_status,
    which stays an EXACT filter — and the broad default exclusion turns off
    (asking for "solo las activas" or "las inactivas" IS the filter)."""
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(
        _StubLLM('{"kind":"sector","q":"centros de llamadas","legal_status":"ACTIVA"}'),
        repo,
    )

    res = chat.execute("call centers, solo las activas")

    assert res.filter.legal_status == "ACTIVA"
    assert res.filter.exclude_defunct is False
    assert "activas" in res.answer  # the summary tells the user it filtered


def test_explicit_non_active_situation_is_kept_exact():
    """"busca las inactivas" must reach the repo as the exact status the user
    asked for, not be overridden by the exclude-defunct default (which would
    contradict the request by hiding exactly those rows)."""
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(
        _StubLLM('{"kind":"sector","q":null,"legal_status":"INACTIVA"}'), repo
    )

    res = chat.execute("empresas inactivas")

    assert res.filter.legal_status == "INACTIVA"
    assert res.filter.exclude_defunct is False
    assert "situación INACTIVA" in res.answer


def test_sector_search_defaults_to_exclude_defunct_when_llm_omits_the_field():
    """A MISSING key (model ignored the field) is not an explicit null: default
    to exclude_defunct so dissolved/liquidated rows never leak silently into
    sector results — WITHOUT the old legal_status="ACTIVA", whose exact
    equality also erased every catalogue row with unknown (NULL) situation."""
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(_StubLLM('{"kind":"sector","q":"informática"}'), repo)

    res = chat.execute("software")

    assert res.filter.exclude_defunct is True
    assert res.filter.legal_status is None
    assert "sin las empresas en liquidación" in res.answer


def test_explicit_request_for_liquidated_clears_status_filter():
    """legal_status:null from the LLM = user asked for all situations: no
    exact filter AND no default exclusion either."""
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(
        _StubLLM('{"kind":"sector","q":"centros de llamadas","legal_status":null}'),
        repo,
    )

    res = chat.execute("call centers, incluye las liquidadas")

    assert res.filter.legal_status is None
    assert res.filter.exclude_defunct is False
    assert "activas" not in res.answer
    assert "sin las empresas en liquidación" not in res.answer


def test_named_lookup_never_filters_by_legal_status_or_phone():
    """kind=empresa forces legal_status/has_phone to None even if the LLM set
    them: a concrete company must be found although it is liquidated or has
    no phone on file (the UI shows its situation)."""
    repo = _CaptureRepo([_company(name="TRANSFERUNION S.A.")])
    chat = CompanySearchChat(
        _StubLLM(
            '{"kind":"empresa","q":"TRANSFERUNION S.A.","legal_status":"ACTIVA",'
            '"has_phone":true}'
        ),
        repo,
    )

    res = chat.execute("busca TRANSFERUNION S.A.")

    assert res.lookup is True
    assert res.filter.legal_status is None
    assert res.filter.exclude_defunct is False
    assert res.filter.has_phone is None


def test_ruc_shortcut_does_not_filter_by_legal_status():
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(_StubLLM("{}"), repo)

    res = chat.execute("0990098765001")

    assert res.filter.legal_status is None
    assert res.filter.exclude_defunct is False


def test_offline_fallback_defaults_to_exclude_defunct():
    """No LLM around to interpret "incluye las liquidadas" → keyword searches
    default to excluding the known-dead rows (a bare RUC still bypasses the
    filter, see above). NOT legal_status="ACTIVA": that also hid every
    catalogue company with unknown (NULL) situation."""
    repo = _CaptureRepo([])
    chat = CompanySearchChat(FakeLLM(), repo)

    chat.execute("centros de contacto")

    assert repo.last_filter.exclude_defunct is True
    assert repo.last_filter.legal_status is None


def test_genesys_score_is_a_valid_order():
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(
        _StubLLM('{"kind":"sector","q":null,"order_by":"genesys_score"}'), repo
    )

    res = chat.execute("las que más necesiten contact center")

    assert res.filter.order_by == "genesys_score"
    assert res.filter.descending is True  # best fit first
    assert "afinidad con contact center" in res.answer


def test_assets_is_a_valid_order():
    """assets exists in the repo's _ORDERABLE; the chat must not sanitize it
    away (banks/insurers rank by balance sheet, not revenue)."""
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(_StubLLM('{"q":"bancos","order_by":"assets"}'), repo)

    res = chat.execute("bancos por activos")

    assert res.filter.order_by == "assets"
    assert "por activos" in res.answer


def test_city_and_phone_flow_into_filter_and_answer():
    repo = _CaptureRepo([_company()])
    chat = CompanySearchChat(
        _StubLLM(
            '{"kind":"sector","q":"informática","city":"Quito","has_phone":true}'
        ),
        repo,
    )

    res = chat.execute("software en Quito con teléfono")

    assert res.filter.city == "Quito"
    assert res.filter.province is None  # the user never said Pichincha
    assert res.filter.has_phone is True
    assert res.filter.exclude_defunct is True  # sector default
    assert "en Quito" in res.answer
    assert "con teléfono" in res.answer
    assert "sin las empresas en liquidación" in res.answer
