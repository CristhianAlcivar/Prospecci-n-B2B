import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';

import { ApiService } from '../core/api.service';
import { CompanyRunStats, InterestFilter, LeadSummary } from '../core/models';
import { apiError } from '../core/util';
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
  imports: [FormsModule, ScoreBadge, StateBlock],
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
      <div class="card" style="margin-bottom:14px">
        <div class="hd"><h3>1 · Filtro de interés (ICP)</h3></div>
        <div class="bd">
          <div class="field">
            <label>✨ Descríbelo y la IA lo arma</label>
            <textarea class="input" rows="2"
              placeholder="Ej: BPOs medianos de Ecuador con contact center; gerentes de operaciones o directores de CX"
              [(ngModel)]="aiPrompt"></textarea>
          </div>
          <button class="btn sm" (click)="generateFilter()" [disabled]="generating || aiPrompt.trim().length < 8">
            @if (generating) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Generando… }
            @else { ✨ Generar con IA }
          </button>
          @if (aiGenerated) { <span class="muted small" style="margin-left:8px">{{ aiGenerated }}</span> }
          <div class="grid" style="grid-template-columns: 1fr 1fr; gap:10px; margin-top:12px">
            <div class="field"><label>Industrias</label><input class="input" placeholder="Banca, Retail, Seguros" [(ngModel)]="fIndustries" /></div>
            <div class="field"><label>Ubicaciones</label><input class="input" placeholder="Pichincha, Guayas" [(ngModel)]="fLocations" /></div>
            <div class="field"><label>Cargos</label><input class="input" placeholder="Head of CX, Contact Center Manager" [(ngModel)]="fTitles" /></div>
            <div class="field"><label>Tamaños (rangos)</label><input class="input" placeholder="201,500 ; 501,1000" [(ngModel)]="fSizes" /></div>
          </div>
          <label class="small" style="display:flex; align-items:center; gap:6px; margin:4px 0 10px">
            <input type="checkbox" [(ngModel)]="fEnabled" /> Activado (corre cada semana)
          </label>
          <button class="btn sm primary" (click)="saveFilter()" [disabled]="savingFilter">{{ savingFilter ? 'Guardando…' : 'Guardar filtro' }}</button>
          @if (filterSaved) { <span class="muted small" style="margin-left:8px">{{ filterSaved }}</span> }
        </div>
      </div>

      <!-- Execution sits right below the filter: define -> run. -->
      <div class="card" style="margin-bottom:14px">
        <div class="hd"><h3>2 · Ejecutar</h3></div>
        <div class="bd">
          <div class="muted small" style="margin-bottom:10px">
            Descubre empresas con el filtro, detecta su tecnología, las investiga con IA, las califica y guarda contactos.
          </div>
          <button class="btn primary" (click)="run()" [disabled]="running">
            @if (running) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Ejecutando… }
            @else { ▶ Ejecutar pipeline }
          </button>
          @if (runSummary) {
            <div style="margin-top:12px; padding:10px 14px; border-radius:10px; color:var(--pos); background:var(--pos-bg); border:1px solid #bbf7d0">✓ {{ runSummary }}</div>
          }
          @if (actionError) {
            <div style="margin-top:12px; padding:10px 14px; border-radius:10px; color:var(--neg); background:var(--neg-bg); border:1px solid #fecaca">⚠️ {{ actionError }}</div>
          }
        </div>
      </div>

      <h3 style="margin:18px 0 10px">Leads por etapa <span class="muted small" style="font-weight:400">· clic para abrir el detalle</span></h3>
      <app-state-block [loading]="loading" [error]="error">
        <div class="kanban">
          @for (s of stages; track s.key) {
            <div class="col">
              <div class="chd">
                {{ s.label }}
                <span class="spacer"></span>
                <span class="badge gray">{{ group(s.key).length }}</span>
              </div>
              <div class="clist">
                @for (lead of group(s.key); track lead.id) {
                  <div class="kcard" (click)="open(lead)">
                    <div class="knm">{{ lead.full_name }}</div>
                    <div class="muted small truncate">{{ lead.company || lead.headline || '—' }}</div>
                    <div style="margin-top:8px"><app-score-badge [score]="lead.score" [band]="lead.score_band" /></div>
                  </div>
                }
                @if (!group(s.key).length) { <div class="muted small" style="padding:6px">—</div> }
              </div>
            </div>
          }
        </div>
      </app-state-block>
    </div>
  `,
})
export class PipelinePage implements OnInit {
  private api = inject(ApiService);
  private router = inject(Router);

  leads: LeadSummary[] = [];
  loading = true;
  /** Kanban load error (state-block); filter/run failures use actionError. */
  error: string | null = null;
  actionError: string | null = null;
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
  filterSaved: string | null = null;

  aiPrompt = '';
  generating = false;
  aiGenerated: string | null = null;

  running = false;
  runSummary: string | null = null;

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

  open(l: LeadSummary): void {
    this.router.navigate(['/leads'], { queryParams: { id: l.id } });
  }

  loadFilter(): void {
    this.api.getInterestFilter().subscribe({
      next: (f) => this.applyFilter(f),
      error: (e) => (this.actionError = apiError(e)),
    });
  }

  generateFilter(): void {
    this.generating = true;
    this.aiGenerated = null;
    this.actionError = null;
    this.api.buildInterestFilterFromPrompt(this.aiPrompt.trim()).subscribe({
      next: (f) => {
        this.generating = false;
        this.applyFilter(f);
        this.aiGenerated = 'Filtro generado por IA — revísalo y pulsa "Guardar filtro".';
      },
      error: (e) => {
        this.generating = false;
        this.actionError = apiError(e);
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
    this.filterSaved = null;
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
        this.filterSaved = 'Guardado';
      },
      error: (e) => {
        this.savingFilter = false;
        this.actionError = apiError(e);
      },
    });
  }

  run(): void {
    this.running = true;
    this.actionError = null;
    this.runSummary = null;
    this.api.runCompanyPipeline().subscribe({
      next: (r) => {
        this.running = false;
        const s = r.stats as unknown as CompanyRunStats;
        if (s.error) {
          this.actionError = s.error;
        } else {
          this.runSummary = `${s.companies ?? 0} empresas · ${s.qualified ?? 0} calificadas · ${s.researched ?? 0} investigadas con IA · ${s.contacts_saved ?? 0} contactos guardados`;
        }
        // The run may have created leads from saved contacts; refresh the board.
        this.loadLeads();
      },
      error: (e) => {
        this.running = false;
        if (e?.status === 0) {
          // The proxy drops long requests; the backend keeps working. Same
          // reassurance message the old CompaniesPage showed.
          this.runSummary =
            'La ejecución continúa en segundo plano (la investigación profunda tarda varios minutos). ' +
            'Revisa "Ejecuciones del agente" y recarga esta página al terminar.';
        } else {
          this.actionError = apiError(e);
        }
        this.loadLeads();
      },
    });
  }

  private split(s: string): string[] {
    return s.split(',').map((x) => x.trim()).filter(Boolean);
  }
}
