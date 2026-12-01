import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { Draft, LeadDetail, LeadSummary } from '../core/models';
import { LiveCountsService } from '../core/live-counts.service';
import { activityClass, activityIcon } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError, fmtDate } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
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
    RouterLink,
    Icon,
    KpiCard,
    InteractionTimelineView,
    LeadTable,
    StateBlock,
    ScoreBadge,
    SentimentBadge,
    StatusBadge,
  ],
  styles: [
    `
      .drawer-skel { padding: var(--sp-5); }
      /* Desglose del score: etiqueta + valor en dos columnas compactas. */
      .breakdown { display: grid; grid-template-columns: minmax(110px, max-content) 1fr; gap: var(--sp-1) var(--sp-3); font-size: var(--fs-xs); }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Leads</h1>
        <div class="sub">{{ leads.length }} leads · clic en uno para ver su detalle, puntuación y mensajes</div>
      </div>
      <div class="actions">
        <a class="btn primary" routerLink="/import"><app-icon name="upload" /> Importar leads</a>
      </div>
    </div>

    <div class="page">
      @if (!loading && !error && leads.length) {
        <div class="kpi-grid">
          <app-kpi-card label="Leads en la vista" [value]="leads.length" tone="primary" icon="users" />
          <app-kpi-card label="Relevantes" [value]="relevantCount" tone="pos" icon="check-circle" hint="encajan con tu perfil" />
          <app-kpi-card label="Score alto" [value]="hotCount" [tone]="hotCount ? 'pos' : 'neutral'" icon="target" hint="score ≥ 70" />
          <app-kpi-card label="Respondieron" [value]="repliedCount" [tone]="repliedCount ? 'info' : 'neutral'" icon="message" hint="conversación abierta" />
        </div>
      }
      <div class="toolbar">
        <input class="input search" placeholder="Buscar nombre / empresa…" aria-label="Buscar leads"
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
          <option value="40">≥ 40 (medio)</option>
          <option value="70">≥ 70 (alto)</option>
        </select>
        @if (hasFilters) { <button class="btn ghost" (click)="reset()"><app-icon name="x" [size]="14" /> Limpiar filtros</button> }
      </div>

      <div class="card clip">
        <div class="bd flush">
          <app-state-block [loading]="loading" [error]="error" [empty]="!leads.length" [skeleton]="6"
            emptyArt="people" [emptyTitle]="hasFilters ? 'Ningún lead coincide' : 'Aún no tienes leads'"
            [emptyText]="hasFilters ? 'Prueba con otro estado o baja el score mínimo.' : 'Importa tus contactos o ejecuta el pipeline para que el agente encuentre prospectos.'"
            [ctaLabel]="hasFilters ? 'Limpiar filtros' : 'Importar leads'" [ctaLink]="hasFilters ? null : '/import'" (cta)="reset()">
            <app-lead-table [leads]="leads" (rowClick)="open($event)" />
          </app-state-block>
        </div>
      </div>
    </div>

    @if (selected || drawerLoading) {
      <div class="drawer-scrim" (click)="close()"></div>
      <aside class="drawer">
        @if (drawerLoading) {
          <div class="drawer-skel" role="status" aria-label="Cargando lead…">
            <div class="skeleton title"></div><div class="skeleton line"></div><div class="skeleton block mt-4"></div><div class="skeleton block mt-4"></div>
          </div>
        } @else if (selected) {
          <div class="dhd">
            <div class="grow">
              <h2>{{ selected.full_name }}</h2>
              <div class="muted small">{{ selected.headline || '—' }}</div>
              <div class="chips mt-2">
                <app-status-badge [value]="selected.status" />
                <app-sentiment-badge [sentiment]="selected.sentiment" />
                <app-score-badge [score]="selected.score" [band]="selected.score_band" />
              </div>
            </div>
            <button class="close" (click)="close()" aria-label="Cerrar"><app-icon name="x" /></button>
          </div>

          <div class="dbd">
            <div class="row sm">
              <span class="filter-label">Estado</span>
              <select class="select w-auto" [(ngModel)]="statusModel" (change)="changeStatus()">
                @for (o of statusOptions; track o.value) { <option [value]="o.value">{{ o.label }}</option> }
              </select>
              @if (selected.linkedin_url) {
                <a class="btn ml-auto" [href]="selected.linkedin_url" target="_blank" rel="noopener">Ver LinkedIn <app-icon name="external" [size]="14" /></a>
              }
            </div>

            <div class="row sm between mt-5 mb-2">
              <div class="section-title m-0">Enriquecimiento</div>
              <button class="btn sm" (click)="enrich()" [disabled]="enriching"
                title="Buscar email/empresa con el proveedor configurado">
                @if (enriching) { <span class="spinner"></span> Enriqueciendo… } @else { <app-icon name="refresh" [size]="14" /> Enriquecer }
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
                <div class="row sm"><b class="text-lg tabular display">{{ sc.value }}</b><app-status-badge [value]="sc.band" /></div>
                <div class="muted small mt-2">{{ sc.rationale }}</div>
                <div class="breakdown mt-3">
                  @for (b of breakdown(sc.breakdown); track b.k) {
                    <span class="muted">{{ b.k }}</span><b class="tabular">{{ b.v }}</b>
                  }
                </div>
              </div>
            } @else { <div class="muted small">Sin score.</div> }

            <div class="section-title">Mensajes sugeridos</div>
            <div class="box ai stack sm">
              <textarea class="input" rows="2" [(ngModel)]="instructions"
                placeholder="Instrucciones opcionales para el mensaje…"></textarea>
              <div class="row sm">
                <select class="select w-auto" [(ngModel)]="channel">
                  <option value="linkedin">LinkedIn</option>
                  <option value="email">Email</option>
                  <option value="whatsapp">WhatsApp</option>
                </select>
                <button class="btn ai" (click)="generate()" [disabled]="generating">
                  @if (generating) { <span class="spinner"></span> Generando… } @else { <app-icon name="sparkles" /> Generar mensaje }
                </button>
              </div>
            </div>
            @if (selected.drafts.length) {
              <div class="stack sm mt-3">
                @for (d of selected.drafts; track d.id) {
                  <div class="bubble box ai">
                    <div class="row sm mb-2">
                      <span class="tone-chip sm {{ chanCls(d.channel) }}" aria-hidden="true"><app-icon [name]="chanIcon(d.channel)" /></span>
                      <app-status-badge [value]="d.status" />
                      <span class="muted small">{{ d.channel }} · {{ d.created_by }}</span>
                      <span class="spacer"></span>
                      @if (d.status === 'suggested') {
                        <button class="btn sm primary" (click)="approve(d)"><app-icon name="check" [size]="13" /> Aprobar</button>
                        <button class="btn sm" (click)="reject(d)"><app-icon name="x" [size]="13" /> Rechazar</button>
                      }
                    </div>
                    <div class="pre-line break">{{ d.content }}</div>
                  </div>
                }
              </div>
            } @else {
              <div class="muted small mt-3">Aún no hay mensajes para este lead. Elige un canal y pulsa «Generar mensaje».</div>
            }

            <div class="section-title">Línea de tiempo por participante</div>
            <app-interaction-timeline [timeline]="selected.interaction_timeline" />

            <div class="section-title">Historial de interacciones</div>
            @if (selected.timeline.length) {
              <div class="timeline">
                @for (t of selected.timeline; track $index) {
                  <div class="ti">
                    <div class="small"><b>{{ t.author }}</b> · {{ t.direction }} · <span class="muted">{{ date(t.created_at) }}</span></div>
                    <div class="small break">{{ t.content }}</div>
                  </div>
                }
              </div>
            } @else { <div class="muted small">Sin interacciones registradas.</div> }
          </div>
        }
      </aside>
    }
  `,
})
export class LeadsPage implements OnInit {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);

  chanIcon = activityIcon;
  chanCls = activityClass;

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

  get hasFilters(): boolean {
    return !!(this.search || this.status || this.relevant || this.minScore);
  }
  get relevantCount(): number {
    return this.leads.filter((l) => l.relevant === true).length;
  }
  get hotCount(): number {
    return this.leads.filter((l) => (l.score ?? 0) >= 70).length;
  }
  get repliedCount(): number {
    return this.leads.filter((l) => l.status === 'replied').length;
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
          this.toast.error(this.error);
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
        this.drawerLoading = false;
        this.toast.error(apiError(e));
      },
    });
  }

  close(): void {
    this.selected = null;
  }

  changeStatus(): void {
    if (!this.selected) return;
    const id = this.selected.id;
    const previous = this.selected.status;
    if (this.statusModel === previous) return;
    this.api.updateLead(id, { status: this.statusModel }).subscribe({
      next: (d) => {
        this.selected = d;
        this.load();
        this.toast.success(`Estado cambiado a «${this.statusLabel(d.status)}».`, {
          action: { label: 'Deshacer', run: () => this.undoStatus(id, previous) },
        });
      },
      error: (e) => {
        this.statusModel = previous;
        this.toast.error(apiError(e));
      },
    });
  }

  /** Inversa de "cambiar estado": vuelve a poner el estado anterior. */
  private undoStatus(id: string, previous: string): void {
    this.api.updateLead(id, { status: previous }).subscribe({
      next: (d) => {
        if (this.selected?.id === id) {
          this.selected = d;
          this.statusModel = d.status;
        }
        this.load();
        this.toast.info(`Estado restaurado a «${this.statusLabel(previous)}».`);
      },
      error: (e) => this.toast.error(apiError(e)),
    });
  }

  statusLabel(v: string): string {
    return STATUS_OPTIONS.find((o) => o.value === v)?.label ?? v;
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
          this.toast.success('Mensaje generado. Revísalo y apruébalo para enviarlo.');
          this.live.refresh(true);
        },
        error: (e) => {
          this.generating = false;
          this.toast.error(apiError(e));
        },
      });
  }

  enrich(): void {
    if (!this.selected || this.enriching) return;
    this.enriching = true;
    this.api.enrichLead(this.selected.id).subscribe({
      next: (d) => {
        this.selected = d; // endpoint returns the refreshed detail
        this.enriching = false;
        this.toast.success('Datos del lead enriquecidos.');
      },
      error: (e) => {
        this.enriching = false;
        this.toast.error(apiError(e));
      },
    });
  }

  approve(d: Draft): void {
    this.api.approveDraft(d.id).subscribe({
      next: () => {
        this.openById(this.selected!.id);
        this.toast.success('Mensaje aprobado.');
        this.live.refresh(true);
      },
      error: (e) => this.toast.error(apiError(e)),
    });
  }

  reject(d: Draft): void {
    this.api.rejectDraft(d.id).subscribe({
      next: () => {
        this.openById(this.selected!.id);
        this.toast.info('Mensaje rechazado.');
        this.live.refresh(true);
      },
      error: (e) => this.toast.error(apiError(e)),
    });
  }

  breakdown(b: Record<string, number>): { k: string; v: number }[] {
    return Object.entries(b).map(([k, v]) => ({ k, v }));
  }
}
