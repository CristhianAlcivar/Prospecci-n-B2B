import { Component, OnInit, inject } from '@angular/core';
import { Router } from '@angular/router';

import { ApiService } from '../core/api.service';
import { AgentRun, DashboardStats, LeadSummary } from '../core/models';
import { apiError } from '../core/util';
import { KpiCard } from '../shared/kpi-card';
import { LeadTable } from '../shared/lead-table';
import { StateBlock } from '../shared/state-block';
import { WorkflowStatus } from '../shared/workflow-status';

@Component({
  selector: 'app-dashboard',
  imports: [KpiCard, LeadTable, StateBlock, WorkflowStatus],
  template: `
    <div class="topbar">
      <div>
        <h1>Dashboard</h1>
        <div class="sub">Resumen de prospección del workspace</div>
      </div>
      <div class="spacer"></div>
      <button class="btn primary" (click)="runNow()" [disabled]="running">
        @if (running) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Ejecutando… }
        @else { ▶ Ejecutar prospección }
      </button>
    </div>

    <div class="page">
      <app-state-block [loading]="loading" [error]="error">
        <div class="grid cols-4" style="margin-bottom:16px">
          <app-kpi-card label="Leads totales" [value]="stats?.total_leads ?? 0" [hint]="(stats?.relevant_leads ?? 0) + ' relevantes'" />
          <app-kpi-card label="Leads calientes" [value]="stats?.hot_leads ?? 0" hint="score ≥ 70" />
          <app-kpi-card label="Score medio" [value]="stats?.avg_score ?? 0" />
          <app-kpi-card label="Mensajes pendientes" [value]="stats?.pending_drafts ?? 0" hint="por aprobar" />
        </div>

        <div class="grid cols-2">
          <div class="card">
            <div class="hd"><h3>Última ejecución del agente</h3></div>
            <div class="bd">
              @if (lastRun) {
                <app-workflow-status [run]="lastRun" />
                <div class="grid cols-3" style="margin-top:14px">
                  <div><div class="muted small">Leads</div><b>{{ lastRun.stats['leads'] ?? 0 }}</b></div>
                  <div><div class="muted small">Posts</div><b>{{ lastRun.stats['posts'] ?? 0 }}</b></div>
                  <div><div class="muted small">Interacciones</div><b>{{ lastRun.stats['engagements'] ?? 0 }}</b></div>
                </div>
              } @else {
                <div class="muted">Aún no hay ejecuciones. Pulsa «Ejecutar prospección».</div>
              }
            </div>
          </div>

          <div class="card">
            <div class="hd"><h3>Perfiles & cobertura</h3></div>
            <div class="bd">
              <div class="grid cols-2">
                <div><div class="muted small">Perfiles monitoreados</div><div class="value" style="font-size:22px">{{ stats?.monitored_profiles ?? 0 }}</div></div>
                <div><div class="muted small">Activos</div><div class="value" style="font-size:22px">{{ stats?.active_profiles ?? 0 }}</div></div>
                <div><div class="muted small">Ejecuciones totales</div><div class="value" style="font-size:22px">{{ stats?.total_runs ?? 0 }}</div></div>
                <div><div class="muted small">Leads relevantes</div><div class="value" style="font-size:22px">{{ stats?.relevant_leads ?? 0 }}</div></div>
              </div>
            </div>
          </div>
        </div>

        <div class="card" style="margin-top:16px">
          <div class="hd"><h3>Leads destacados</h3><span class="spacer"></span><span class="muted small">top por score</span></div>
          <div class="bd" style="padding:0">
            @if (topLeads.length) {
              <app-lead-table [leads]="topLeads" (rowClick)="openLead($event)" />
            } @else {
              <div class="state"><div class="ico">🗂️</div><h4>Sin leads todavía</h4><div>Ejecuta la prospección para generarlos.</div></div>
            }
          </div>
        </div>
      </app-state-block>
    </div>
  `,
})
export class DashboardPage implements OnInit {
  private api = inject(ApiService);
  private router = inject(Router);

  loading = true;
  error: string | null = null;
  running = false;
  stats?: DashboardStats;
  lastRun?: AgentRun;
  topLeads: LeadSummary[] = [];

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading = true;
    this.error = null;
    this.api.dashboardStats().subscribe({
      next: (s) => (this.stats = s),
      error: (e) => ((this.error = apiError(e)), (this.loading = false)),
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
      next: () => {
        this.running = false;
        this.load();
      },
      error: (e) => {
        this.running = false;
        this.error = apiError(e);
      },
    });
  }

  openLead(l: LeadSummary): void {
    this.router.navigate(['/leads'], { queryParams: { id: l.id } });
  }
}
