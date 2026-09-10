import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { AgentRun } from '../core/models';
import { apiError, fmtDate } from '../core/util';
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
  imports: [FormsModule, StateBlock, WorkflowStatus],
  template: `
    <div class="topbar">
      <div>
        <h1>Ejecuciones del agente</h1>
        <div class="sub">Historial de ProspectingGraph (LangGraph)</div>
      </div>
      <div class="spacer"></div>
      <button class="btn" (click)="load()">↻ Refrescar</button>
    </div>

    <div class="page">
      <div class="toolbar">
        <input class="input" style="min-width:320px"
          placeholder="Buscar por flujo, disparador, estado, nodo o error…" [(ngModel)]="query" />
        <div class="spacer"></div>
        <span class="muted small">{{ filtered.length }} de {{ runs.length }}</span>
      </div>

      <app-state-block [loading]="loading" [error]="error" [empty]="!filtered.length"
        [emptyTitle]="emptyTitle" [emptyText]="emptyText">
        <div style="display:flex; flex-direction:column; gap:16px">
          @for (run of filtered; track run.id) {
            <div class="card">
              <div class="hd">
                <div>
                  <h3>{{ run.workflow }} <span class="muted small">· {{ run.trigger }}</span></h3>
                  <div class="muted small">{{ date(run.created_at) }} · {{ run.duration_seconds ?? 0 }}s</div>
                </div>
                <span class="spacer"></span>
                <app-workflow-status [run]="run" />
              </div>
              <div class="bd">
                @if (run.error) { <div class="err-text" style="margin-bottom:10px">{{ run.error }}</div> }
                <div class="grid cols-4" style="margin-bottom:14px">
                  <div><div class="muted small">Leads</div><b>{{ run.stats['leads'] ?? 0 }}</b></div>
                  <div><div class="muted small">Relevantes</div><b>{{ run.stats['relevant'] ?? 0 }}</b></div>
                  <div><div class="muted small">Posts</div><b>{{ run.stats['posts'] ?? 0 }}</b></div>
                  <div><div class="muted small">Mensajes</div><b>{{ run.stats['drafts'] ?? 0 }}</b></div>
                </div>
                @for (n of run.nodes; track n.name) {
                  <div class="node-row">
                    <span class="n {{ cls(n.status) }}">{{ symbol(n.status) }}</span>
                    <b style="width:200px" class="small">{{ n.name }}</b>
                    <span class="muted small spacer">{{ n.message }}</span>
                  </div>
                }
              </div>
            </div>
          }
        </div>
      </app-state-block>
    </div>
  `,
})
export class AgentRunsPage implements OnInit {
  private api = inject(ApiService);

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

  load(): void {
    this.loading = true;
    this.error = null;
    this.api.listRuns().subscribe({
      next: (r) => {
        this.runs = r;
        this.loading = false;
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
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
    return 'Lanza la prospección desde el Dashboard o Perfiles.';
  }

  cls(status: string): string {
    return status === 'completed' ? 'ok' : status === 'running' ? 'run' : status === 'failed' ? 'fail' : 'pend';
  }
  symbol(status: string): string {
    return status === 'completed' ? '✓' : status === 'running' ? '•' : status === 'failed' ? '✕' : '·';
  }
}
