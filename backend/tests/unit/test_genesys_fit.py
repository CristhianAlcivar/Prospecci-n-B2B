"""Unit tests for the Genesys-need heuristic.

Sectores con contact center de alto volumen (banca, BPO, seguros, telco,
retail masivo) puntúan alto; el tamaño escala la necesidad; las empresas fuera
de un sector de atención al cliente quedan topadas aunque sean grandes.
"""
from __future__ import annotations

from app.domain.services.genesys_fit import score_genesys_fit


def test_bank_is_high():
    f = score_genesys_fit(
        activity="Actividades de intermediación monetaria (bancos)",
        employees=3500,
        revenue=80_000_000,
    )
    assert f.tier == "alto"
    assert f.score >= 90
    assert "Banca" in f.sector


def test_call_center_is_high():
    f = score_genesys_fit(
        activity="Actividades de centros de llamadas", employees=1200, revenue=12_000_000
    )
    assert f.tier == "alto"
    assert "Call center" in f.sector


def test_official_ecuador_call_center_text_is_high():
    # PLUS SERVICES-like: la actividad CIIU oficial de Ecuador (N8220.01) no
    # dice "call center" en la actividad principal — dice "centros que
    # atienden a llamadas de clientes" (el "(CALL - CENTER)" del final queda
    # cortado por _primary_activity). El mejor call center ACTIVA del país
    # (1.133 empleados, US$19,2M) puntuaba 30/bajo; debe ser tier alto.
    f = score_genesys_fit(
        activity=(
            "ACTIVIDADES DE CENTROS QUE ATIENDEN A LLAMADAS DE CLIENTES "
            "UTILIZANDO OPERADORES HUMANOS, SISTEMAS DE DISTRIBUCIÓN "
            "AUTOMÁTICA DE LLAMADAS, SISTEMAS INFORMATIZADOS DE TELEFONÍA, "
            "SISTEMAS INTERACTIVOS DE RESPUESTA DE VOZ O MÉTODOS SIMILARES "
            "PARA RECIBIR PEDIDOS, PROPORCIONAR INFORMACIÓN SOBRE PRODUCTOS, "
            "RESPONDER A SOLICITUDES DE ASISTENCIA DE LOS CLIENTES O ATENDER "
            "RECLAMACIONES (CALL - CENTER)."
        ),
        employees=1133,
        revenue=19_262_271.57,
    )
    assert f.tier == "alto"
    assert f.score >= 90
    assert "Call center" in f.sector


def test_official_ecuador_telemarketing_text_is_call_center():
    # Texto CIIU oficial N8220.02 (telemercadeo), verbatim de la BD: tampoco
    # contiene "telemercadeo" ni "telemarketing".
    f = score_genesys_fit(
        activity=(
            "ACTIVIDADES DE CENTROS QUE REALIZAN LLAMADAS, USANDO TÉCNICAS "
            "SIMILARES, PARA VENDER O PROMOCIONAR BIENES O SERVICIOS A "
            "CLIENTES POTENCIALES, REALIZAR ESTUDIOS DE MERCADO O ENCUESTAS "
            "DE OPINIÓN PÚBLICA Y ACTIVIDADES SIMILARES PARA LOS CLIENTES."
        ),
        employees=300,
        revenue=2_000_000.0,
    )
    assert "Call center" in f.sector
    assert f.tier == "alto"


def test_official_ecuador_debt_collection_text_is_bpo():
    # Texto CIIU oficial N8291.01 (cobranzas), verbatim de la BD: dice "cobro
    # de cantidades adeudadas", nunca "cobranza". Las cobranzas operan por
    # teléfono → sector BPO/call center.
    f = score_genesys_fit(
        activity=(
            "ACTIVIDADES DE COBRO DE CANTIDADES ADEUDADAS Y ENTREGA DE ESOS "
            "FONDOS A LOS CLIENTES, COMO SERVICIOS DE COBRO DE DEUDAS O "
            "FACTURAS."
        ),
        employees=120,
        revenue=1_500_000.0,
    )
    assert "Call center" in f.sector


def test_ciiu_n8220_code_is_exact_signal_without_text():
    # El código CIIU manda: aunque la actividad falte por completo, N8220.xx
    # es call center por definición (581 filas de la BD traen el código; unas
    # 100 no traen el texto).
    f = score_genesys_fit(
        activity=None, employees=1133, revenue=19_262_271.57, ciiu="N8220.01"
    )
    assert f.tier == "alto"
    assert f.score >= 90
    assert "Call center" in f.sector


def test_ciiu_telemarketing_subclass_and_bare_code_count():
    assert "Call center" in score_genesys_fit(
        activity=None, employees=None, revenue=None, ciiu="N8220.02"
    ).sector
    # Forma sin letra de sección, por si otra fuente la trae así.
    assert "Call center" in score_genesys_fit(
        activity=None, employees=None, revenue=None, ciiu="8220"
    ).sector


def test_non_call_center_ciiu_changes_nothing():
    # Un código ajeno no infla: la minera sigue topada, y el default (sin
    # ciiu) mantiene intactos a los callers existentes (p. ej. el serializer).
    f = score_genesys_fit(
        activity="Extracción de minerales metalíferos",
        employees=1800,
        revenue=90_000_000,
        ciiu="B0710.01",
    )
    assert f.tier == "bajo"
    assert f.score <= 35


def test_accents_are_ignored_in_matching():
    # Con acentos en la actividad debe detectar el mismo sector.
    f = score_genesys_fit(activity="Telecomunicaciones móviles", employees=900, revenue=60_000_000)
    assert f.sector == "Telecomunicaciones"
    assert f.tier == "alto"


def test_large_non_cx_company_is_capped():
    # Una minera grande no es comprador de contact center: aunque tenga miles
    # de empleados y mucha facturación, su score queda topado.
    f = score_genesys_fit(
        activity="Extracción de minerales metalíferos", employees=1800, revenue=90_000_000
    )
    assert f.tier == "bajo"
    assert f.score <= 35


def test_cx_sector_beats_non_cx_at_same_scale():
    bank = score_genesys_fit(activity="banco", employees=200, revenue=10_000_000).score
    miner = score_genesys_fit(
        activity="extracción de minerales", employees=200, revenue=10_000_000
    ).score
    assert bank > miner


def test_score_is_bounded_and_safe_without_data():
    f = score_genesys_fit(activity=None, employees=None, revenue=None)
    assert 0 <= f.score <= 100
    assert f.tier == "bajo"


def test_ciiu_code_identifies_the_sector_when_the_text_does_not():
    """Claro/Movistar are filed as "operación… del acceso a servicios de
    transmisión": no telecom keyword, so only the J61 code can place them."""
    text = "ACTIVIDADES DE OPERACIÓN, MANTENIMIENTO O FACILITACIÓN DEL ACCESO A SERVICIOS DE TRANSMISIÓN DE VOZ"
    by_text = score_genesys_fit(activity=text, employees=3302, revenue=900_000_000.0)
    by_code = score_genesys_fit(
        activity=text, employees=3302, revenue=900_000_000.0, ciiu="J6120.01"
    )
    assert by_text.tier == "bajo"
    assert by_code.sector == "Telecomunicaciones" and by_code.tier == "alto"
