import { DOCUMENT } from '@angular/common';
import { Injectable, OnDestroy, computed, effect, inject, signal, untracked } from '@angular/core';
import { Router, NavigationEnd } from '@angular/router';
import { Observable, catchError, filter, forkJoin, of } from 'rxjs';

import { ApiService } from './api.service';
import { AuthService } from './auth.service';
import { AgentRun, DashboardStats, SalesSummary, WeeklyDigest } from './models';
import { ToastService } from './toast.service';

/** Tono visual de la píldora: peligro (vencidos), acento (por hacer) o neutro. */
export type BadgeTone = 'danger' | 'accent' | 'neutral';

export interface NavBadge {
  /** Valor mostrado (para el punto de "en curso" es el nº de ejecuciones activas). */
  count: number;
  tone: BadgeTone;
  /** Texto accesible: qué cuenta, p. ej. "3 pasos pendientes, 1 vencido". */
  label: string;
  /** true = se pinta como punto que pulsa en vez de número. */
  dot?: boolean;
}

/** Última respuesta buena de cada fuente (undefined = aún sin datos). */
export interface CountSources {
  summary?: Pick<SalesSummary, 'tasks_overdue' | 'tasks_today'>;
  stats?: Pick<DashboardStats, 'pending_drafts'>;
  digest?: Pick<WeeklyDigest, 'totals'>;
  runs?: Pick<AgentRun, 'status'>[];
}

export type NavBadges = Record<string, NavBadge>;

export const POLL_MS = 60_000;
const MIN_GAP_MS = 5_000;

function plural(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`;
}

/** Lógica pura: de las respuestas del API a las píldoras del menú (solo las no vacías). */
export function computeNavBadges(src: CountSources): NavBadges {
  const out: NavBadges = {};

  if (src.summary) {
    const overdue = Math.max(0, src.summary.tasks_overdue || 0);
    const today = Math.max(0, src.summary.tasks_today || 0);
    const total = overdue + today;
    if (total > 0) {
      let label = plural(total, 'paso pendiente', 'pasos pendientes');
      if (overdue > 0) label += `, ${plural(overdue, 'vencido', 'vencidos')}`;
      out['/seguimiento'] = { count: total, tone: overdue > 0 ? 'danger' : 'neutral', label };
    }
  }

  const drafts = Math.max(0, src.stats?.pending_drafts || 0);
  if (drafts > 0) {
    out['/messages'] = {
      count: drafts,
      tone: 'accent',
      label: `${plural(drafts, 'mensaje', 'mensajes')} pendiente${drafts === 1 ? '' : 's'} de aprobar`,
    };
  }

  const aPlus = Math.max(0, src.digest?.totals?.['A+'] || 0);
  if (aPlus > 0) {
    out['/prioridades'] = {
      count: aPlus,
      tone: 'accent',
      label: `${plural(aPlus, 'cuenta A+', 'cuentas A+')} para trabajar esta semana`,
    };
  }

  const active = (src.runs ?? []).filter((r) => r.status === 'running' || r.status === 'pending').length;
  if (active > 0) {
    out['/agent-runs'] = {
      count: active,
      tone: 'accent',
      dot: true,
      label: `${plural(active, 'ejecución', 'ejecuciones')} en curso`,
    };
  }
  return out;
}

/** Claves cuyo valor cambió entre dos fotos (para el pulso). Una clave nueva o desaparecida cuenta. */
export function changedBadgeKeys(prev: NavBadges, next: NavBadges): string[] {
  const keys = new Set([...Object.keys(prev), ...Object.keys(next)]);
  return [...keys].filter((k) => (prev[k]?.count ?? 0) !== (next[k]?.count ?? 0));
}

/**
 * Contadores del menú. Consulta al iniciar sesión, cada 60 s mientras la pestaña
 * está visible, al volver a la pestaña y tras cada navegación (con un mínimo de 5 s
 * entre consultas). Se detiene sin sesión. Una fuente que falla conserva su último
 * valor; el error de red se avisa UNA vez (hasta que vuelva a funcionar).
 * `refresh()` es público por si una página quiere forzar la actualización.
 */
@Injectable({ providedIn: 'root' })
export class LiveCountsService implements OnDestroy {
  private api = inject(ApiService);
  private auth = inject(AuthService);
  private toast = inject(ToastService);
  private router = inject(Router);
  private doc = inject(DOCUMENT);

  private sources = signal<CountSources>({});
  readonly badges = computed<NavBadges>(() => computeNavBadges(this.sources()));
  /** Por clave, nº de cambios observados (>0 = pulsa; al subir, la vista reinicia la animación). */
  readonly pulses = signal<Record<string, number>>({});

  private timer: ReturnType<typeof setInterval> | null = null;
  private lastFetch = 0;
  private inFlight = false;
  /** Se pidió un refresco forzado con otra consulta en vuelo: se repite al acabar. */
  private queued = false;
  private errorShown = false;
  private active = false;
  private hasLoadedOnce = false;
  private readonly onVisible = () => {
    if (this.doc.visibilityState === 'visible') this.refresh();
  };

  constructor() {
    effect(() => {
      const logged = !!this.auth.user();
      untracked(() => (logged ? this.start() : this.stop()));
    });
    this.router.events
      .pipe(filter((e) => e instanceof NavigationEnd))
      .subscribe(() => this.active && this.refresh());
  }

  start(): void {
    if (this.active) return;
    this.active = true;
    this.doc.addEventListener('visibilitychange', this.onVisible);
    this.timer = setInterval(() => {
      if (this.doc.visibilityState === 'visible') this.refresh(true);
    }, POLL_MS);
    this.refresh(true);
  }

  stop(): void {
    this.active = false;
    this.doc.removeEventListener('visibilitychange', this.onVisible);
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    this.errorShown = false;
    this.queued = false;
    this.hasLoadedOnce = false;
    this.sources.set({});
    this.pulses.set({});
  }

  ngOnDestroy(): void {
    this.stop();
  }

  /**
   * Vuelve a consultar ahora (si hay sesión). `force` ignora el mínimo de 5 s y,
   * si ya hay una consulta en vuelo (que pudo salir antes del cambio), la repite
   * al terminar: las páginas lo llaman tras cada acción que cambia lo que se cuenta.
   */
  refresh(force = false): void {
    if (!this.active || !this.auth.user()) return;
    if (this.inFlight) {
      if (force) this.queued = true;
      return;
    }
    if (!force && Date.now() - this.lastFetch < MIN_GAP_MS) return;
    this.inFlight = true;
    this.lastFetch = Date.now();
    let failed = false;
    const safe = <T>(obs: Observable<T>) =>
      obs.pipe(
        catchError((err) => {
          // 401: el interceptor ya cierra sesión; no es un fallo de red que avisar.
          if (err?.status !== 401) failed = true;
          return of(undefined);
        }),
      );
    forkJoin({
      summary: safe(this.api.salesSummary()),
      stats: safe(this.api.dashboardStats()),
      digest: safe(this.api.weeklyDigest(1)),
      runs: safe(this.api.listRuns(20)),
    }).subscribe((r) => {
      this.inFlight = false;
      if (!this.active) return;
      const prev = this.badges();
      // Solo se pisan las fuentes que respondieron.
      this.sources.update((s) => ({
        summary: r.summary ?? s.summary,
        stats: r.stats ?? s.stats,
        digest: r.digest ?? s.digest,
        runs: r.runs ?? s.runs,
      }));
      if (this.hasLoadedOnce) {
        const changed = changedBadgeKeys(prev, this.badges());
        if (changed.length) {
          this.pulses.update((p) => {
            const n = { ...p };
            for (const k of changed) n[k] = (n[k] ?? 0) + 1;
            return n;
          });
        }
      }
      this.hasLoadedOnce = true;
      if (failed && !this.errorShown) {
        this.errorShown = true;
        this.toast.error('No se pudieron actualizar los contadores del menú. Reintentaré en un minuto.');
      } else if (!failed) {
        this.errorShown = false;
      }
      if (this.queued) {
        this.queued = false;
        this.refresh(true);
      }
    });
  }

}
