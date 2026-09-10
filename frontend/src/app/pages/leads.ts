import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute } from '@angular/router';

import { ApiService } from '../core/api.service';
import { Draft, LeadDetail, LeadSummary } from '../core/models';
import { apiError, fmtDate } from '../core/util';
import { InteractionTimelineView } from '../shared/interaction-timeline';
import { LeadTable } from '../shared/lead-table';
import { ScoreBadge } from '../shared/score-badge';
import { SentimentBadge } from '../shared/sentiment-badge';
import { StateBlock } from '../shared/state-block';
import { StatusBadge } from '../shared/status-badge';

const STATUS_OPTIONS = [
  { value: 'new', label: 'Nuevo' },
  { value: 'qualified', label: 'Cualificado' },
  { value: 'contacted', label: 'Contactado' },
  { value: 'replied', label: 'Respondió' },
  { value: 'won', label: 'Ganado' },
  { value: 'lost', label: 'Perdido' },
  { value: 'disqualified', label: 'Descartado' },
];

@Component({
  selector: 'app-leads',
  imports: [
    FormsModule,
    InteractionTimelineView,
    LeadTable,
    StateBlock,
    ScoreBadge,
    SentimentBadge,
    StatusBadge,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Leads</h1>
        <div class="sub">{{ leads.length }} leads · clic para ver el detalle</div>
      </div>
    </div>

    <div class="page">
      <div class="toolbar">
        <input class="input" style="min-width:240px" placeholder="Buscar nombre / empresa…"
          [(ngModel)]="search" (keyup.enter)="load()" />
        <select class="select" [(ngModel)]="status" (change)="load()">
          <option value="">Todos los estados</option>
          @for (o of statusOptions; track o.value) { <option [value]="o.value">{{ o.label }}</option> }
        </select>
        <select class="select" [(ngModel)]="relevant" (change)="load()">
          <option value="">Relevancia: todas</option>
          <option value="true">Solo relevantes</option>
          <option value="false">Solo no relevantes</option>
        </select>
        <select class="select" [(ngModel)]="minScore" (change)="load()">
          <option value="">Score mínimo</option>
          <option value="40">≥ 40 (warm)</option>
          <option value="70">≥ 70 (hot)</option>
        </select>
        <button class="btn" (click)="reset()">Limpiar</button>
      </div>

      <div class="card">
        <div class="bd" style="padding:0">
          <app-state-block [loading]="loading" [error]="error" [empty]="!leads.length"
            emptyTitle="Sin leads" emptyText="Ejecuta la prospección o ajusta los filtros.">
            <app-lead-table [leads]="leads" (rowClick)="open($event)" />
          </app-state-block>
        </div>
      </div>
    </div>

    @if (selected || drawerLoading) {
      <div class="drawer-scrim" (click)="close()"></div>
      <div class="drawer">
        @if (drawerLoading) {
          <div class="state"><span class="spinner"></span></div>
        } @else if (selected) {
          <div class="dhd">
            <div>
              <h2 style="font-size:18px">{{ selected.full_name }}</h2>
              <div class="muted small">{{ selected.headline || '—' }}</div>
              <div class="chips" style="margin-top:8px">
                <app-status-badge [value]="selected.status" />
                <app-sentiment-badge [sentiment]="selected.sentiment" />
                <app-score-badge [score]="selected.score" [band]="selected.score_band" />
              </div>
            </div>
            <button class="close" (click)="close()">✕</button>
          </div>

          <div class="dbd">
            <div class="flex" style="gap:8px; flex-wrap:wrap; margin-bottom:6px">
              <select class="select" [(ngModel)]="statusModel" (change)="changeStatus()">
                @for (o of statusOptions; track o.value) { <option [value]="o.value">{{ o.label }}</option> }
              </select>
              @if (selected.linkedin_url) {
                <a class="btn sm" [href]="selected.linkedin_url" target="_blank">Ver LinkedIn ↗</a>
              }
            </div>

            <div class="section-title" style="display:flex; align-items:center; gap:8px">
              <span>Enriquecimiento</span>
              <span class="spacer"></span>
              <button class="btn sm" (click)="enrich()" [disabled]="enriching"
                title="Buscar email/empresa con el proveedor configurado">
                {{ enriching ? 'Enriqueciendo…' : '↻ Enriquecer' }}
              </button>
            </div>
            @if (selected.enrichment; as e) {
              <dl class="dl">
                <dt>Email</dt><dd>{{ e.email || '—' }}</dd>
                <dt>Empresa</dt><dd>{{ e.company || '—' }} <span class="muted small">{{ e.company_domain }}</span></dd>
                <dt>Sector</dt><dd>{{ e.industry || '—' }}</dd>
                <dt>Seniority</dt><dd>{{ e.seniority || '—' }}</dd>
                <dt>Tamaño</dt><dd>{{ e.company_size || '—' }}</dd>
                <dt>País</dt><dd>{{ e.country || '—' }}</dd>
                <dt>Fuente</dt><dd>{{ e.source }} · confianza {{ e.confidence }}</dd>
              </dl>
            } @else {
              <div class="muted small">Sin datos de enriquecimiento.</div>
            }

            <div class="section-title">Scoring</div>
            @if (selected.score_detail; as sc) {
              <div class="bubble">
                <div class="flex"><b style="font-size:18px">{{ sc.value }}</b><app-status-badge [value]="sc.band" /></div>
                <div class="muted small" style="margin-top:6px">{{ sc.rationale }}</div>
                <div style="margin-top:10px; display:flex; flex-direction:column; gap:4px">
                  @for (b of breakdown(sc.breakdown); track b.k) {
                    <div class="flex small"><span style="width:110px" class="muted">{{ b.k }}</span><b>{{ b.v }}</b></div>
                  }
                </div>
              </div>
            } @else { <div class="muted small">Sin score.</div> }

            <div class="section-title">Mensajes sugeridos</div>
            <div class="bubble" style="margin-bottom:10px">
              <div class="field" style="margin-bottom:8px">
                <textarea class="input" rows="2" [(ngModel)]="instructions"
                  placeholder="Instrucciones opcionales para el mensaje…"></textarea>
              </div>
              <div class="flex">
                <select class="select" [(ngModel)]="channel" style="width:auto">
                  <option value="linkedin">LinkedIn</option>
                  <option value="email">Email</option>
                  <option value="whatsapp">WhatsApp</option>
                </select>
                <button class="btn primary sm" (click)="generate()" [disabled]="generating">
                  {{ generating ? 'Generando…' : '✎ Generar mensaje' }}
                </button>
              </div>
            </div>
            @for (d of selected.drafts; track d.id) {
              <div class="bubble" style="margin-bottom:8px">
                <div class="flex" style="margin-bottom:6px">
                  <app-status-badge [value]="d.status" />
                  <span class="muted small">{{ d.channel }} · {{ d.created_by }}</span>
                  <span class="spacer"></span>
                  @if (d.status === 'suggested') {
                    <button class="btn sm primary" (click)="approve(d)">Aprobar</button>
                    <button class="btn sm danger" (click)="reject(d)">Rechazar</button>
                  }
                </div>
                <div>{{ d.content }}</div>
              </div>
            }
            @if (!selected.drafts.length) { <div class="muted small">Aún no hay mensajes.</div> }

            <div class="section-title">Línea de tiempo por participante</div>
            <app-interaction-timeline [timeline]="selected.interaction_timeline" />

            <div class="section-title">Historial de interacciones</div>
            @if (selected.timeline.length) {
              <div class="timeline">
                @for (t of selected.timeline; track $index) {
                  <div class="ti">
                    <div class="small"><b>{{ t.author }}</b> · {{ t.direction }} · <span class="muted">{{ date(t.created_at) }}</span></div>
                    <div class="small">{{ t.content }}</div>
                  </div>
                }
              </div>
            } @else { <div class="muted small">Sin interacciones registradas.</div> }
          </div>
        }
      </div>
    }
  `,
})
export class LeadsPage implements OnInit {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);

  leads: LeadSummary[] = [];
  loading = true;
  error: string | null = null;
  statusOptions = STATUS_OPTIONS;

  search = '';
  status = '';
  relevant = '';
  minScore = '';

  selected: LeadDetail | null = null;
  drawerLoading = false;
  statusModel = '';
  instructions = '';
  channel = 'linkedin';
  generating = false;
  enriching = false;

  date = fmtDate;

  ngOnInit(): void {
    this.load();
    const id = this.route.snapshot.queryParamMap.get('id');
    if (id) this.openById(id);
  }

  load(): void {
    this.loading = true;
    this.error = null;
    this.api
      .listLeads({
        search: this.search || undefined,
        status: this.status || undefined,
        relevant: this.relevant === '' ? undefined : this.relevant === 'true',
        min_score: this.minScore ? Number(this.minScore) : undefined,
      })
      .subscribe({
        next: (l) => {
          this.leads = l;
          this.loading = false;
        },
        error: (e) => {
          this.error = apiError(e);
          this.loading = false;
        },
      });
  }

  reset(): void {
    this.search = this.status = this.relevant = this.minScore = '';
    this.load();
  }

  open(l: LeadSummary): void {
    this.openById(l.id);
  }

  openById(id: string): void {
    this.drawerLoading = true;
    this.selected = null;
    this.api.getLead(id).subscribe({
      next: (d) => {
        this.selected = d;
        this.statusModel = d.status;
        this.drawerLoading = false;
      },
      error: (e) => {
        this.error = apiError(e);
        this.drawerLoading = false;
      },
    });
  }

  close(): void {
    this.selected = null;
  }

  changeStatus(): void {
    if (!this.selected) return;
    this.api.updateLead(this.selected.id, { status: this.statusModel }).subscribe({
      next: (d) => {
        this.selected = d;
        this.load();
      },
      error: (e) => (this.error = apiError(e)),
    });
  }

  generate(): void {
    if (!this.selected) return;
    this.generating = true;
    this.api
      .generateDraft(this.selected.id, { channel: this.channel, instructions: this.instructions || undefined })
      .subscribe({
        next: () => {
          this.generating = false;
          this.instructions = '';
          this.openById(this.selected!.id);
        },
        error: (e) => {
          this.generating = false;
          this.error = apiError(e);
        },
      });
  }

  enrich(): void {
    if (!this.selected || this.enriching) return;
    this.enriching = true;
    this.error = null;
    this.api.enrichLead(this.selected.id).subscribe({
      next: (d) => {
        this.selected = d; // endpoint returns the refreshed detail
        this.enriching = false;
      },
      error: (e) => {
        this.enriching = false;
        this.error = apiError(e);
      },
    });
  }

  approve(d: Draft): void {
    this.api.approveDraft(d.id).subscribe({ next: () => this.openById(this.selected!.id) });
  }

  reject(d: Draft): void {
    this.api.rejectDraft(d.id).subscribe({ next: () => this.openById(this.selected!.id) });
  }

  breakdown(b: Record<string, number>): { k: string; v: number }[] {
    return Object.entries(b).map(([k, v]) => ({ k, v }));
  }
}
