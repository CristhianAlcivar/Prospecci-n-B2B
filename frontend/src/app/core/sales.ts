/** Catálogos del proceso comercial: las claves vienen del API, las etiquetas son del frontend. */
import { outcomeClass, projectClass, stageClass } from './tones';

export interface Opt {
  key: string;
  label: string;
}

export const SALES_STAGES: Opt[] = [
  { key: 'descubrimiento', label: 'Descubrimiento' },
  { key: 'calificacion', label: 'Calificación' },
  { key: 'contacto', label: 'Contacto' },
  { key: 'reunion', label: 'Reunión' },
  { key: 'propuesta', label: 'Propuesta' },
  { key: 'negociacion', label: 'Negociación' },
  { key: 'ganada', label: 'Ganada' },
  { key: 'perdida', label: 'Perdida' },
];

export const ACTIVITY_TYPES: Opt[] = [
  { key: 'llamada', label: 'Llamada' },
  { key: 'email', label: 'Correo' },
  { key: 'reunion', label: 'Reunión' },
  { key: 'whatsapp', label: 'WhatsApp' },
  { key: 'linkedin', label: 'LinkedIn' },
  { key: 'propuesta', label: 'Propuesta' },
  { key: 'nota', label: 'Nota' },
];

export const OUTCOMES: Opt[] = [
  { key: 'positivo', label: 'Positivo' },
  { key: 'neutral', label: 'Neutral' },
  { key: 'negativo', label: 'Negativo' },
  { key: 'sin_respuesta', label: 'Sin respuesta' },
];

export const PROJECT_STATUSES: Opt[] = [
  { key: 'oportunidad', label: 'Oportunidad' },
  { key: 'propuesta', label: 'Propuesta' },
  { key: 'negociacion', label: 'Negociación' },
  { key: 'ganado', label: 'Ganado' },
  { key: 'en_ejecucion', label: 'En ejecución' },
  { key: 'entregado', label: 'Entregado' },
  { key: 'perdido', label: 'Perdido' },
];

const labelOf = (list: Opt[], key: string | null | undefined): string =>
  list.find((o) => o.key === key)?.label ?? key ?? '—';

export const stageLabel = (k: string | null | undefined) => labelOf(SALES_STAGES, k);
export const typeLabel = (k: string | null | undefined) =>
  k === 'cambio_etapa' ? 'Cambio de etapa' : labelOf(ACTIVITY_TYPES, k);
export const outcomeLabel = (k: string | null | undefined) => labelOf(OUTCOMES, k);
export const projectStatusLabel = (k: string | null | undefined) => labelOf(PROJECT_STATUSES, k);

// El color de etapas, resultados y proyectos se decide en core/tones.ts (una sola fuente).
export const stageBadge = (k: string | null | undefined): string => stageClass(k);

export const outcomeBadge = (k: string | null | undefined): string => outcomeClass(k);

export const projectBadge = (k: string | null | undefined): string => projectClass(k);

export const typeGlyph = (k: string): string =>
  ({ llamada: '☎', email: '✉', reunion: '👥', whatsapp: '💬', linkedin: 'in', propuesta: '📄', nota: '≡', cambio_etapa: '⇄' } as Record<string, string>)[k] ?? '•';

// --- Fechas -----------------------------------------------------------------
// `due_at`/`occurred_at` viajan en ISO (UTC); los inputs `datetime-local` hablan
// en hora local. Los campos `date` (YYYY-MM-DD) NUNCA pasan por Date: así una
// fecha elegida no se corre de día por la zona horaria.

const p2 = (n: number) => String(n).padStart(2, '0');

/** ISO del API -> valor para <input type="datetime-local"> (hora local). */
export function isoToLocalInput(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}T${p2(d.getHours())}:${p2(d.getMinutes())}`;
}

/** Valor de <input type="datetime-local"> (hora local) -> ISO UTC; '' -> null. */
export function localInputToIso(v: string | null | undefined): string | null {
  if (!v) return null;
  const d = new Date(v);
  return isNaN(d.getTime()) ? null : d.toISOString();
}

/** 'YYYY-MM-DD' -> 'DD/MM/YYYY' sin pasar por Date. */
export function fmtDay(v: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(v ?? '');
  return m ? `${m[3]}/${m[2]}/${m[1]}` : '—';
}

export function fmtShort(iso: string | null | undefined): string {
  if (!iso) return 'Sin fecha';
  const d = new Date(iso);
  return isNaN(d.getTime())
    ? 'Sin fecha'
    : d.toLocaleString('es-ES', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

export function fmtMoney(n: number | null | undefined, currency = 'USD'): string {
  if (n === null || n === undefined) return '—';
  return `${currency === 'USD' ? '$' : currency + ' '}${n.toLocaleString('es-ES', { maximumFractionDigits: 0 })}`;
}

/** "hace 3 d", "hoy"… para la última actividad. */
export function ago(iso: string | null | undefined): string {
  if (!iso) return 'sin actividad';
  const t = new Date(iso).getTime();
  if (isNaN(t)) return 'sin actividad';
  const days = Math.floor((Date.now() - t) / 86_400_000);
  if (days <= 0) return 'hoy';
  if (days === 1) return 'ayer';
  return `hace ${days} d`;
}

export type TaskBucket = 'vencidas' | 'hoy' | 'semana' | 'despues' | 'sin_fecha';

/** Cubeta de agenda según la fecha local del usuario. */
export function taskBucket(iso: string | null, overdue: boolean): TaskBucket {
  if (!iso) return 'sin_fecha';
  const d = new Date(iso);
  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const day = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  if (overdue || day < startToday) return 'vencidas';
  const diff = Math.round((day - startToday) / 86_400_000);
  // "Esta semana" = los próximos 7 días con hoy incluido, como `tasks_week` del API.
  return diff === 0 ? 'hoy' : diff < 7 ? 'semana' : 'despues';
}
