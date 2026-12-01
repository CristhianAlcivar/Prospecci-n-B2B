import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';

import { ApiService } from '../core/api.service';
import { CompanyRunStats, InterestFilter, LeadSummary } from '../core/models';
import { LiveCountsService } from '../core/live-counts.service';
import { avatarClass, leadStageClass } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { ScoreBadge } from '../shared/score-badge';
import { StateBlock } from '../shared/state-block';

const STAGES = [
  { key: 'discovery', label: 'Descubrimiento' },
  { key: 'qualification', label: 'Cualificación' },
  { key: 'outreach', label: 'Contacto' },
  { key: 'conversation', label: 'Conversación' },
  { key: 'opportunity', label: 'Oportunidad' },
  { key: 'closed', label: 'Cerrado' },
];

@Component({
  selector: 'app-pipeline',
  imports: [FormsModule, Icon, KpiCard, ScoreBadge, StateBlock],
  template: `
    <div class="topbar">
      <div>
        <h1>Ejecutar pipeline</h1>
        <div class="sub">Define el filtro de descubrimiento, ejecuta el pipeline semanal y sigue tus leads por etapa.</div>
      </div>
    </div>
    <div class="page">
      <!-- The interest-filter form used to live inside "Empresas calificadas";
           it moved here so defining the filter and running the pipeline are one
           natural flow (define -> execute) instead of a search scattered on a
           list page. All models/API calls/loading states came along with it. -->
      <div class="with-aside right">
        <div class="card">
          <div class="hd"><span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="target" /></span><h3>1 · Filtro de interés (ICP)</h3></div>
          <div class="bd">
            <div class="box ai">
              <div class="field">
                <label for="pl-ai" class="row xs"><app-icon name="sparkles" /> Descríbelo y la IA lo arma</label>
                <textarea id="pl-ai" class="input" rows="2"
                  placeholder="Ej: BPOs medianos de Ecuador con contact center; gerentes de operaciones o directores de CX"
                  [(ngModel)]="aiPrompt"></textarea>
              </div>
              <div class="row sm">
                <button class="btn ai sm" (click)="generateFilter()" [disabled]="generating || aiPrompt.trim().length < 8">
                  @if (generating) { <span class="spinner"></span> Generando… }
                  @else { <app-icon name="sparkles" /> Generar con IA }
                </button>
                @if (aiGenerated) { <span class="muted small">{{ aiGenerated }}</span> }
              </div>
            </div>
            <div class="form-grid mt-4">
              <div class="field"><label>Industrias</label><input class="input" placeholder="Banca, Retail, Seguros" [(ngModel)]="fIndustries" /></div>
              <div class="field"><label>Ubicaciones</label><input class="input" placeholder="Pichincha, Guayas" [(ngModel)]="fLocations" /></div>
              <div class="field"><label>Cargos</label><input class="input" placeholder="Head of CX, Contact Center Manager" [(ngModel)]="fTitles" /></div>
              <div class="field"><label>Tamaños (rangos)</label><input class="input" placeholder="201,500 ; 501,1000" [(ngModel)]="fSizes" /></div>
            </div>
          </div>
          <div class="ft">
            <label class="check">
              <input type="checkbox" [(ngModel)]="fEnabled" /> Activado (corre cada semana)
            </label>
            <div class="spacer"></div>
            <button class="btn" (click)="saveFilter()" [disabled]="savingFilter">
              @if (savingFilter) { <span class="spinner"></span> Guardando… }
              @else { <app-icon name="check" /> Guardar filtro }
            </button>
          </div>
        </div>

        <!-- Execution sits right next to the filter: define -> run. -->
        <div class="card">
          <div class="hd"><span class="tone-chip tone-signal" aria-hidden="true"><app-icon name="zap" /></span><h3>2 · Ejecutar</h3></div>
          <div class="bd stack md">
            <div class="muted text-sm">
              Descubre empresas con el filtro, detecta su tecnología, las investiga con IA, las califica y guarda contactos.
            </div>
            <button class="btn primary lg block" (click)="run()" [disabled]="running">
              @if (running) { <span class="spinner"></span> Ejecutando… }
              @else { <app-icon name="zap" [size]="18" /> Ejecutar pipeline }
            </button>
            @if (running) {
              <div class="muted small" role="status">La investigación profunda puede tardar varios minutos. Puedes seguir trabajando en otra pantalla.</div>
            }
            @if (runStats; as r) {
              <div class="stat-row fill" aria-label="Resultado de la última ejecución">
                <div class="stat"><div class="n">{{ r.companies }}</div><div class="l">Empresas</div></div>
                <div class="stat pos"><div class="n">{{ r.qualified }}</div><div class="l">Calificadas</div></div>
                <div class="stat primary"><div class="n">{{ r.researched }}</div><div class="l">Investigadas</div></div>
                <div class="stat"><div class="n">{{ r.contacts }}</div><div class="l">Contactos</div></div>
              </div>
            }
          </div>
        </div>
      </div>

      <div class="section">
        <div class="section-head">
          <h2>Leads por etapa</h2>
          @if (leads.length) { <span class="muted small">Clic en un lead para abrir el detalle</span> }
        </div>
        @if (!loading && !error && leads.length) {
          <div class="kpi-grid">
            <app-kpi-card label="Leads en el tablero" [value]="leads.length" tone="primary" icon="users" link="/leads" />
            <app-kpi-card label="En contacto o conversación" [value]="count('outreach') + count('conversation')" tone="info" icon="message" />
            <app-kpi-card label="Oportunidades" [value]="count('opportunity')" tone="pos" icon="target" />
            <app-kpi-card label="Sin puntuar" [value]="unscored" [tone]="unscored ? 'warn' : 'neutral'" icon="clock" hint="aún sin score" />
          </div>
        }
        <app-state-block [loading]="loading" [error]="error" [empty]="!loading && !error && !leads.length" [skeleton]="4"
          emptyArt="people" emptyTitle="Aún no hay leads en el tablero"
          emptyText="Ejecuta el pipeline para que el agente cree leads a partir de las empresas calificadas, o importa los tuyos."
          ctaLabel="Importar leads" ctaLink="/import">
          <div class="kanban">
            @for (s of stages; track s.key) {
              <div class="col {{ stageCls(s.key) }}">
                <div class="chd">
                  <span class="dot" aria-hidden="true"></span>
                  <span class="fg-tone">{{ s.label }}</span>
                  <span class="spacer"></span>
                  <span class="badge {{ stageCls(s.key) }}">{{ group(s.key).length }}</span>
                </div>
                <div class="clist">
                  @for (lead of group(s.key); track lead.id) {
                    <div class="kcard {{ stageCls(s.key) }}" tabindex="0" role="link" (click)="open(lead)" (keydown.enter)="open(lead)">
                      <div class="row sm nowrap">
                        <span class="avatar sm round {{ avatar(lead.full_name) }}" aria-hidden="true">{{ (lead.full_name || '?').slice(0, 1) }}</span>
                        <div class="min-0">
                          <div class="knm truncate">{{ lead.full_name }}</div>
                          <div class="muted small truncate">{{ lead.company || lead.headline || '—' }}</div>
                        </div>
                      </div>
                      <div class="mt-2"><app-score-badge [score]="lead.score" [band]="lead.score_band" /></div>
                    </div>
                  }
                  @if (!group(s.key).length) { <div class="muted small text-center p-2">Sin leads</div> }
                </div>
              </div>
            }
          </div>
        </app-state-block>
      </div>
    </div>
  `,
})
export class PipelinePage implements OnInit {
  private api = inject(ApiService);
  private router = inject(Router);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);

  stageCls = leadStageClass;
  avatar = avatarClass;

  leads: LeadSummary[] = [];
  loading = true;
  /** Error al cargar el tablero (state-block); los fallos de filtro/ejecución salen como aviso. */
  error: string | null = null;
  stages = STAGES;

  // --- Interest filter (moved from CompaniesPage; same fields/semantics) ---
  fName = 'Filtro de interés';
  fTitles = '';
  fSeniorities = '';
  fIndustries = '';
  fLocations = '';
  fSizes = '';
  fKeywords = '';
  fEnabled = true;
  savingFilter = false;
  /** Último filtro guardado: permite "Deshacer" tras guardar. */
  private savedFilter: InterestFilter | null = null;

  aiPrompt = '';
  generating = false;
  aiGenerated: string | null = null;

  running = false;
  runStats: { companies: number; qualified: number; researched: number; contacts: number } | null = null;

  ngOnInit(): void {
    this.loadFilter();
    this.loadLeads();
  }

  loadLeads(): void {
    this.loading = true;
    this.api.listLeads({}).subscribe({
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

  group(stage: string): LeadSummary[] {
    return this.leads.filter((l) => l.pipeline_stage === stage);
  }

  count(stage: string): number {
    return this.group(stage).length;
  }

  get unscored(): number {
    return this.leads.filter((l) => l.score === null).length;
  }

  open(l: LeadSummary): void {
    this.router.navigate(['/leads'], { queryParams: { id: l.id } });
  }

  loadFilter(): void {
    this.api.getInterestFilter().subscribe({
      next: (f) => {
        this.savedFilter = f;
        this.applyFilter(f);
      },
      error: (e) => this.toast.error(apiError(e)),
    });
  }

  generateFilter(): void {
    this.generating = true;
    this.aiGenerated = null;
    this.api.buildInterestFilterFromPrompt(this.aiPrompt.trim()).subscribe({
      next: (f) => {
        this.generating = false;
        this.applyFilter(f);
        this.aiGenerated = 'Filtro generado por IA — revísalo y pulsa "Guardar filtro".';
        this.toast.success('Filtro generado. Revísalo y guárdalo para usarlo.');
      },
      error: (e) => {
        this.generating = false;
        this.toast.error(apiError(e));
      },
    });
  }

  private applyFilter(f: InterestFilter): void {
    this.fName = f.name;
    this.fTitles = f.titles.join(', ');
    this.fSeniorities = f.seniorities.join(', ');
    this.fIndustries = f.industries.join(', ');
    this.fLocations = f.org_locations.join(', ');
    this.fSizes = (f.employee_ranges || []).join(' ; ');
    this.fKeywords = f.keywords || '';
    this.fEnabled = f.enabled;
  }

  saveFilter(): void {
    this.savingFilter = true;
    const previous = this.savedFilter;
    const body: InterestFilter = {
      name: this.fName.trim() || 'Filtro de interés',
      titles: this.split(this.fTitles),
      seniorities: this.split(this.fSeniorities),
      industries: this.split(this.fIndustries),
      org_locations: this.split(this.fLocations),
      employee_ranges: this.fSizes.split(';').map((x) => x.trim()).filter(Boolean),
      keywords: this.fKeywords.trim() || null,
      enabled: this.fEnabled,
    };
    this.api.saveInterestFilter(body).subscribe({
      next: () => {
        this.savingFilter = false;
        this.savedFilter = body;
        this.toast.success(
          body.enabled ? 'Filtro guardado. Se ejecutará cada semana.' : 'Filtro guardado (desactivado).',
          previous ? { action: { label: 'Deshacer', run: () => this.restoreFilter(previous) } } : undefined,
        );
      },
      error: (e) => {
        this.savingFilter = false;
        this.toast.error(apiError(e));
      },
    });
  }

  /** Inversa de "Guardar filtro": vuelve a guardar el que había antes. */
  private restoreFilter(f: InterestFilter): void {
    this.api.saveInterestFilter(f).subscribe({
      next: () => {
        this.savedFilter = f;
        this.applyFilter(f);
        this.toast.info('Filtro anterior restaurado.');
      },
      error: (e) => this.toast.error(apiError(e)),
    });
  }

  run(): void {
    this.running = true;
    this.runStats = null;
    this.api.runCompanyPipeline().subscribe({
      next: (r) => {
        this.running = false;
        const s = r.stats as unknown as CompanyRunStats;
        if (s.error) {
          this.toast.error(s.error);
        } else {
          this.runStats = {
            companies: s.companies ?? 0,
            qualified: s.qualified ?? 0,
            researched: s.researched ?? 0,
            contacts: s.contacts_saved ?? 0,
          };
          this.toast.success(`Pipeline ejecutado: ${this.runStats.companies} empresas, ${this.runStats.qualified} calificadas.`, {
            action: { label: 'Ver empresas', run: () => void this.router.navigate(['/companies']) },
          });
        }
        this.live.refresh(true);
        // The run may have created leads from saved contacts; refresh the board.
        this.loadLeads();
      },
      error: (e) => {
        this.running = false;
        if (e?.status === 0) {
          // The proxy drops long requests; the backend keeps working. Same
          // reassurance message the old CompaniesPage showed.
          this.toast.info(
            'La ejecución continúa en segundo plano (la investigación profunda tarda varios minutos). ' +
              'Revisa "Ejecuciones del agente" y recarga esta página al terminar.',
            { durationMs: 10000, action: { label: 'Ver ejecuciones', run: () => void this.router.navigate(['/agent-runs']) } },
          );
        } else {
          this.toast.error(apiError(e));
        }
        this.live.refresh(true);
        this.loadLeads();
      },
    });
  }

  private split(s: string): string[] {
    return s.split(',').map((x) => x.trim()).filter(Boolean);
  }
}
