import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { Flash } from '../core/flash';
import { LiveCountsService } from '../core/live-counts.service';
import { SalesActivity, SalesTask } from '../core/models';
import {
  TaskBucket,
  fmtShort,
  isoToLocalInput,
  localInputToIso,
  outcomeBadge,
  outcomeLabel,
  taskBucket,
  typeGlyph,
  typeLabel,
} from '../core/sales';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { activityClass, activityIcon, avatarClass, bucketIcon, bucketTone } from '../core/tones';
import { Icon } from '../shared/icon';
import { StateBlock } from '../shared/state-block';

const BUCKETS: { key: TaskBucket; label: string }[] = [
  { key: 'vencidas', label: 'Vencidas' },
  { key: 'hoy', label: 'Hoy' },
  { key: 'semana', label: 'Esta semana' },
  { key: 'despues', label: 'Más adelante' },
  { key: 'sin_fecha', label: 'Sin fecha' },
];

/** Agenda del vendedor: qué toca hacer, y lo último que pasó en el workspace. */
@Component({
  selector: 'app-followup',
  imports: [RouterLink, StateBlock, Icon],
  template: `
    <div class="topbar">
      <div>
        <h1>Seguimiento</h1>
        <div class="sub">Tus próximos pasos ordenados por urgencia y la actividad reciente del equipo.</div>
      </div>
    </div>
    <div class="page">
      <div class="with-aside right">
        <div class="stack">
          <app-state-block [loading]="loading" [error]="loadError" [empty]="!loading && !tasks.length" [skeleton]="4"
            emptyTitle="Nada pendiente" emptyText="No tienes próximos pasos. Registra una actividad en una cuenta para crear el siguiente."
            emptyArt="done" emptyTone="pos" ctaLabel="Ir al proceso comercial" ctaLink="/proceso">
            @if (tasks.length) {
              <div class="sumrow" role="list" aria-label="Resumen de la agenda">
                @for (b of buckets; track b.key) {
                  @if (inBucket(b.key).length) {
                    <a class="badge tone-{{ tone(b.key) }}" role="listitem" [href]="'#g-' + b.key" (click)="jump($event, b.key)">
                      <app-icon [name]="icon(b.key)" [size]="12" />{{ b.label }} · {{ inBucket(b.key).length }}</a>
                  }
                }
              </div>
            }
            @for (b of buckets; track b.key) {
              @if (inBucket(b.key).length) {
                <div class="card tone-stripe tone-{{ tone(b.key) }}" [id]="'g-' + b.key">
                  <div class="hd">
                    <span class="tone-chip" aria-hidden="true"><app-icon [name]="icon(b.key)" /></span>
                    <h3 class="fg-tone">{{ b.label }}</h3>
                    <span class="badge tone-{{ tone(b.key) }}">{{ inBucket(b.key).length }}</span>
                  </div>
                  <div class="bd stack md">
                    @for (t of inBucket(b.key); track t.id) {
                      <div class="tk" [class.late]="b.key === 'vencidas'" [class.today]="b.key === 'hoy'" [class.flash]="flash.has(t.id)">
                        <input type="checkbox" [attr.aria-label]="'Completar: ' + t.title" (change)="complete(t)" />
                        <div class="grow">
                          <div class="break">{{ t.title }}</div>
                          <a class="small co" [routerLink]="['/companies', t.company_id]" [queryParams]="{ tab: 'seguimiento' }">
                            <span class="avatar sm round {{ avatar(t.company_name) }}" aria-hidden="true">{{ (t.company_name || '?').slice(0, 1) }}</span>
                            {{ t.company_name }} →
                          </a>
                        </div>
                        <input class="input sm" style="width: 180px" type="datetime-local" aria-label="Reprogramar"
                          [value]="local(t.due_at)" (change)="reschedule(t, $any($event.target))" />
                      </div>
                    }
                  </div>
                </div>
              }
            }
          </app-state-block>
        </div>

        <div class="card">
          <div class="hd"><h3>Actividad reciente</h3></div>
          <div class="bd">
            @if (loadingActs) { <div class="skel-rows"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div> }
            @else if (actsError) { <div class="alert error">{{ actsError }}</div> }
            @else if (!activities.length) { <div class="empty-hint">Aún no hay actividad registrada.</div> }
            @for (a of activities; track a.id) {
              <div class="ai">
                <span class="tone-chip round {{ actCls(a.type) }}" aria-hidden="true"><app-icon [name]="actIcon(a.type)" /></span>
                <div class="grow">
                  <div class="row sm">
                    <b>{{ typeLabel(a.type) }}</b>
                    @if (a.outcome) { <span class="badge {{ outcomeBadge(a.outcome) }}">{{ outcomeLabel(a.outcome) }}</span> }
                  </div>
                  <a class="small" [routerLink]="['/companies', a.company_id]" [queryParams]="{ tab: 'seguimiento' }">{{ a.company_name }}</a>
                  <div class="break small">{{ a.summary }}</div>
                  <div class="muted small">{{ short(a.occurred_at) }} · {{ a.created_by }}</div>
                </div>
              </div>
            }
          </div>
        </div>
      </div>
    </div>
  `,
  styles: [
    `
      .tk { display: flex; gap: var(--sp-3); align-items: center; padding: 8px 10px; border: 1px solid var(--border);
        border-radius: var(--radius-md); background: var(--surface); flex-wrap: wrap;
        transition: box-shadow var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease); }
      .tk:hover { box-shadow: var(--shadow); }
      /* vencida/hoy: franja izquierda del tono (el grupo ya es rojo/ámbar; sin rellenar cada fila) */
      .tk.late { border-color: var(--neg-border); box-shadow: inset 3px 0 0 var(--neg-solid); }
      .tk.today { border-color: var(--warn-border); box-shadow: inset 3px 0 0 var(--stage-propuesta-solid); }
      .tk > .grow { flex: 1 1 220px; min-width: 0; }
      .hd .badge { margin-left: auto; }
      .co { display: inline-flex; align-items: center; gap: 6px; margin-top: 2px; color: var(--text-2); font-weight: 500; }
      .co:hover { color: var(--primary); }
      .co .avatar.sm { width: 20px; height: 20px; font-size: var(--fs-xs); }
      .sumrow { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: var(--sp-4); }
      .sumrow .badge { font-size: var(--fs-xs); padding: 3px 10px; font-variant-numeric: tabular-nums; }
      .card + .card { margin-top: var(--sp-4); }
      .ai { display: flex; gap: var(--sp-3); align-items: flex-start; padding: 10px 0; border-bottom: 1px dashed var(--border); }
      .ai:last-child { border-bottom: 0; }
    `,
  ],
})
export class FollowupPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);
  /** Destello de la fila recién cambiada (clave = id del paso). */
  flash = new Flash();

  buckets = BUCKETS;
  tasks: SalesTask[] = [];
  activities: SalesActivity[] = [];
  loading = true;
  loadError: string | null = null;
  loadingActs = true;
  actsError: string | null = null;

  short = fmtShort;
  local = isoToLocalInput;
  glyph = typeGlyph;
  typeLabel = typeLabel;
  outcomeLabel = outcomeLabel;
  outcomeBadge = outcomeBadge;
  tone = bucketTone;
  icon = bucketIcon;
  actCls = activityClass;
  actIcon = activityIcon;
  avatar = avatarClass;

  /** Salta al grupo sin cambiar la URL (el router usa rutas, no anclas). */
  jump(ev: Event, key: string): void {
    ev.preventDefault();
    document.getElementById('g-' + key)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  ngOnDestroy(): void {
    this.flash.clear();
  }

  ngOnInit(): void {
    this.loadTasks();
    this.api.listActivities(40).subscribe({
      next: (a) => {
        this.activities = a;
        this.loadingActs = false;
      },
      error: (e) => {
        this.actsError = apiError(e);
        this.loadingActs = false;
      },
    });
  }

  private loadTasks(): void {
    this.api.listTasks({ status: 'pendiente', scope: 'all' }).subscribe({
      next: (t) => {
        this.tasks = t;
        this.loading = false;
      },
      error: (e) => {
        this.loadError = apiError(e);
        this.loading = false;
      },
    });
  }

  inBucket(key: TaskBucket): SalesTask[] {
    return this.tasks.filter((t) => taskBucket(t.due_at, t.overdue) === key);
  }

  /** Optimista: la tarea sale de la agenda al instante y vuelve si el API falla. */
  complete(t: SalesTask): void {
    this.tasks = this.tasks.filter((x) => x.id !== t.id);
    this.api.updateTask(t.id, { status: 'hecha' }).subscribe({
      next: () => {
        this.live.refresh(true);
        // Volver a pendiente deja el paso exactamente como estaba (sin fecha de hecho).
        this.toast.success(`Paso completado: ${t.title}`, {
          action: { label: 'Deshacer', run: () => this.undo(t.id, { status: 'pendiente' }, 'Paso vuelto a pendiente') },
        });
      },
      error: (e) => {
        this.putBack(t);
        this.toast.error(`No se pudo completar "${t.title}": ${apiError(e)}`);
      },
    });
  }

  /** Si el API falla, el input vuelve a la fecha guardada: el binding no cambia, así que no lo haría solo. */
  reschedule(t: SalesTask, el: HTMLInputElement): void {
    const before = t.due_at ?? null;
    const due = localInputToIso(el.value);
    this.api.updateTask(t.id, { due_at: due }).subscribe({
      next: (u) => {
        this.putBack(u);
        this.live.refresh(true);
        this.toast.success(due ? `Paso reprogramado para el ${fmtShort(due)}` : 'Paso sin fecha', {
          action: { label: 'Deshacer', run: () => this.undo(t.id, { due_at: before }, 'Fecha restaurada') },
        });
      },
      error: (e) => {
        this.toast.error(`No se pudo reprogramar "${t.title}": ${apiError(e)}`);
        el.value = this.local(t.due_at);
      },
    });
  }

  /** "Deshacer": la inversa exacta en el API; el paso vuelve a su sitio y destella. */
  private undo(id: string, body: { status?: string; due_at?: string | null }, ok: string): void {
    this.api.updateTask(id, body).subscribe({
      next: (u) => {
        this.putBack(u);
        this.live.refresh(true);
        this.toast.info(ok);
      },
      error: (e) => this.toast.error(`No se pudo deshacer: ${apiError(e)}`),
    });
  }

  /** Inserta o sustituye el paso (la agenda se agrupa y ordena por fecha al pintar). */
  private putBack(t: SalesTask): void {
    const i = this.tasks.findIndex((x) => x.id === t.id);
    if (i >= 0) this.tasks = this.tasks.map((x) => (x.id === t.id ? t : x));
    else this.tasks = sortByDue([...this.tasks, t]);
    this.flash.mark(t.id);
  }
}

/** Mismo orden que el API: por fecha, sin fecha al final. */
function sortByDue(list: SalesTask[]): SalesTask[] {
  const at = (t: SalesTask) => (t.due_at ? new Date(t.due_at).getTime() : Infinity);
  return [...list].sort((a, b) => at(a) - at(b));
}
