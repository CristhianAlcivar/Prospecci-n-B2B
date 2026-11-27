/**
 * Lógica pura del tablero de proceso comercial (/proceso): filtros rápidos,
 * orden de tarjetas, umbrales de antigüedad por etapa y embudo. Sin Angular,
 * para poder probarla con `now` fijo.
 */
import { AccountCard } from './models';
import { Opt, SALES_STAGES } from './sales';

const DAY = 86_400_000;

export const CLOSED_STAGES = ['ganada', 'perdida'];
export const OPEN_STAGES: Opt[] = SALES_STAGES.filter((s) => !CLOSED_STAGES.includes(s.key));
export const CLOSED_STAGE_OPTS: Opt[] = SALES_STAGES.filter((s) => CLOSED_STAGES.includes(s.key));

export const isClosedStage = (key: string | null | undefined): boolean => CLOSED_STAGES.includes(key ?? '');

/**
 * Días que una cuenta puede llevar en una etapa abierta antes de considerarse
 * estancada. A partir del doble se marca como crítica. Las etapas cerradas no
 * envejecen.
 */
export const STAGE_STALE_DAYS: Record<string, number> = {
  descubrimiento: 14,
  calificacion: 14,
  contacto: 10,
  reunion: 10,
  propuesta: 14,
  negociacion: 21,
};

export type StaleLevel = 'ok' | 'warn' | 'late';

export function staleLevel(c: Pick<AccountCard, 'sales_stage' | 'days_in_stage'>): StaleLevel {
  const limit = STAGE_STALE_DAYS[c.sales_stage];
  if (!limit) return 'ok';
  if (c.days_in_stage >= limit * 2) return 'late';
  if (c.days_in_stage >= limit) return 'warn';
  return 'ok';
}

/** Días sin actividad que activan el filtro "Sin actividad en 14 días". */
export const IDLE_DAYS = 14;

export type QuickFilter = 'vencidos' | 'sin_paso' | 'inactiva' | 'proyectos';

export const QUICK_FILTERS: { key: QuickFilter; label: string }[] = [
  { key: 'vencidos', label: 'Con pasos vencidos' },
  { key: 'sin_paso', label: 'Sin próximo paso' },
  { key: 'inactiva', label: `Sin actividad en ${IDLE_DAYS} días` },
  { key: 'proyectos', label: 'Con proyectos' },
];

export const hasOverdue = (c: AccountCard): boolean => c.overdue_tasks > 0 || !!c.next_task?.overdue;

/** Cuenta abierta sin ningún paso pendiente: el aviso más importante del tablero. */
export const needsNextStep = (c: AccountCard): boolean => !isClosedStage(c.sales_stage) && !c.next_task;

export function isIdle(c: AccountCard, now: number = Date.now(), days = IDLE_DAYS): boolean {
  if (!c.last_activity_at) return true;
  const t = new Date(c.last_activity_at).getTime();
  return isNaN(t) || now - t >= days * DAY;
}

export function matchesQuick(c: AccountCard, f: QuickFilter, now: number = Date.now()): boolean {
  switch (f) {
    case 'vencidos':
      return hasOverdue(c);
    case 'sin_paso':
      return needsNextStep(c);
    case 'inactiva':
      // Las cerradas no "se enfrían": el filtro sirve para rescatar cuentas vivas.
      return !isClosedStage(c.sales_stage) && isIdle(c, now);
    case 'proyectos':
      return c.open_projects > 0;
  }
}

const norm = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

export interface BoardFilters {
  search?: string;
  stage?: string | null;
  quick?: QuickFilter[];
}

/** Búsqueda + etapa + filtros rápidos (combinados con Y). */
export function filterAccounts(list: AccountCard[], f: BoardFilters, now: number = Date.now()): AccountCard[] {
  const q = norm((f.search ?? '').trim());
  const quick = f.quick ?? [];
  return list.filter(
    (a) =>
      (!q || norm(`${a.name} ${a.domain} ${a.industry ?? ''}`).includes(q)) &&
      (!f.stage || a.sales_stage === f.stage) &&
      quick.every((k) => matchesQuick(a, k, now)),
  );
}

export type SortKey = 'urgencia' | 'actividad' | 'monto' | 'dias';

export const SORT_OPTIONS: { key: SortKey; label: string }[] = [
  { key: 'urgencia', label: 'Urgencia' },
  { key: 'actividad', label: 'Última actividad' },
  { key: 'monto', label: 'Monto' },
  { key: 'dias', label: 'Días en etapa' },
];

const time = (iso: string | null | undefined): number | null => {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  return isNaN(t) ? null : t;
};

/**
 * Prioridad de atención (menor = antes):
 * 0 paso vencido · 1 paso para hoy · 2 sin próximo paso · 3 paso futuro/sin fecha · 4 cerrada.
 */
export function urgencyRank(c: AccountCard, now: number = Date.now()): number {
  if (isClosedStage(c.sales_stage)) return 4;
  if (hasOverdue(c)) return 0;
  if (!c.next_task) return 2;
  const due = time(c.next_task.due_at);
  if (due !== null) {
    const d = new Date(now);
    const endToday = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1).getTime();
    if (due < endToday) return 1;
  }
  return 3;
}

/** Desempates: fecha del paso asc (sin fecha al final), luego más días en etapa, luego nombre. */
function byUrgency(a: AccountCard, b: AccountCard, now: number): number {
  const r = urgencyRank(a, now) - urgencyRank(b, now);
  if (r) return r;
  const da = time(a.next_task?.due_at) ?? Infinity;
  const db = time(b.next_task?.due_at) ?? Infinity;
  if (da !== db) return da < db ? -1 : 1;
  return b.days_in_stage - a.days_in_stage;
}

/** Copia ordenada; nunca muta la lista de entrada. Desempate final estable por nombre. */
export function sortAccounts(list: AccountCard[], key: SortKey, now: number = Date.now()): AccountCard[] {
  const byName = (a: AccountCard, b: AccountCard) => a.name.localeCompare(b.name, 'es');
  const cmp: Record<SortKey, (a: AccountCard, b: AccountCard) => number> = {
    urgencia: (a, b) => byUrgency(a, b, now),
    // más reciente primero; sin actividad al final
    actividad: (a, b) => (time(b.last_activity_at) ?? -Infinity) - (time(a.last_activity_at) ?? -Infinity) || 0,
    monto: (a, b) => (b.pipeline_amount || 0) - (a.pipeline_amount || 0),
    dias: (a, b) => b.days_in_stage - a.days_in_stage,
  };
  return [...list].sort((a, b) => {
    const r = cmp[key](a, b);
    return Number.isNaN(r) || r === 0 ? byName(a, b) : r;
  });
}

export interface FunnelStep {
  key: string;
  label: string;
  count: number;
  amount: number;
  /** 0..100: proporción de cuentas respecto a la etapa con más cuentas. */
  pct: number;
  closed: boolean;
}

export function funnel(list: AccountCard[]): FunnelStep[] {
  const steps = SALES_STAGES.map((s) => {
    const inStage = list.filter((a) => a.sales_stage === s.key);
    return {
      key: s.key,
      label: s.label,
      count: inStage.length,
      amount: inStage.reduce((n, a) => n + (a.pipeline_amount || 0), 0),
      pct: 0,
      closed: isClosedStage(s.key),
    };
  });
  const max = Math.max(0, ...steps.map((s) => s.count));
  for (const s of steps) s.pct = max ? Math.round((s.count / max) * 100) : 0;
  return steps;
}

/** Nadie ha registrado nada todavía: ni actividad ni pasos en ninguna cuenta. */
export const isUntouched = (list: AccountCard[]): boolean =>
  list.length > 0 && list.every((a) => !a.last_activity_at && !a.next_task && !a.pending_tasks);

/** Cuenta sugerida para empezar: abierta, con mejor encaje y, a igualdad, más días esperando. */
export function suggestStart(list: AccountCard[]): AccountCard | null {
  const open = list.filter((a) => !isClosedStage(a.sales_stage));
  if (!open.length) return null;
  return [...open].sort(
    (a, b) => (b.fit_score ?? -1) - (a.fit_score ?? -1) || b.days_in_stage - a.days_in_stage || a.name.localeCompare(b.name, 'es'),
  )[0];
}
