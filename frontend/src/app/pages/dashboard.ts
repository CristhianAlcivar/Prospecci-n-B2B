import { Component, OnInit, inject } from '@angular/core';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { AgentRun, DashboardStats, LeadSummary } from '../core/models';
import { LiveCountsService } from '../core/live-counts.service';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { KpiCard } from '../shared/kpi-card';
import { LeadTable } from '../shared/lead-table';
import { StateBlock } from '../shared/state-block';
import { WorkflowStatus } from '../shared/workflow-status';
import { Icon } from '../shared/icon';
import { scoreTone } from '../core/tones';

@Component({
  selector: 'app-dashboard',
  imports: [KpiCard, LeadTable, RouterLink, StateBlock, WorkflowStatus, Icon],
  template: `
    <div class="topbar">
      <div>
        <h1>Dashboard</h1>
        <div class="sub">Resumen de prospección del workspace</div>
      </div>
      <div class="actions">
        <button class="btn primary" (click)="runNow()" [disabled]="running">
          @if (running) { <span class="spinner"></span> Ejecutando… }
          @else { <app-icon name="zap" /> Ejecutar prospección }
        </button>
      </div>
    </div>

    <div class="page">
      @if (loading && !error) {
        <div class="stack" role="status" aria-label="Cargando el resumen…">
          <div class="skel-kpis"><div class="skeleton kpi-sk"></div><div class="skeleton kpi-sk"></div><div class="skeleton kpi-sk"></div><div class="skeleton kpi-sk"></div></div>
          <div class="grid cols-2"><div class="skel-card"><div class="skeleton title"></div><div class="skeleton line"></div><div class="skeleton line short"></div></div><div class="skel-card"><div class="skeleton title"></div><div class="skeleton line"></div><div class="skeleton line short"></div></div></div>
          <div class="skel-rows"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>
        </div>
      }
      @if (!loading || error) {
      <app-state-block [error]="error">
        <div class="stack">
          <div class="kpi-grid">
            <app-kpi-card label="Leads totales" [value]="stats?.total_leads ?? 0" tone="primary" icon="users" link="/leads"
              [hint]="(stats?.relevant_leads ?? 0) + ' relevantes'" />
            <app-kpi-card label="Leads calientes" [value]="stats?.hot_leads ?? 0" tone="pos" icon="target" hint="score ≥ 70" />
            <app-kpi-card label="Score medio" [value]="stats?.avg_score ?? 0" [tone]="scoreTone(stats?.avg_score) ?? 'neutral'"
              icon="chart" [hint]="scoreHint(stats?.avg_score)" />
            <app-kpi-card label="Mensajes pendientes" [value]="stats?.pending_drafts ?? 0" icon="mail" link="/messages"
              [tone]="(stats?.pending_drafts ?? 0) > 0 ? 'warn' : 'neutral'" hint="por aprobar" />
          </div>

          <div class="grid cols-2">
            <div class="card">
              <div class="hd"><span class="tone-chip tone-info" aria-hidden="true"><app-icon name="activity" /></span><h3>Última ejecución del agente</h3><span class="spacer"></span><a class="link small" routerLink="/agent-runs">Ver todas</a></div>
              <div class="bd">
                @if (lastRun) {
                  <app-workflow-status [run]="lastRun" />
                  <div class="stat-row fill mt-4">
                    <div class="stat"><div class="n">{{ lastRun.stats['leads'] ?? 0 }}</div><div class="l">Leads</div></div>
                    <div class="stat"><div class="n">{{ lastRun.stats['posts'] ?? 0 }}</div><div class="l">Posts</div></div>
                    <div class="stat"><div class="n">{{ lastRun.stats['engagements'] ?? 0 }}</div><div class="l">Interacciones</div></div>
                  </div>
                } @else {
                  <app-state-block [empty]="true" emptyArt="chart" emptyTitle="Aún no hay ejecuciones"
                    emptyText="Lanza la primera prospección y aquí verás qué encontró el agente."
                    ctaLabel="Ejecutar prospección" (cta)="runNow()" />
                }
              </div>
            </div>

            <div class="card">
              <div class="hd"><span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="users" /></span><h3>Perfiles y cobertura</h3></div>
              <div class="bd">
                <div class="stat-row fill">
                  <div class="stat"><div class="n">{{ stats?.monitored_profiles ?? 0 }}</div><div class="l">Perfiles monitoreados</div></div>
                  <div class="stat pos"><div class="n">{{ stats?.active_profiles ?? 0 }}</div><div class="l">Activos</div></div>
                  <div class="stat"><div class="n">{{ stats?.total_runs ?? 0 }}</div><div class="l">Ejecuciones totales</div></div>
                  <div class="stat primary"><div class="n">{{ stats?.relevant_leads ?? 0 }}</div><div class="l">Leads relevantes</div></div>
                </div>
              </div>
            </div>
          </div>

          <div class="section">
            <div class="section-head">
              <h2>Leads destacados</h2>
              <span class="muted small">los 8 con mayor score</span>
            </div>
            @if (topLeads.length) {
              <div class="card clip"><app-lead-table [leads]="topLeads" (rowClick)="openLead($event)" /></div>
            } @else {
              <div class="card"><app-state-block [empty]="true" emptyArt="people" emptyTitle="Sin leads todavía"
                emptyText="Ejecuta la prospección para generarlos o importa tus contactos." ctaLabel="Importar contactos" ctaLink="/import" /></div>
            }
          </div>
        </div>
      </app-state-block>
      }
    </div>
  `,
  styles: [
    `
    `,
  ],
})
export class DashboardPage implements OnInit {
  private api = inject(ApiService);
  private router = inject(Router);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);

  loading = true;
  error: string | null = null;
  running = false;
  stats?: DashboardStats;
  lastRun?: AgentRun;
  topLeads: LeadSummary[] = [];
  scoreTone = scoreTone;

  scoreHint(avg: number | null | undefined): string {
    const t = scoreTone(avg);
    return t === 'pos' ? 'nivel alto (≥ 70)' : t === 'warn' ? 'nivel medio (40-69)' : 'nivel bajo (< 40)';
  }

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading = true;
    this.error = null;
    this.api.dashboardStats().subscribe({
      next: (s) => (this.stats = s),
      error: (e) => ((this.error = apiError(e)), (this.loading = false), this.toast.error(this.error)),
    });
    this.api.listRuns().subscribe({ next: (r) => (this.lastRun = r[0]) });
    this.api.listLeads({}).subscribe({
      next: (l) => {
        this.topLeads = l.slice(0, 8);
        this.loading = false;
      },
      error: (e) => ((this.error = apiError(e)), (this.loading = false)),
    });
  }

  runNow(): void {
    this.running = true;
    this.api.runProspecting({ posts_per_profile: 4, engagers_per_post: 12 }).subscribe({
      next: (r) => {
        this.running = false;
        this.load();
        this.live.refresh(true);
        const n = r.stats['leads'];
        this.toast.success(typeof n === 'number' ? `Prospección ejecutada: ${n} leads procesados.` : 'Prospección ejecutada.', {
          action: { label: 'Ver ejecuciones', run: () => void this.router.navigate(['/agent-runs']) },
        });
      },
      error: (e) => {
        this.running = false;
        this.toast.error(apiError(e));
        this.live.refresh(true);
      },
    });
  }

  openLead(l: LeadSummary): void {
    this.router.navigate(['/leads'], { queryParams: { id: l.id } });
  }
}
