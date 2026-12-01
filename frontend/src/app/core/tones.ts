/**
 * Única fuente del SIGNIFICADO del color en la app ("Color con intención").
 *
 * Las páginas no eligen colores: piden la clase de una etapa, una banda, una
 * puntuación o un tipo de actividad aquí, y `styles.scss` define qué pinta esa
 * clase (`.badge.stage-*`, `.badge.band-*`, `.tone-*`, `.av-*`…). Así "A" es
 * siempre cobalto, "alto" nunca es rojo y el rojo queda para vencido/error.
 * El color nunca va solo: quien lo usa muestra también la etiqueta o un icono.
 */

/** Tonos semánticos de la paleta (clase `.tone-<tono>`). */
export type Tone = 'primary' | 'pos' | 'warn' | 'neg' | 'info' | 'signal' | 'neutral';

/** Claves de etapa del proceso comercial (las mismas que manda el API). */
export const STAGE_KEYS = [
  'descubrimiento',
  'calificacion',
  'contacto',
  'reunion',
  'propuesta',
  'negociacion',
  'ganada',
  'perdida',
] as const;
export type StageKey = (typeof STAGE_KEYS)[number];

/** Colores de cada etapa (espejo de los tokens `--stage-*` de styles.scss; útil para gráficos inline). */
export const STAGE_COLORS: Record<StageKey, { text: string; bg: string; solid: string }> = {
  descubrimiento: { text: '#4f46e5', bg: '#eeecff', solid: '#635bff' },
  calificacion: { text: '#1d4ed8', bg: '#eff4ff', solid: '#3b82f6' },
  contacto: { text: '#0f766e', bg: '#e6f7f4', solid: '#14b8a6' },
  reunion: { text: '#7e22ce', bg: '#f6edff', solid: '#a855f7' },
  propuesta: { text: '#b45309', bg: '#fff7e8', solid: '#d97706' },
  negociacion: { text: '#c2410c', bg: '#fff2ea', solid: '#ea580c' },
  ganada: { text: '#4a6b00', bg: '#f0fbcb', solid: '#7cb305' },
  perdida: { text: '#475467', bg: '#f2f4f7', solid: '#98a2b3' },
};

const isStage = (k: string | null | undefined): k is StageKey =>
  !!k && (STAGE_KEYS as readonly string[]).includes(k);

/** Clase de color de una etapa: `stage-<clave>`; una clave desconocida queda neutra (`gray`). */
export function stageClass(stage: string | null | undefined): string {
  return isStage(stage) ? `stage-${stage}` : 'gray';
}

// --- Bandas de cuenta ----------------------------------------------------------

export type BandKey = 'aplus' | 'a' | 'b' | 'c';

/** "A+" → aplus, "A" → a, "B" → b, "C" → c; sin banda o desconocida → null. */
export function bandKey(band: string | null | undefined): BandKey | null {
  const b = (band ?? '').trim().toUpperCase();
  return b === 'A+' ? 'aplus' : b === 'A' ? 'a' : b === 'B' ? 'b' : b === 'C' ? 'c' : null;
}

/**
 * Clase de color de una banda: A+ = lima con tinta (la única "joya"), A = cobalto,
 * B = ámbar, C = pizarra. Sin banda → `gray`.
 */
export function bandClass(band: string | null | undefined): string {
  const k = bandKey(band);
  return k ? `band-${k}` : 'gray';
}

// --- Puntuaciones (score / encaje / fit, 0-100) ---------------------------------

/** ≥70 éxito, 40-69 aviso, <40 pizarra. NUNCA rojo para una puntuación. */
export function scoreTone(score: number | null | undefined): Tone | null {
  if (score === null || score === undefined || Number.isNaN(score)) return null;
  return score >= 70 ? 'pos' : score >= 40 ? 'warn' : 'neutral';
}

/** Clase `tone-*` de una puntuación (o `gray` sin puntuación). */
export function scoreClass(score: number | null | undefined): string {
  const t = scoreTone(score);
  return t ? `tone-${t}` : 'gray';
}

/**
 * Nivel textual ("alto" | "medio" | "bajo", y los antiguos "hot" | "warm" | "cold")
 * con la misma regla que la puntuación: alto = éxito, medio = aviso, bajo = pizarra.
 */
export function tierTone(tier: string | null | undefined): Tone {
  const t = (tier ?? '').trim().toLowerCase();
  if (t === 'alto' || t === 'alta' || t === 'high' || t === 'hot') return 'pos';
  if (t === 'medio' || t === 'media' || t === 'mid' || t === 'medium' || t === 'warm') return 'warn';
  return 'neutral';
}
export const tierClass = (tier: string | null | undefined): string => `tone-${tierTone(tier)}`;

// --- Avatares ---------------------------------------------------------------------

/** Tono de avatar estable derivado del nombre (8 tonos = los fondos suaves de etapa). */
export function avatarClass(name: string | null | undefined): string {
  const s = (name ?? '').trim().toLowerCase();
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return `av-${STAGE_KEYS[h % STAGE_KEYS.length]}`;
}

// --- Proceso comercial: actividades, resultados, proyectos, agenda ----------------

/** Icono (nombre de `app-icon`) y clase de color de cada tipo de actividad. */
const ACTIVITY: Record<string, { icon: string; cls: string }> = {
  llamada: { icon: 'phone', cls: 'stage-calificacion' },
  email: { icon: 'mail', cls: 'tone-primary' },
  reunion: { icon: 'users', cls: 'stage-reunion' },
  whatsapp: { icon: 'message', cls: 'stage-contacto' },
  linkedin: { icon: 'linkedin', cls: 'stage-descubrimiento' },
  propuesta: { icon: 'file', cls: 'stage-propuesta' },
  nota: { icon: 'note', cls: 'tone-neutral' },
  cambio_etapa: { icon: 'swap', cls: 'tone-neutral' },
};
export const activityIcon = (type: string | null | undefined): string => ACTIVITY[type ?? '']?.icon ?? 'dot';
export const activityClass = (type: string | null | undefined): string => ACTIVITY[type ?? '']?.cls ?? 'tone-neutral';

/** Resultado de una actividad. "Negativo" no es un error: va en pizarra, no en rojo. */
export function outcomeClass(outcome: string | null | undefined): string {
  return outcome === 'positivo'
    ? 'tone-pos'
    : outcome === 'sin_respuesta'
      ? 'tone-warn'
      : 'tone-neutral';
}

/** Estado de proyecto, alineado con las etapas de venta. */
const PROJECT: Record<string, string> = {
  oportunidad: 'stage-descubrimiento',
  propuesta: 'stage-propuesta',
  negociacion: 'stage-negociacion',
  ganado: 'stage-ganada',
  en_ejecucion: 'tone-info',
  entregado: 'tone-pos',
  perdido: 'stage-perdida',
};
export const projectClass = (status: string | null | undefined): string => PROJECT[status ?? ''] ?? 'gray';

/** Grupos de la agenda: solo lo vencido es rojo. */
const BUCKET: Record<string, { tone: Tone; icon: string }> = {
  vencidas: { tone: 'neg', icon: 'alert' },
  hoy: { tone: 'warn', icon: 'clock' },
  semana: { tone: 'info', icon: 'calendar' },
  despues: { tone: 'primary', icon: 'calendar' },
  sin_fecha: { tone: 'neutral', icon: 'inbox' },
};
export const bucketTone = (b: string): Tone => BUCKET[b]?.tone ?? 'neutral';
export const bucketIcon = (b: string): string => BUCKET[b]?.icon ?? 'calendar';

/** Días en etapa: tarde = rojo (está vencido), en riesgo = ámbar, al día = neutro. */
export function staleClass(level: string | null | undefined): string {
  return level === 'late' ? 'tone-neg' : level === 'warn' ? 'tone-warn' : 'gray';
}

// --- Leads, mensajes, ejecuciones, conocimiento y empresas (pantallas secundarias) ---

/**
 * Etapas del kanban de leads (prospección) alineadas con las etapas de venta
 * equivalentes: así "Conversación" es el mismo violeta que "Reunión".
 * "Cerrado" mezcla ganado y perdido: va en pizarra.
 */
const LEAD_STAGE: Record<string, StageKey> = {
  discovery: 'descubrimiento',
  qualification: 'calificacion',
  outreach: 'contacto',
  conversation: 'reunion',
  opportunity: 'propuesta',
  closed: 'perdida',
};
export const leadStageClass = (stage: string | null | undefined): string =>
  LEAD_STAGE[stage ?? ''] ? `stage-${LEAD_STAGE[stage ?? '']}` : 'gray';

/** Sentimiento: positivo = éxito; negativo NO es un error (pizarra); neutral = gris suave. */
export function sentimentClass(sentiment: string | null | undefined): string {
  return sentiment === 'positive' ? 'tone-pos' : sentiment === 'negative' ? 'tone-neutral' : 'gray';
}

/** Estado de una ejecución del agente: solo el fallo es rojo. */
export function runTone(status: string | null | undefined): Tone {
  return status === 'completed' ? 'pos' : status === 'running' ? 'info' : status === 'failed' ? 'neg' : 'neutral';
}

/** Icono (nombre de `app-icon`) del estado de un nodo del flujo del agente. */
export function nodeIcon(status: string | null | undefined): string {
  return status === 'completed' ? 'check' : status === 'running' ? 'refresh' : status === 'failed' ? 'x' : 'clock';
}

/** Estado de un mensaje sugerido: por aprobar = ámbar, rechazado = pizarra (no es un error). */
export function draftTone(status: string | null | undefined): Tone {
  return status === 'suggested' ? 'warn' : status === 'approved' ? 'pos' : status === 'sent' ? 'info' : 'neutral';
}

/** Tipo de evento de la línea de tiempo de un lead: icono y color con significado. */
const TIMELINE_KIND: Record<string, { icon: string; cls: string }> = {
  discovery: { icon: 'search', cls: 'stage-descubrimiento' },
  import: { icon: 'upload', cls: 'tone-neutral' },
  enrichment: { icon: 'sparkles', cls: 'stage-calificacion' },
  scoring: { icon: 'target', cls: 'tone-warn' },
  draft: { icon: 'edit', cls: 'tone-primary' },
  approval: { icon: 'check', cls: 'tone-pos' },
  rejection: { icon: 'x', cls: 'tone-neutral' },
  sent: { icon: 'send', cls: 'tone-info' },
  message_in: { icon: 'inbox', cls: 'stage-reunion' },
  message_out: { icon: 'send', cls: 'tone-primary' },
  note: { icon: 'note', cls: 'tone-neutral' },
  summary: { icon: 'file', cls: 'tone-primary' },
};
export const timelineKindIcon = (kind: string | null | undefined): string => TIMELINE_KIND[kind ?? '']?.icon ?? 'dot';
export const timelineKindClass = (kind: string | null | undefined): string => TIMELINE_KIND[kind ?? '']?.cls ?? 'tone-neutral';

/** Tipos de documento de la base de conocimiento: criterio comercial = cobalto/verde, contexto = el resto. */
const DOC_TYPE: Record<string, { icon: string; cls: string }> = {
  playbook: { icon: 'book', cls: 'tone-primary' },
  offer: { icon: 'target', cls: 'tone-pos' },
  company: { icon: 'building', cls: 'stage-calificacion' },
  conversation: { icon: 'message', cls: 'stage-contacto' },
  profile: { icon: 'user', cls: 'stage-descubrimiento' },
  lead: { icon: 'users', cls: 'stage-reunion' },
  other: { icon: 'note', cls: 'tone-neutral' },
};
export const docTypeIcon = (t: string | null | undefined): string => DOC_TYPE[t ?? '']?.icon ?? 'file';
export const docTypeClass = (t: string | null | undefined): string => DOC_TYPE[t ?? '']?.cls ?? 'gray';

/** Parecido (0-1) de un fragmento recuperado: ≥0,55 éxito, ≥0,4 aviso, el resto pizarra. */
export function similarityClass(sim: number | null | undefined): string {
  const s = sim ?? 0;
  return s >= 0.55 ? 'tone-pos' : s >= 0.4 ? 'tone-warn' : 'tone-neutral';
}

/** Plataforma de contact center detectada: la competencia es una oportunidad de desplazar (ámbar), no un error. */
export function techClass(category: string | null | undefined): string {
  return category === 'target' ? 'tone-primary' : category === 'competitor' ? 'tone-warn' : 'tone-neutral';
}

/** Estado de calificación de una empresa: calificada = éxito, por revisar = aviso, descartada = pizarra. */
export function companyStatusClass(status: string | null | undefined): string {
  return status === 'qualified' ? 'tone-pos' : status === 'review' ? 'tone-warn' : 'tone-neutral';
}
