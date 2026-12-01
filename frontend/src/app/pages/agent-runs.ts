import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { AgentRun } from '../core/models';
import { LiveCountsService } from '../core/live-counts.service';
import { nodeIcon, runTone } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError, fmtDate } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';
import { WorkflowStatus } from '../shared/workflow-status';

/**
 * The run status reaches us as an English enum but reaches the user as a Spanish
 * badge, so a search for the word on screen ("fallido") must also match. The
 * labels live in StatusBadge's private MAP; these four are mirrored here so the
 * filter searches what is rendered, not the wire value.
 */
const RUN_STATUS_LABELS: Record<string, string> = {
  pending: 'Pendiente',
  running: 'En curso',
  completed: 'Completado',
  failed: 'Fallido',
};

/**
 * Accents are on screen ("Cualificación") but rarely in the search box. NFD
 * splits each accented letter into base + combining mark, so dropping the marks
 * (\p{M}) leaves the plain lowercase form both sides can be compared on.
 */
function norm(v: string): string {
  return v.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

@Component({
  selector: 'app-agent-runs',
  imports: [FormsModule, Icon, KpiCard, StateBlock, WorkflowStatus],
  template: `
    <div class="topbar">
      <div>
        <h1>Ejecuciones del agente</h1>
        <div class="sub">Qué hizo el agente, paso a paso, y si algo falló.</div>
      </div>
      <div class="actions">
        <button class="btn" (click)="refresh()" [disabled]="loading">
          <app-icon name="refresh" /> Refrescar
        </button>
      </div>
    </div>

    <div class="page medium">
      @if (!loading && !error && runs.length) {
        <div class="kpi-grid">
          <app-kpi-card label="Ejecuciones" [value]="runs.length" tone="primary" icon="activity" />
          <app-kpi-card label="Completadas" [value]="count('completed')" tone="pos" icon="check-circle" />
          <app-kpi-card label="En curso" [value]="count('running') + count('pending')" [tone]="count('running') ? 'info' : 'neutral'" icon="refresh" />
          <app-kpi-card label="Con fallos" [value]="count('failed')" [tone]="count('failed') ? 'neg' : 'neutral'" icon="alert"
            [hint]="count('failed') ? 'revisa el error' : 'sin fallos'" />
        </div>
      }
      <div class="toolbar">
        <input class="input search grow" aria-label="Buscar ejecuciones"
          placeholder="Buscar por flujo, disparador, estado, nodo o error…" [(ngModel)]="query" />
        <span class="count">{{ filtered.length }} de {{ runs.length }}</span>
      </div>

      <app-state-block [loading]="loading" [error]="error" [empty]="!loading && !error && !filtered.length" [skeleton]="4"
        emptyArt="chart" [emptyTitle]="emptyTitle" [emptyText]="emptyText"
        [ctaLabel]="query.trim() ? 'Limpiar búsqueda' : 'Ejecutar pipeline'" [ctaLink]="query.trim() ? null : '/pipeline'" (cta)="query = ''">
        <div class="stack">
          @for (run of filtered; track run.id) {
            <div class="card tone-stripe tone-{{ tone(run.status) }}">
              <div class="hd">
                <div class="grow">
                  <h3>{{ run.workflow }} <span class="tag">{{ run.trigger }}</span></h3>
                  <div class="muted small">{{ date(run.created_at) }} · {{ run.duration_seconds ?? 0 }}s</div>
                </div>
                <app-workflow-status [run]="run" />
              </div>
              <div class="bd">
                @if (run.error) { <div class="alert error sm mb-4">{{ run.error }}</div> }
                <div class="stat-row fill">
                  <div class="stat"><div class="n">{{ run.stats['leads'] ?? 0 }}</div><div class="l">Leads</div></div>
                  <div class="stat pos"><div class="n">{{ run.stats['relevant'] ?? 0 }}</div><div class="l">Relevantes</div></div>
                  <div class="stat"><div class="n">{{ run.stats['posts'] ?? 0 }}</div><div class="l">Posts</div></div>
                  <div class="stat primary"><div class="n">{{ run.stats['drafts'] ?? 0 }}</div><div class="l">Mensajes</div></div>
                </div>
                @if (run.nodes.length) { <div class="section-title">Nodos</div> }
                @for (n of run.nodes; track n.name) {
                  <div class="node-row">
                    <span class="n {{ cls(n.status) }}"><app-icon [name]="icon(n.status)" [size]="13" /></span>
                    <b class="small node-name">{{ n.name }}</b>
                    <span class="muted small grow break">{{ n.message }}</span>
                  </div>
                }
              </div>
            </div>
          }
        </div>
      </app-state-block>
    </div>
  `,
  styles: [
    `
      /* columna fija para el nombre del nodo: los mensajes quedan alineados entre filas */
      .node-name { width: 200px; flex-shrink: 0; overflow-wrap: anywhere; font-weight: 600; color: var(--text); }
      .card .hd h3 { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
      .card .hd .grow { min-width: 0; }
      /* estados de nodo: pendiente gris, ejecutando violeta (IA) con pulso discreto, completado verde, fallido rojo */
      .node-row .n { transition: background var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease); }
      .node-row .n.run {
        position: relative;
        background: var(--ai-soft);
        color: var(--ai-ink);
        box-shadow: 0 0 0 1px var(--ai-border);
        animation: node-pulse 1.6s var(--ease) infinite;
      }
      .node-row .n.fail { box-shadow: 0 0 0 1px var(--neg-border); }
      .node-row .n.ok { box-shadow: 0 0 0 1px var(--pos-border); }
      @keyframes node-pulse {
        0%, 100% { box-shadow: 0 0 0 1px var(--ai-border), 0 0 0 0 color-mix(in srgb, var(--ai) 35%, transparent); }
        50% { box-shadow: 0 0 0 1px var(--ai-border), 0 0 0 5px transparent; }
      }
      .toolbar .count { font: 500 var(--fs-xs) var(--font-mono); font-variant-numeric: tabular-nums; }
      @media (prefers-reduced-motion: reduce) { .node-row .n.run { animation: none; } }
      @media (max-width: 640px) {
        .node-row { flex-wrap: wrap; }
        .node-name { width: auto; flex: 1 1 0; }
        .node-row .grow { flex-basis: 100%; padding-left: calc(22px + 10px); }
      }
    `,
  ],
})
export class AgentRunsPage implements OnInit {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);

  tone = runTone;
  icon = nodeIcon;

  runs: AgentRun[] = [];
  loading = true;
  error: string | null = null;
  /** Client-side filter: the history is already fully loaded in `runs`. */
  query = '';
  date = fmtDate;

  ngOnInit(): void {
    this.load();
  }

  /**
   * Match on what the card renders: the workflow/trigger identity, the status
   * (both the wire value and the Spanish badge), the error text, and each node's
   * name and message — a failing step is usually what the user is hunting for.
   */
  get filtered(): AgentRun[] {
    const q = norm(this.query.trim());
    if (!q) return this.runs;
    return this.runs.filter((run) => {
      const fields = [
        run.workflow,
        run.trigger,
        run.status,
        RUN_STATUS_LABELS[run.status],
        run.error,
        ...run.nodes.flatMap((n) => [n.name, n.message]),
      ];
      return fields.filter(Boolean).some((v) => norm(v!).includes(q));
    });
  }

  count(status: string): number {
    return this.runs.filter((r) => r.status === status).length;
  }

  /** Botón "Refrescar": recarga y avisa, y actualiza también los contadores del menú. */
  refresh(): void {
    this.load(true);
    this.live.refresh(true);
  }

  load(announce = false): void {
    this.loading = true;
    this.error = null;
    this.api.listRuns().subscribe({
      next: (r) => {
        this.runs = r;
        this.loading = false;
        if (announce) this.toast.info(`Ejecuciones actualizadas (${r.length}).`);
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
        this.toast.error(this.error);
      },
    });
  }

  /**
   * Tell "the agent never ran" apart from "your search hid every run" — the
   * former sends the user to launch a run, the latter to fix their query.
   */
  get emptyTitle(): string {
    const q = this.query.trim();
    return q ? `Nada coincide con «${q}»` : 'Sin ejecuciones';
  }

  get emptyText(): string {
    if (this.query.trim()) {
      return `Ninguna de las ${this.runs.length} ejecuciones coincide. Prueba con el nombre del flujo, el disparador o un estado (completado, fallido, en curso).`;
    }
    return 'Cuando ejecutes el pipeline, cada paso del agente quedará registrado aquí con su resultado.';
  }

  cls(status: string): string {
    return status === 'completed' ? 'ok' : status === 'running' ? 'run' : status === 'failed' ? 'fail' : 'pend';
  }
}
