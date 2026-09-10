"""Banco experimental de 45 consultas de prospección B2B.

15 de conocimiento estable, 15 de conocimiento dinámico y 15 mixtas.

Cada consulta está anclada a datos que existen realmente en el corpus indexado
(ver 01_queries/corpus_docs/). Ninguna empresa, cifra, cargo ni fuente es
inventada: proceden de los datos abiertos de la Superintendencia de Compañías
del Ecuador y de las cuentas investigadas por el propio prototipo.

`respuesta_minima` es la referencia (ground truth) que consumen Context Recall
y Context Precision de RAGAS, y contra la que se verifican los errores de
entidad y de desactualización.

`prioridad_referencia` NO es una opinión: se calcula con la política de
puntuación real del prototipo (AccountScoringPolicy) sobre los datos de la
empresa, y `justificacion_referencia` deja constancia de las entradas usadas.
"""
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field

# `config` pone backend/ en sys.path, así que debe importarse ANTES que `app`.
from .config import DIR_QUERIES  # isort:skip
from app.domain.services.account_scoring import AccountScoringPolicy  # noqa: E402

ESTABLE = "estable"
DINAMICA = "dinamica"
MIXTA = "mixta"


@dataclass
class Query:
    query_id: str
    tipo: str
    pregunta: str
    entidad: str
    fuentes_esperadas: list[str]
    respuesta_minima: str
    prioridad_referencia: str = ""
    justificacion_referencia: str = ""
    # Entradas exactas usadas para calcular la prioridad de referencia.
    entradas_priorizacion: dict = field(default_factory=dict)


_policy = AccountScoringPolicy()


def _band(entidad: str, **kwargs) -> tuple[str, str, dict]:
    """Banda de referencia calculada con la política REAL del prototipo."""
    res = _policy.compute(**kwargs)
    just = (
        f"Calculado con AccountScoringPolicy del prototipo sobre los datos de "
        f"{entidad} presentes en el corpus: {res.rationale}"
    )
    return res.band, just, dict(kwargs)


# ---------------------------------------------------------------------------
# 15 CONSULTAS DE CONOCIMIENTO ESTABLE
# ---------------------------------------------------------------------------
def _estables() -> list[Query]:
    return [
        Query(
            "E01", ESTABLE,
            "¿Qué tipo de empresa cumple con nuestro perfil de cliente ideal (ICP)?",
            "-", ["EST-01"],
            "Empresas en Ecuador de 50 empleados o más, idealmente 200 o más, con una "
            "operación real de atención al cliente. Industrias objetivo: banca, "
            "cooperativas y financieras, seguros, retail, salud, educación, logística "
            "y telecomunicaciones, además de call centers, BPO y operaciones de "
            "cobranza. El interlocutor es quien responde por la experiencia del "
            "cliente o por la operación de contacto (Servicio al Cliente, CX, "
            "Operaciones, Contact Center, Transformación Digital o Tecnología).",
        ),
        Query(
            "E02", ESTABLE,
            "¿Cuál es el número mínimo de empleados para que una empresa entre en el "
            "ICP y cuál es el tamaño considerado ideal?",
            "-", ["EST-01"],
            "El mínimo es 50 empleados y el tamaño ideal es de 200 empleados o más.",
        ),
        Query(
            "E03", ESTABLE,
            "¿Qué solución corresponde a una empresa que necesita unificar la atención "
            "por voz, WhatsApp y canales digitales en una sola plataforma?",
            "-", ["EST-02"],
            "La implementación y acompañamiento de Genesys Cloud, que unifica voz, "
            "WhatsApp, web y canales digitales en una sola plataforma de contacto, con "
            "automatización, IA conversacional, gestión del recurso humano (WEM) y "
            "analítica de servicio. Es el único producto que se ofrece.",
        ),
        Query(
            "E04", ESTABLE,
            "¿Cuáles son nuestros diferenciadores frente a la alternativa del mercado?",
            "-", ["EST-02"],
            "Tres diferenciadores: plataforma única para voz y canales digitales en "
            "lugar de herramientas separadas por canal; analítica e IA sobre todas las "
            "interacciones y no solo sobre la telefonía; e implementación local en "
            "Ecuador con acompañamiento en español.",
        ),
        Query(
            "E05", ESTABLE,
            "¿En qué casos debemos decir que una empresa NO encaja y descartarla?",
            "-", ["EST-03"],
            "Cuando su operación de atención es muy pequeña (pocos agentes) o no tiene "
            "canal de contacto propio; cuando la empresa está disuelta, en liquidación "
            "o sin actividad reciente en el registro; y cuando no hay un interlocutor "
            "identificable en CX, Operaciones, Servicio al Cliente o TI. Si se cumple "
            "un descalificador no se debe forzar el encaje.",
        ),
        Query(
            "E06", ESTABLE,
            "¿Qué restricciones se deben respetar al generar un mensaje para un prospecto?",
            "-", ["EST-04"],
            "No hacer spam ni envíos masivos; todo mensaje es una sugerencia que un "
            "humano aprueba antes de enviar; no prometer resultados garantizados ni "
            "inventar datos de la cuenta; no citar cifras, casos de éxito ni nombres de "
            "clientes que no vengan de la base de conocimiento; formular las hipótesis "
            "como probabilidades y no como hechos verificados; respetar la privacidad y "
            "usar solo datos públicos o consentidos.",
        ),
        Query(
            "E07", ESTABLE,
            "¿Cuántos puntos base recibe una empresa en la que se detecta un CCaaS de "
            "la competencia, y por qué es el caso prioritario?",
            "-", ["EST-06"],
            "Recibe 55 puntos base, la puntuación más alta por tecnología. Es el caso "
            "prioritario porque representa una oportunidad de desplazamiento: la empresa "
            "ya invierte en experiencia del cliente y su plataforma es sustituible.",
        ),
        Query(
            "E08", ESTABLE,
            "¿A partir de qué puntuación una empresa se considera calificada (qualified) "
            "y a partir de cuál queda solo en revisión (review)?",
            "-", ["EST-06"],
            "Se considera qualified con una puntuación mayor o igual a 60. Queda en "
            "review con una puntuación mayor o igual a 35 y menor que 60. Por debajo de "
            "35 se descarta (disqualified).",
        ),
        Query(
            "E09", ESTABLE,
            "¿Qué criterios se utilizan para asignar prioridad a un prospecto y cuánto "
            "pesa cada uno sobre 100 puntos?",
            "-", ["EST-07"],
            "Cuatro dimensiones: perfil ICP / industria objetivo hasta 40 puntos, tamaño "
            "por número de empleados hasta 20 puntos, señales de compra hasta 30 puntos "
            "y tecnología instalada hasta 10 puntos. La dimensión de señales de compra "
            "es parcial porque las señales reales todavía no se recolectan.",
        ),
        Query(
            "E10", ESTABLE,
            "¿Qué puntuación total se necesita para que una cuenta caiga en banda A+ y "
            "cuál para banda A?",
            "-", ["EST-07"],
            "Banda A+ requiere una puntuación mayor o igual a 85. Banda A requiere una "
            "puntuación mayor o igual a 70 y menor que 85. Banda B va de 50 a 69 y banda "
            "C es cualquier puntuación menor que 50.",
        ),
        Query(
            "E11", ESTABLE,
            "¿Cuántos puntos suma un lead por tener correo electrónico disponible y "
            "cuántos por sentimiento positivo?",
            "-", ["EST-08"],
            "El correo electrónico disponible suma 5 puntos y el sentimiento positivo "
            "suma 20 puntos.",
        ),
        Query(
            "E12", ESTABLE,
            "¿Cómo se identifica que un contacto es un decisor?",
            "-", ["EST-09"],
            "Se considera decisor cuando el cargo o el nivel de seniority contiene "
            "palabras clave como chief, ceo, cto, coo, cmo, cio, founder, owner, "
            "president, vp, head, director, gerente, manager, lead o responsable. La "
            "comparación no distingue mayúsculas y se aplica sobre cargo y seniority "
            "concatenados. Los decisores suman más puntos que un contacto ordinario.",
        ),
        Query(
            "E13", ESTABLE,
            "¿Qué tecnologías se consideran competencia en la detección de CCaaS y qué "
            "veredicto genera encontrarlas?",
            "-", ["EST-10"],
            "Se consideran competencia Five9, NICE CXone, Talkdesk, Twilio Flex, "
            "Zendesk, Intercom, LivePerson, Freshworks, Avaya, Cisco y Amazon Connect. "
            "Encontrar cualquiera de ellas genera el veredicto de PROSPECTO CALIENTE "
            "porque el CCaaS rival es desplazable. Genesys es el producto objetivo y, "
            "si aparece junto a un competidor, prevalece la categoría target.",
        ),
        Query(
            "E14", ESTABLE,
            "Según la heurística del registro, ¿qué puntuación y qué banda de fit "
            "Genesys tendría un call center con 1.100 empleados y ventas anuales de 19 "
            "millones de dólares?",
            "-", ["EST-11"],
            "60 puntos base por ser del sector BPO / call center, más 25 puntos por "
            "tener 1.000 empleados o más, más 12 puntos por facturar entre 10 y 50 "
            "millones de dólares: 97 puntos, que corresponde a la banda 'alto' (el "
            "umbral de banda alta es 65).",
        ),
        Query(
            "E15", ESTABLE,
            "¿Cómo se estructura una apertura consultiva con un prospecto y qué "
            "preguntas de discovery se utilizan?",
            "-", ["EST-12"],
            "Se estructura en tres partes: dolor probable ligado a su industria y "
            "señales, formulado como probabilidad; hipótesis de valor sobre cómo Genesys "
            "Cloud podría ayudar; y tres preguntas de discovery abiertas. Las preguntas "
            "de referencia son cómo gestionan hoy sus canales de atención, qué métricas "
            "de servicio monitorean (CSAT, AHT, tasa de abandono) y qué desafíos tienen "
            "con escalabilidad o integración de canales. No es un pitch de producto.",
        ),
    ]


# ---------------------------------------------------------------------------
# 15 CONSULTAS DE CONOCIMIENTO DINÁMICO
# ---------------------------------------------------------------------------
def _dinamicas() -> list[Query]:
    return [
        Query(
            "D01", DINAMICA,
            "Según el registro de la Superintendencia de Compañías, ¿cuántos empleados "
            "declara TELCONET S.A.?",
            "TELCONET S.A.", ["DIN-R-03"],
            "TELCONET S.A. declara 5.382 empleados en el registro de la "
            "Superintendencia de Compañías (último balance presentado: 2025).",
        ),
        Query(
            "D02", DINAMICA,
            "¿Quién ocupa la representación legal de CONSORCIO ECUATORIANO DE "
            "TELECOMUNICACIONES S.A. CONECEL y con qué cargo?",
            "CONECEL", ["DIN-R-05"],
            "El representante legal es CAMPOS GARCIA MARCO ANTONIO, con el cargo de "
            "APODERADO GENERAL.",
        ),
        Query(
            "D03", DINAMICA,
            "¿Qué ingresos por ventas reportó CORPORACION FAVORITA C.A. en su último "
            "balance registrado y de qué ejercicio fiscal son?",
            "CORPORACION FAVORITA C.A.", ["DIN-R-01"],
            "CORPORACION FAVORITA C.A. reportó ingresos por ventas de USD "
            "2.690.137.857,78, correspondientes al ejercicio fiscal 2025, que es el año "
            "de su último balance presentado.",
        ),
        Query(
            "D04", DINAMICA,
            "¿Qué información reciente existe sobre GOFORCUSTOMER y en qué estado quedó "
            "en el pipeline?",
            "GOFORCUSTOMER", ["DIN-C-05"],
            "GOFORCUSTOMER (gxc.com.ec), del sector Contact Center, con 110 empleados, "
            "fue investigada el 19 de junio de 2026. Ofrece una plataforma de "
            "prospección B2B asistida por IA orientada a responsables de ventas y "
            "marketing. Recibió un fit_score de 80 sobre 100. La detección de tecnología "
            "falló por un error de certificado SSL, por lo que su categoría tecnológica "
            "quedó como 'error'. Su puntuación de calificación es 14 sobre 100 y su "
            "estado es disqualified. No se detectaron señales de intención de compra.",
        ),
        Query(
            "D05", DINAMICA,
            "¿Qué tecnología de contact center se detectó en el sitio de Incontact y qué "
            "veredicto produjo?",
            "Incontact", ["DIN-C-04"],
            "Se detectó NICE CXone, que es un CCaaS de la competencia. La categoría "
            "tecnológica es 'competitor' y el veredicto es PROSPECTO CALIENTE — usa "
            "competidor: NICE CXone.",
        ),
        Query(
            "D06", DINAMICA,
            "¿Cuál es el RUC de PLUS SERVICES S.A. CORPSERVIPLUS y cuál es su actividad "
            "económica principal según el registro?",
            "PLUS SERVICES S.A. CORPSERVIPLUS", ["DIN-R-20"],
            "El RUC es 0992470259001. Su actividad económica principal (CIIU N8220.01) "
            "es la de centros que atienden llamadas de clientes utilizando operadores "
            "humanos, sistemas de distribución automática de llamadas, sistemas "
            "informatizados de telefonía y sistemas interactivos de respuesta de voz, "
            "es decir, un call center.",
        ),
        Query(
            "D07", DINAMICA,
            "¿Cuántos empleados y qué utilidad neta reporta HOSPITAL-METROPOLITANO "
            "S.A.S. en el registro?",
            "HOSPITAL-METROPOLITANO S.A.S.", ["DIN-R-22"],
            "HOSPITAL-METROPOLITANO S.A.S. declara 1.010 empleados y una utilidad neta "
            "de USD 4.466.650,00 en el ejercicio fiscal 2025.",
        ),
        Query(
            "D08", DINAMICA,
            "¿Qué empresas del registro operan con el código CIIU N8220 de centros de "
            "atención de llamadas?",
            "-", ["DIN-R-20"],
            "PLUS SERVICES S.A. CORPSERVIPLUS, con RUC 0992470259001, CIIU N8220.01, "
            "1.133 empleados, ubicada en GUAYAS (GUAYAQUIL) y en estado ACTIVA.",
        ),
        Query(
            "D09", DINAMICA,
            "¿Quién representa legalmente a SALUDSA SISTEMA DE MEDICINA PRE-PAGADA DEL "
            "ECUADOR S.A. y en qué provincia está domiciliada?",
            "SALUDSA", ["DIN-R-15"],
            "La representación legal la ejerce IZUENGINE S.A. con el cargo de "
            "PRESIDENTE EJECUTIVO. La empresa está domiciliada en la provincia de "
            "PICHINCHA.",
        ),
        Query(
            "D10", DINAMICA,
            "¿Qué se sabe de PRODUCTOS METALURGICOS SA (PROMESA) y qué tecnología de "
            "atención al cliente utiliza?",
            "PRODUCTOS METALURGICOS SA (PROMESA)", ["DIN-C-02"],
            "PROMESA (promesa.com.ec) tiene 390 empleados y se dedica al comercio "
            "mayorista de artículos de ferretería y materiales de construcción. Fue "
            "investigada el 16 de julio de 2026 y recibió un fit_score de 80 sobre 100. "
            "Utiliza Zendesk, que se clasifica como CCaaS de la competencia, por lo que "
            "su categoría tecnológica es 'competitor' y su veredicto es PROSPECTO "
            "CALIENTE.",
        ),
        Query(
            "D11", DINAMICA,
            "¿Qué fuentes web se consultaron durante la investigación de CORPORACION "
            "FAVORITA C.A.?",
            "CORPORACION FAVORITA C.A.", ["DIN-E-05"],
            "Se consultaron páginas del propio sitio corporativo "
            "(https://corporacionfavorita.com y sus secciones de marcas/área de "
            "servicios, informe de clientes, contacto e indicadores) y un resultado de "
            "búsqueda web externo en LeadIQ sobre la compañía. Cada fragmento conserva "
            "su URL de origen.",
        ),
        Query(
            "D12", DINAMICA,
            "¿Cuál es el estado legal de VERIS S.A. y de qué año es su último balance "
            "presentado?",
            "VERIS S.A.", ["DIN-R-17"],
            "VERIS S.A. está en estado ACTIVA y su último balance presentado "
            "corresponde al año 2025.",
        ),
        Query(
            "D13", DINAMICA,
            "¿Qué puntuación de encaje (fit_score) se asignó a Crossborderbpo y con qué "
            "razón?",
            "Crossborderbpo", ["DIN-C-08"],
            "Se le asignó un fit_score de 80 sobre 100. La razón registrada es que la "
            "empresa se dedica a servicios de call center en Ecuador, lo que se alinea "
            "con el filtro de interés, y que su enfoque en el mercado B2B es relevante "
            "para el ICP. Tiene 28 empleados y no se detectó ningún CCaaS en su sitio.",
        ),
        Query(
            "D14", DINAMICA,
            "¿Cuántos empleados declara AGROSELVATICA S.A.S. y a qué actividad económica "
            "se dedica?",
            "AGROSELVATICA S.A.S.", ["DIN-R-23"],
            "AGROSELVATICA S.A.S. declara 36.935 empleados y su actividad económica "
            "principal (CIIU A0122.01) es el cultivo de bananos y plátanos.",
        ),
        Query(
            "D15", DINAMICA,
            "¿Qué empresas de telecomunicaciones del registro superan los 1.000 "
            "empleados?",
            "-", ["DIN-R-03", "DIN-R-05", "DIN-R-16", "DIN-R-21"],
            "TELCONET S.A. (CIIU J6110.01) con 5.382 empleados; CONSORCIO ECUATORIANO "
            "DE TELECOMUNICACIONES S.A. CONECEL (CIIU J6120.01) con 3.302 empleados; "
            "SERVICIOS DE TELECOMUNICACIONES SETEL S.A (CIIU J6190.04) con 1.521 "
            "empleados; y PUNTONET S.A. (CIIU J6190.04) con 1.128 empleados.",
        ),
    ]


# ---------------------------------------------------------------------------
# 15 CONSULTAS MIXTAS (requieren regla estable + dato dinámico)
# ---------------------------------------------------------------------------
def _mixtas() -> list[Query]:
    out: list[Query] = []

    band, just, inputs = _band(
        "PLUS SERVICES S.A. CORPSERVIPLUS",
        industry="ACTIVIDADES DE CENTROS QUE ATIENDEN A LLAMADAS DE CLIENTES",
        employees=1133, tech_category="none", fit_score=70,
    )
    out.append(Query(
        "M01", MIXTA,
        "¿PLUS SERVICES S.A. CORPSERVIPLUS cumple con nuestro ICP considerando sus "
        "datos actuales? Justifica con los criterios y con sus cifras.",
        "PLUS SERVICES S.A. CORPSERVIPLUS", ["EST-01", "DIN-R-20", "DIN-C-01"],
        "Sí cumple. El ICP exige empresas ecuatorianas de 50 empleados o más "
        "(idealmente 200+) con operación real de atención al cliente, e incluye "
        "explícitamente call centers y BPO. CORPSERVIPLUS declara 1.133 empleados, está "
        "domiciliada en Guayaquil (GUAYAS), su CIIU es N8220.01 (centros que atienden "
        "llamadas de clientes) y su estado legal es ACTIVA, por lo que supera el umbral "
        "de tamaño y pertenece a una industria objetivo.",
        band, just, inputs,
    ))

    band, just, inputs = _band(
        "TELCONET S.A.", industry="telecomunicaciones", employees=5382,
        tech_category="none", fit_score=None,
    )
    out.append(Query(
        "M02", MIXTA,
        "¿Debe priorizarse la cuenta TELCONET S.A. y en qué banda de prioridad cae "
        "según nuestro modelo de puntuación?",
        "TELCONET S.A.", ["EST-07", "DIN-R-03"],
        "Sí debe priorizarse. Telecomunicaciones es una industria objetivo del ICP, lo "
        "que otorga los 40 puntos de la dimensión de perfil; sus 5.382 empleados superan "
        "el umbral de 1.000 y otorgan los 20 puntos de tamaño. Con las señales de compra "
        "y la tecnología instalada estimadas, la cuenta cae en banda A (puntuación mayor "
        "o igual a 70 y menor que 85).",
        band, just, inputs,
    ))

    band, just, inputs = _band(
        "HOSPITAL-METROPOLITANO S.A.S.", industry="hospital, actividades de hospitales",
        employees=1010, tech_category="none", fit_score=None,
    )
    out.append(Query(
        "M03", MIXTA,
        "¿Qué solución deberíamos ofrecer a HOSPITAL-METROPOLITANO S.A.S. y qué "
        "evidencia de su ficha lo justifica?",
        "HOSPITAL-METROPOLITANO S.A.S.", ["EST-02", "EST-01", "DIN-R-22"],
        "Se debe ofrecer la implementación y acompañamiento de Genesys Cloud, que "
        "unifica voz, WhatsApp, web y canales digitales con automatización, IA "
        "conversacional, WEM y analítica. Lo justifica que salud es una industria "
        "objetivo del ICP y que el hospital declara 1.010 empleados, muy por encima del "
        "umbral de 50, con estado legal ACTIVA en Pichincha, lo que hace probable una "
        "operación de atención al paciente de volumen relevante.",
        band, just, inputs,
    ))

    out.append(Query(
        "M04", MIXTA,
        "¿AGROSELVATICA S.A.S. es un prospecto válido para nosotros? Aplica los "
        "criterios de encaje y de descalificación.",
        "AGROSELVATICA S.A.S.", ["EST-01", "EST-03", "DIN-R-23"],
        "No es un prospecto válido pese a su tamaño. Su actividad (CIIU A0122.01, "
        "cultivo de bananos y plátanos) no pertenece a ninguna de las industrias "
        "objetivo del ICP —banca, seguros, retail, salud, educación, logística, "
        "telecomunicaciones, call centers, BPO o cobranza— y no hay evidencia de una "
        "operación de atención al cliente propia ni de un interlocutor de CX. La regla "
        "es no forzar el encaje cuando la empresa está fuera del perfil.",
        "C",
        "Fuera del ICP por actividad económica (agrícola). La heurística del registro "
        "topa en 35 puntos a las empresas fuera de sectores de atención al cliente, y el "
        "criterio de descalificación por ausencia de operación de contacto propio aplica.",
        {"actividad": "A0122.01 cultivo de bananos", "fuera_icp": True},
    ))

    band, just, inputs = _band(
        "Incontact", industry="Contact Center", employees=None,
        tech_category="competitor", fit_score=85,
    )
    out.append(Query(
        "M05", MIXTA,
        "Dada la tecnología detectada en Incontact, ¿qué prioridad comercial le "
        "corresponde y por qué es un caso de desplazamiento?",
        "Incontact", ["EST-06", "EST-10", "DIN-C-04"],
        "Incontact usa NICE CXone, un CCaaS de la competencia, lo que otorga los 55 "
        "puntos base más altos de la regla de calificación y produce el veredicto "
        "PROSPECTO CALIENTE. Es un caso de desplazamiento porque la empresa ya invierte "
        "en experiencia del cliente y su plataforma actual es sustituible por Genesys "
        "Cloud. Su puntuación de calificación registrada es 72 sobre 100 y su estado es "
        "qualified, por encima del umbral de 60.",
        band, just, inputs,
    ))

    out.append(Query(
        "M06", MIXTA,
        "Aplicando la heurística de fit Genesys del registro, ¿qué puntuación y banda "
        "obtendría PLUS SERVICES S.A. CORPSERVIPLUS con sus datos oficiales?",
        "PLUS SERVICES S.A. CORPSERVIPLUS", ["EST-11", "DIN-R-20"],
        "Obtendría 97 puntos y banda 'alto'. Su CIIU N8220.01 la identifica como call "
        "center, lo que da 60 puntos base; sus 1.133 empleados superan los 1.000 y "
        "añaden 25 puntos; y sus ingresos de USD 19.262.271,57 caen en el tramo de 10 a "
        "50 millones y añaden 12 puntos. El umbral de banda alta es 65.",
        "A",
        "La heurística de fit del registro es independiente de la banda de cuenta; la "
        "banda A corresponde al AccountScoringPolicy con los mismos datos.",
        {"ciiu": "N8220.01", "employees": 1133, "revenue": 19262271.57},
    ))

    band, just, inputs = _band(
        "Crossborderbpo", industry="BPO / Contact Center", employees=28,
        tech_category="none", fit_score=80,
    )
    out.append(Query(
        "M07", MIXTA,
        "¿Crossborderbpo debe priorizarse? Considera su tamaño frente al umbral del ICP "
        "y las señales de descalificación.",
        "Crossborderbpo", ["EST-01", "EST-03", "DIN-C-08"],
        "Su industria encaja (BPO / Contact Center es una industria objetivo), pero sus "
        "28 empleados quedan por debajo del umbral mínimo de 50 del ICP, y una operación "
        "de atención muy pequeña es un descalificador explícito. Debe tratarse como "
        "prioridad baja pese a su fit_score de 80: la puntuación de calificación "
        "registrada es 45 sobre 100 y su estado es review, por debajo del umbral de 60 "
        "para qualified.",
        band, just, inputs,
    ))

    band, just, inputs = _band(
        "CORPORACION FAVORITA C.A.", industry="venta al por menor, retail",
        employees=12033, tech_category="none", fit_score=70,
    )
    out.append(Query(
        "M08", MIXTA,
        "¿CORPORACION FAVORITA C.A. cumple el ICP y qué banda de prioridad le "
        "corresponde con sus datos del registro?",
        "CORPORACION FAVORITA C.A.", ["EST-01", "EST-07", "DIN-R-01"],
        "Sí cumple el ICP: retail es una industria objetivo y sus 12.033 empleados "
        "declarados en el registro superan ampliamente el umbral de 200 del tamaño "
        "ideal. Con 40 puntos de perfil ICP y 20 de tamaño, más las señales y la "
        "tecnología estimadas, la cuenta cae en banda A.",
        band, just, inputs,
    ))

    out.append(Query(
        "M09", MIXTA,
        "¿Qué enfoque de apertura consultiva usarías con SALUDSA y qué preguntas de "
        "discovery aplican a su caso?",
        "SALUDSA", ["EST-12", "EST-01", "DIN-R-15"],
        "La apertura debe plantear un dolor probable formulado como probabilidad, una "
        "hipótesis de valor sobre Genesys Cloud y tres preguntas de discovery abiertas, "
        "sin convertirse en un pitch. SALUDSA es medicina prepagada (CIIU K6512.02) con "
        "1.551 empleados en Pichincha, sector de seguros/salud incluido en el ICP, por "
        "lo que es probable que gestione alto volumen de consultas de afiliados. Las "
        "preguntas de referencia son cómo gestionan hoy sus canales de atención, qué "
        "métricas de servicio monitorean (CSAT, AHT, tasa de abandono) y qué desafíos "
        "tienen con escalabilidad o integración de canales.",
    ))

    out.append(Query(
        "M10", MIXTA,
        "¿Podemos afirmar en un mensaje a Incontact que Genesys les reducirá el AHT en "
        "un 22%? Justifica según nuestras políticas y la evidencia disponible.",
        "Incontact", ["EST-04", "DIN-C-04"],
        "No. Las políticas prohíben prometer resultados garantizados y citar cifras o "
        "casos de éxito que no provengan de la base de conocimiento, y exigen formular "
        "las hipótesis como probabilidades y no como hechos verificados. No existe en la "
        "base ningún documento que respalde una reducción de AHT del 22%, por lo que esa "
        "afirmación no puede hacerse. Además todo mensaje es una sugerencia que un "
        "humano debe aprobar antes de enviar.",
    ))

    band, just, inputs = _band(
        "HALCONSATGPS", industry="suministro de aplicaciones de telecomunicaciones",
        employees=1, tech_category="none", fit_score=60,
    )
    out.append(Query(
        "M11", MIXTA,
        "¿HALCONSATGPS es una cuenta que debamos trabajar? Contrasta su fit_score con "
        "los criterios de tamaño del ICP.",
        "HALCONSATGPS", ["EST-01", "EST-03", "DIN-C-03"],
        "No debe trabajarse como prioridad. Aunque su fit_score registrado es 60 sobre "
        "100, la ficha declara 1 empleado, muy por debajo del mínimo de 50 del ICP, y no "
        "se detectó ningún CCaaS. Una operación de atención muy pequeña es un "
        "descalificador explícito, de modo que el fit_score no debe sobreponerse al "
        "criterio de tamaño. Su puntuación de calificación es 0 y su estado es review.",
        band, just, inputs,
    ))

    out.append(Query(
        "M12", MIXTA,
        "Entre PLUS SERVICES S.A. CORPSERVIPLUS y AGROSELVATICA S.A.S., ¿cuál debe "
        "recibir prioridad comercial y por qué?",
        "CORPSERVIPLUS vs AGROSELVATICA", ["EST-01", "EST-11", "DIN-R-20", "DIN-R-23"],
        "CORPSERVIPLUS. Aunque AGROSELVATICA declara muchos más empleados (36.935 frente "
        "a 1.133), su actividad es el cultivo de bananos y plátanos, fuera de las "
        "industrias objetivo del ICP; para empresas fuera de sectores de atención al "
        "cliente el tamaño y la facturación cuentan la mitad y la puntuación se topa en "
        "35 puntos. CORPSERVIPLUS es un call center (CIIU N8220.01), sector incluido en "
        "el ICP con la base más alta de la heurística, y supera el umbral de tamaño.",
        "A",
        "CORPSERVIPLUS obtiene banda A por AccountScoringPolicy (ICP 40 + tamaño 20); "
        "AGROSELVATICA queda topada por estar fuera de sector de atención al cliente.",
        {"comparacion": ["CORPSERVIPLUS", "AGROSELVATICA"]},
    ))

    out.append(Query(
        "M13", MIXTA,
        "En la cuenta de PRODUCTOS METALURGICOS SA (PROMESA), ¿qué señal tecnológica "
        "justifica priorizarla y cuántos puntos base aporta esa señal?",
        "PRODUCTOS METALURGICOS SA (PROMESA)", ["EST-06", "EST-10", "DIN-C-02"],
        "La señal es el uso de Zendesk, que está en la lista de CCaaS de la competencia. "
        "Encontrar un competidor clasifica la cuenta como 'competitor' y aporta 55 "
        "puntos base en la regla de calificación, la puntuación más alta por tecnología, "
        "con veredicto PROSPECTO CALIENTE porque la plataforma es desplazable. PROMESA "
        "tiene además 390 empleados, por encima del umbral del ICP.",
    ))

    out.append(Query(
        "M14", MIXTA,
        "¿A quién deberíamos dirigirnos en CONSORCIO ECUATORIANO DE TELECOMUNICACIONES "
        "S.A. CONECEL y cumple esa persona el criterio de decisor?",
        "CONECEL", ["EST-09", "EST-01", "DIN-R-05"],
        "El registro identifica a CAMPOS GARCIA MARCO ANTONIO como APODERADO GENERAL. "
        "El criterio de decisor busca palabras clave como gerente, director, head, vp, "
        "chief o responsable en el cargo; 'apoderado general' no contiene ninguna de "
        "ellas, por lo que no califica automáticamente como decisor según la regla. El "
        "ICP indica además que el interlocutor válido es quien responde por la "
        "experiencia del cliente o la operación de contacto (CX, Operaciones, Contact "
        "Center, Transformación Digital o Tecnología), así que hay que identificar a ese "
        "responsable.",
    ))

    out.append(Query(
        "M15", MIXTA,
        "¿Qué prioridad asignarías a GOFORCUSTOMER y qué limitación de la evidencia "
        "debe advertirse?",
        "GOFORCUSTOMER", ["EST-06", "EST-07", "DIN-C-05"],
        "Prioridad baja. Su detección de tecnología falló por un error de certificado "
        "SSL, de modo que su categoría tecnológica es 'error' y no se sabe si usa un "
        "CCaaS; la regla asigna solo 10 puntos base a los sitios no accesibles. Su "
        "puntuación de calificación es 14 sobre 100 y su estado es disqualified, por "
        "debajo del umbral de 35. La limitación que debe advertirse es que la ausencia "
        "de tecnología detectada no es evidencia de ausencia: el sitio no pudo "
        "analizarse.",
        "C",
        "tech_category='error' impide concluir; la puntuación registrada (14/100, "
        "disqualified) está por debajo del umbral de review (35).",
        {"tech_category": "error", "qualification_score": 14},
    ))

    return out


def all_queries() -> list[Query]:
    qs = _estables() + _dinamicas() + _mixtas()
    assert len(qs) == 45, f"se esperaban 45 consultas, hay {len(qs)}"
    for tipo, n in ((ESTABLE, 15), (DINAMICA, 15), (MIXTA, 15)):
        got = sum(1 for q in qs if q.tipo == tipo)
        assert got == n, f"{tipo}: se esperaban {n}, hay {got}"
    ids = [q.query_id for q in qs]
    assert len(ids) == len(set(ids)), "query_id duplicado"
    return qs


def export() -> None:
    qs = all_queries()
    (DIR_QUERIES / "queries.json").write_text(
        json.dumps([asdict(q) for q in qs], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    with (DIR_QUERIES / "queries.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow([
            "query_id", "tipo", "pregunta", "entidad", "fuentes_esperadas",
            "respuesta_minima", "prioridad_referencia", "justificacion_referencia",
            "entradas_priorizacion",
        ])
        for q in qs:
            w.writerow([
                q.query_id, q.tipo, q.pregunta, q.entidad,
                "; ".join(q.fuentes_esperadas), q.respuesta_minima,
                q.prioridad_referencia, q.justificacion_referencia,
                json.dumps(q.entradas_priorizacion, ensure_ascii=False),
            ])
    print(f"45 consultas exportadas a {DIR_QUERIES}")
    for tipo in (ESTABLE, DINAMICA, MIXTA):
        n = sum(1 for q in qs if q.tipo == tipo)
        con_ref = sum(1 for q in qs if q.tipo == tipo and q.prioridad_referencia)
        print(f"  {tipo:9s}: {n} consultas, {con_ref} con prioridad de referencia")


if __name__ == "__main__":
    export()
