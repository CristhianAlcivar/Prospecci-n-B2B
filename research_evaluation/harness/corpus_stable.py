"""Corpus de CONOCIMIENTO ESTABLE.

Los documentos NO se escriben a mano: se generan a partir de los objetos reales
del prototipo (`commercial_context.yaml`, `CompanyQualificationPolicy`,
`AccountScoringPolicy`, `LeadScoringPolicy`, `SIGNATURES`, `genesys_fit`,
`is_decision_maker`). Así el corpus no puede desviarse de las reglas que el
sistema aplica de verdad: si cambia el código, cambia el documento.

Este es el conocimiento que el artículo asigna a CAG: productos y servicios,
ICP, reglas de calificación, políticas y guiones — cambia con poca frecuencia.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.config.settings import get_settings
from app.domain.services.account_scoring import AccountScoringConfig
from app.domain.services.company_qualification import (
    _DECISION_MAKER,
    QualificationConfig,
)
from app.domain.services.genesys_fit import _ALTO, _MEDIO, _SECTORS
from app.domain.services.scoring_policy import ScoringConfig
from app.infrastructure.context.yaml_context import YamlCommercialContext
from app.infrastructure.tech_detection.signatures import SIGNATURES, STACK_SIGNATURES


@dataclass(frozen=True)
class CorpusDoc:
    doc_id: str
    title: str
    doc_type: str  # playbook | offer | company | other
    knowledge_class: str  # estable | dinamico
    source: str  # de dónde sale realmente el contenido
    content: str


def _cag():
    return YamlCommercialContext(get_settings().cag_config_path).get()


def build_stable_docs() -> list[CorpusDoc]:
    cag = _cag()
    q = QualificationConfig()
    a = AccountScoringConfig()
    s = ScoringConfig.from_mapping(cag.scoring_rules)
    docs: list[CorpusDoc] = []

    # --- EST-01 ICP -----------------------------------------------------
    docs.append(CorpusDoc(
        "EST-01", "Perfil de Cliente Ideal (ICP)", "playbook", "estable",
        "backend/app/config/commercial_context.yaml → icp, icp_keywords",
        "PERFIL DE CLIENTE IDEAL (ICP) DE SETEINFO\n\n"
        f"{cag.icp.strip()}\n\n"
        "Criterios explícitos que definen si una empresa cumple el ICP:\n"
        "- País: Ecuador.\n"
        "- Tamaño mínimo: 50 empleados. Tamaño ideal: 200 empleados o más.\n"
        "- Debe tener una operación real de atención al cliente.\n"
        "- Industrias objetivo: banca, cooperativas y financieras, seguros, retail, "
        "salud, educación, logística, telecomunicaciones, call centers, BPO y "
        "operaciones de cobranza.\n"
        "- Interlocutor válido: quien responde por la experiencia del cliente o por la "
        "operación de contacto (gerencia de Servicio al Cliente, CX, Operaciones, "
        "Contact Center, Transformación Digital o Tecnología).\n\n"
        "Palabras clave que señalan encaje con el ICP: "
        + ", ".join(cag.icp_keywords) + ".",
    ))

    # --- EST-02 Oferta --------------------------------------------------
    docs.append(CorpusDoc(
        "EST-02", "Oferta: Genesys Cloud y diferenciadores", "offer", "estable",
        "backend/app/config/commercial_context.yaml → offer, differentiators",
        "OFERTA COMERCIAL DE SETEINFO\n\n"
        f"{cag.offer.strip()}\n\n"
        "Diferenciadores frente a la alternativa:\n"
        + "\n".join(f"- {d}" for d in cag.differentiators)
        + "\n\nLa solución que Seteinfo ofrece a una empresa con necesidad de "
        "atención al cliente multicanal es la implementación y acompañamiento de "
        "Genesys Cloud. No se ofrecen otros productos.",
    ))

    # --- EST-03 Descalificadores ---------------------------------------
    docs.append(CorpusDoc(
        "EST-03", "Señales de NO encaje (descalificadores)", "playbook", "estable",
        "backend/app/config/commercial_context.yaml → disqualifiers",
        "CUÁNDO DECIR QUE UNA EMPRESA NO ENCAJA\n\n"
        "Una cuenta se descarta (o se marca como no prioritaria) cuando presenta "
        "cualquiera de estas señales:\n"
        + "\n".join(f"- {d}" for d in cag.disqualifiers)
        + "\n\nRegla de uso: si se cumple un descalificador, NO se debe forzar el "
        "encaje ni construir una hipótesis de dolor artificial. Un modelo al que se "
        "le pide encontrar un dolor siempre encuentra uno, incluso en cuentas que "
        "deberíamos soltar.",
    ))

    # --- EST-04 Políticas ----------------------------------------------
    docs.append(CorpusDoc(
        "EST-04", "Políticas de uso de datos, contacto y generación de mensajes",
        "playbook", "estable",
        "backend/app/config/commercial_context.yaml → constraints",
        "POLÍTICAS Y RESTRICCIONES OPERATIVAS\n\n"
        + "\n".join(f"- {c}" for c in cag.constraints)
        + "\n\nEstas restricciones aplican a TODA respuesta generada por el sistema, "
        "sin excepción, y son de cumplimiento obligatorio antes de cualquier "
        "consideración comercial.",
    ))

    # --- EST-05 Tono ----------------------------------------------------
    docs.append(CorpusDoc(
        "EST-05", "Tono de marca y estilo de comunicación", "playbook", "estable",
        "backend/app/config/commercial_context.yaml → brand_tone, languages",
        "TONO DE MARCA DE SETEINFO\n\n"
        f"{cag.brand_tone.strip()}\n\n"
        f"Idioma de toda comunicación con el prospecto: {', '.join(cag.languages)} "
        "(español neutro de Ecuador).\n"
        "Una conversación se abre con una hipótesis de negocio, nunca con un pitch "
        "de producto.",
    ))

    # --- EST-06 Reglas de calificación de empresa -----------------------
    docs.append(CorpusDoc(
        "EST-06", "Reglas de calificación de una empresa (0-100)", "playbook", "estable",
        "backend/app/domain/services/company_qualification.py → QualificationConfig",
        "REGLAS DE CALIFICACIÓN DE EMPRESA\n\n"
        "La puntuación de calificación de una empresa se calcula de forma "
        "determinista sumando cuatro componentes, con tope en 100:\n\n"
        "1) Puntos base por tecnología CX detectada en su sitio web:\n"
        f"   - Usa un CCaaS de la competencia (Five9, NICE, Talkdesk, ...): +{q.competitor} puntos. "
        "Es el caso principal: oportunidad de desplazamiento.\n"
        f"   - No se detecta ningún CCaaS (greenfield): +{q.none} puntos.\n"
        f"   - Ya usa Genesys (nuestro producto): +{q.target} puntos. Es expansión, no venta nueva, "
        "por eso es la prioridad más baja.\n"
        f"   - El sitio no fue accesible: +{q.error} puntos.\n\n"
        f"2) Contactos identificados: +{q.per_contact} puntos por contacto, con tope de "
        f"{q.max_contact_points} puntos.\n\n"
        f"3) Decisores identificados: +{q.per_decision_maker} puntos por decisor, con tope de "
        f"{q.max_decision_maker_points} puntos.\n\n"
        f"4) Ajuste por investigación con IA (fit_score de 0 a 100): mueve la puntuación "
        f"±{q.max_fit_points} puntos alrededor de un valor neutro de 50. La investigación refina "
        "la puntuación pero nunca la domina.\n\n"
        "Estados resultantes según la puntuación total:\n"
        f"   - qualified (calificada): puntuación mayor o igual a {q.qualified_at}.\n"
        f"   - review (a revisar): puntuación mayor o igual a {q.review_at} y menor que {q.qualified_at}.\n"
        f"   - disqualified (descartada): puntuación menor que {q.review_at}.",
    ))

    # --- EST-07 Scoring de cuenta y bandas ------------------------------
    docs.append(CorpusDoc(
        "EST-07", "Modelo de puntuación de cuenta y bandas A+/A/B/C", "playbook", "estable",
        "backend/app/domain/services/account_scoring.py → AccountScoringConfig",
        "MODELO DE PUNTUACIÓN DE CUENTA (BUYER READINESS)\n\n"
        "La puntuación de una cuenta se reparte en cuatro dimensiones sobre un total "
        "de 100 puntos:\n"
        f"   - Perfil ICP / industria objetivo: hasta {a.max_icp} puntos.\n"
        f"   - Tamaño (número de empleados): hasta {a.max_size} puntos.\n"
        f"   - Señales de compra: hasta {a.max_signals} puntos.\n"
        f"   - Tecnología instalada (Genesys o competencia): hasta {a.max_tech} puntos.\n\n"
        "Detalle de la dimensión de tamaño (empleados):\n"
        f"   - 1000 empleados o más: {a.max_size} puntos.\n"
        "   - Entre 200 y 999 empleados: 18 puntos.\n"
        "   - Entre 50 y 199 empleados: 14 puntos (50 es el umbral del ICP).\n"
        "   - Menos de 50 empleados: 6 puntos.\n"
        "   - Número de empleados desconocido: 8 puntos.\n\n"
        "Detalle de la dimensión de perfil ICP:\n"
        f"   - Industria o actividad dentro del ICP: {a.max_icp} puntos.\n"
        "   - Industria conocida pero fuera del objetivo: 12 puntos.\n"
        "   - Industria desconocida: 16 puntos (neutro, para no penalizar de más).\n\n"
        "Bandas de prioridad comercial según la puntuación total:\n"
        f"   - Banda A+: puntuación mayor o igual a {a.a_plus_at}.\n"
        f"   - Banda A: puntuación mayor o igual a {a.a_at} y menor que {a.a_plus_at}.\n"
        f"   - Banda B: puntuación mayor o igual a {a.b_at} y menor que {a.a_at}.\n"
        f"   - Banda C: puntuación menor que {a.b_at}.\n\n"
        "Nota operativa: la dimensión de señales de compra es PARCIAL. Las señales "
        "reales (contrataciones, expansión, lanzamientos) todavía no se recolectan, y "
        "por ahora se estiman a partir de la tecnología instalada y del fit de IA.",
    ))

    # --- EST-08 Scoring de lead ----------------------------------------
    docs.append(CorpusDoc(
        "EST-08", "Modelo de puntuación de un lead (persona)", "playbook", "estable",
        "backend/app/domain/services/scoring_policy.py + scoring_rules del CAG",
        "MODELO DE PUNTUACIÓN DE UN LEAD (PERSONA)\n\n"
        "La puntuación de una persona se calcula sumando señales independientes:\n"
        f"   - Marcado como relevante: +{s.relevant_yes:g}. Relevancia desconocida: "
        f"+{s.relevant_unknown:g}. No relevante: 0.\n"
        f"   - Sentimiento positivo: +{s.sentiment_positive:g}; neutro: +{s.sentiment_neutral:g}; "
        f"negativo: {s.sentiment_negative:g}; desconocido: +{s.sentiment_unknown:g}.\n"
        f"   - Interacción por comentario: +{s.engagement_comment:g}; por repost: "
        f"+{s.engagement_repost:g}; por reacción o like: +{s.engagement_reaction:g}.\n"
        f"   - Correo electrónico disponible: +{s.email_bonus:g}.\n"
        f"   - Completitud del enriquecimiento: hasta +{s.enrichment_weight:g} (proporcional).\n"
        f"   - Relevancia temática: hasta +{s.topic_weight:g} (proporcional).\n"
        "   - Antigüedad/seniority del cargo: "
        + "; ".join(f"{k}: +{v:g}" for k, v in s.seniority_points.items())
        + f"; cualquier otro cargo: +{s.seniority_default:g}.\n\n"
        "Los pesos de relevancia, sentimiento, comentario y correo se pueden "
        "sobrescribir desde el contexto comercial estático (CAG).",
    ))

    # --- EST-09 Decisores ----------------------------------------------
    docs.append(CorpusDoc(
        "EST-09", "Criterios para identificar a un decisor", "playbook", "estable",
        "backend/app/domain/services/company_qualification.py → is_decision_maker",
        "CÓMO SE IDENTIFICA A UN DECISOR\n\n"
        "Un contacto se considera decisor cuando su cargo o su nivel de seniority "
        "contiene alguna de estas palabras clave:\n"
        + ", ".join(_DECISION_MAKER)
        + ".\n\nLa comparación no distingue mayúsculas ni minúsculas y se aplica "
        "sobre el cargo y el seniority concatenados. Los decisores suman más puntos "
        "que un contacto ordinario en la calificación de la empresa.",
    ))

    # --- EST-10 Detección de tecnología --------------------------------
    target = [t for t, (c, _) in SIGNATURES.items() if c == "target"]
    competitors = [t for t, (c, _) in SIGNATURES.items() if c == "competitor"]
    docs.append(CorpusDoc(
        "EST-10", "Detección de tecnología CX: producto objetivo vs. competencia",
        "playbook", "estable",
        "backend/app/infrastructure/tech_detection/signatures.py → SIGNATURES",
        "DETECCIÓN DE TECNOLOGÍA DE CONTACT CENTER (CCaaS)\n\n"
        "El sistema analiza el HTML público del sitio web de la empresa y busca "
        "firmas de tecnología. Las categorías son tres:\n\n"
        f"- 'target' (el producto que vendemos): {', '.join(target)}. "
        "Veredicto: ya es cliente, la oportunidad es de expansión.\n"
        f"- 'competitor' (CCaaS rival, el prospecto más caliente porque es "
        f"desplazable): {', '.join(competitors)}. "
        "Veredicto: PROSPECTO CALIENTE.\n"
        "- 'none' (no se detecta ningún CCaaS): prospecto frío, hay que revisar.\n\n"
        "Si se detectan a la vez el producto objetivo y un competidor, prevalece "
        "'target'.\n\n"
        "Además se detecta el stack general (no forma parte del veredicto CCaaS): "
        + ", ".join(STACK_SIGNATURES.keys()) + ".",
    ))

    # --- EST-11 Heurística de fit por sector del registro ---------------
    sector_lines = []
    for label, base, cx, _keys in _SECTORS:
        sector_lines.append(
            f"   - {label}: base {base} puntos"
            + (" (sector de atención al cliente)" if cx else "")
        )
    docs.append(CorpusDoc(
        "EST-11", "Heurística de fit Genesys por sector del registro mercantil",
        "playbook", "estable",
        "backend/app/domain/services/genesys_fit.py → score_genesys_fit",
        "HEURÍSTICA DE FIT GENESYS A PARTIR DE DATOS DEL REGISTRO (SUPERCÍAS)\n\n"
        "Se estima la probabilidad (0-100) de que una empresa necesite un contact "
        "center, usando solo actividad CIIU, número de empleados y facturación. Es "
        "determinista y no requiere llamadas externas.\n\n"
        "Puntos base por sector detectado:\n"
        + "\n".join(sector_lines)
        + "\n   - Cualquier otro sector: base 12 puntos (no es sector de atención).\n\n"
        "Puntos adicionales por número de empleados: 1000 o más: +25; 500-999: +20; "
        "200-499: +15; 50-199: +10; 10-49: +5; menos de 10: +2.\n\n"
        "Puntos adicionales por facturación anual: 50 millones USD o más: +15; "
        "10-50 millones: +12; 5-10 millones: +8; 1-5 millones: +5; menos de 1 millón: +2.\n\n"
        "Si la empresa NO pertenece a un sector de atención al cliente, el tamaño y "
        "la facturación cuentan la mitad y la puntuación total se topa en 35 puntos: "
        "una minera grande no es comprador de CCaaS.\n\n"
        "Bandas resultantes: "
        f"'alto' si la puntuación es mayor o igual a {_ALTO}; "
        f"'medio' si es mayor o igual a {_MEDIO} y menor que {_ALTO}; "
        f"'bajo' si es menor que {_MEDIO}.\n\n"
        "El código CIIU N8220 (centros de atención de llamadas) identifica a un call "
        "center de forma exacta y manda sobre el texto de la actividad.",
    ))

    # --- EST-12 Guion de apertura ---------------------------------------
    docs.append(CorpusDoc(
        "EST-12", "Guion de apertura consultiva y preguntas de discovery",
        "playbook", "estable",
        "backend/app/application/agents/consultive_agent.py → estructura y plantilla",
        "GUION DE APERTURA CONSULTIVA\n\n"
        "Toda apertura de conversación con un prospecto se estructura en tres partes:\n"
        "1) Dolor probable: el problema de negocio en atención al cliente que es "
        "probable que tenga, ligado a su industria y a sus señales. Se formula como "
        "probabilidad ('es probable que...'), nunca como hecho verificado.\n"
        "2) Hipótesis de valor: cómo Genesys Cloud podría ayudar concretamente.\n"
        "3) Tres preguntas de discovery abiertas y específicas de la cuenta.\n\n"
        "Preguntas de discovery de referencia:\n"
        "   - ¿Cómo gestionan hoy sus canales de atención (voz, WhatsApp, web, redes)?\n"
        "   - ¿Qué métricas de servicio monitorean (CSAT, AHT, tasa de abandono)?\n"
        "   - ¿Qué desafíos tienen con escalabilidad o con la integración de canales?\n\n"
        "Reglas del guion: no es un pitch de producto; no se citan cifras, casos de "
        "éxito ni nombres de clientes que no provengan de la base de conocimiento; "
        "si no hay conocimiento interno recuperado para la cuenta, la hipótesis de "
        "valor se mantiene genérica y no se citan casos ni cifras.",
    ))

    return docs
