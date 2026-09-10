import { Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';

import { ApiService } from '../core/api.service';
import { TechDetection } from '../core/models';
import { apiError, fmtDate } from '../core/util';
import { StateBlock } from '../shared/state-block';

@Component({
  selector: 'app-analyze',
  imports: [FormsModule, StateBlock],
  template: `
    <div class="topbar">
      <div>
        <h1>Analizar empresas</h1>
        <div class="sub">Detecta qué tecnología usa cada web (Genesys / competidores) por su dominio</div>
      </div>
    </div>

    <div class="page">
      <div class="grid" style="grid-template-columns: 360px 1fr">
        <div class="card" style="align-self:start">
          <div class="hd"><h3>Dominios</h3></div>
          <div class="bd">
            <div class="field">
              <label>Un dominio por línea (o separados por coma)</label>
              <textarea class="input" rows="8" placeholder="acme.com, otra-empresa.com" [(ngModel)]="raw"></textarea>
            </div>
            @if (error) { <div class="err-text" style="margin-bottom:10px">{{ error }}</div> }
            <button class="btn primary" (click)="analyze()" [disabled]="loading || !raw.trim()">
              @if (loading) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Analizando… }
              @else { Analizar }
            </button>
            <div class="muted small" style="margin-top:10px">
              Usa la <b>web</b> de la empresa (no LinkedIn). El catálogo de tecnologías se edita en
              <span class="mono">signatures.py</span>.
            </div>
          </div>
        </div>

        <div class="card">
          <div class="hd"><h3>Resultados ({{ results.length }})</h3></div>
          <div class="bd" style="padding:0">
            @if (saveableCount()) {
              <div class="flex" style="padding:10px 14px; gap:10px; align-items:center">
                <button class="btn sm primary" (click)="saveAsLeads()" [disabled]="saving">
                  {{ saving ? 'Guardando…' : '＋ Guardar como leads (' + saveableCount() + ')' }}
                </button>
                @if (saved) { <span class="muted small">{{ saved }}</span> }
              </div>
            }
            <app-state-block [loading]="loading" [error]="error" [empty]="ran && !results.length"
              emptyTitle="Sin resultados" emptyText="Pega dominios y pulsa Analizar.">
              <div class="table-wrap" style="border:0">
                <table class="tbl">
                  <thead><tr><th>Empresa</th><th>CCaaS</th><th>Stack</th><th>Contacto</th></tr></thead>
                  <tbody>
                    @for (r of results; track r.domain) {
                      <tr style="cursor:pointer" (click)="open(r)">
                        <td class="cell-name">{{ r.title || r.domain }}<div class="muted small mono">{{ r.domain }}</div></td>
                        <td><span [class]="badge(r.category)">{{ r.verdict }}</span></td>
                        <td class="small">{{ r.stack.length ? r.stack.join(', ') : '—' }}</td>
                        <td class="small">
                          @if (r.linkedin_url) { <span class="badge blue">in</span> }
                          @if (r.emails.length) { <span class="badge gray">✉ {{ r.emails.length }}</span> }
                          @if (!r.linkedin_url && !r.emails.length) { <span class="muted">—</span> }
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            </app-state-block>
          </div>
        </div>
      </div>
    </div>

    @if (selected) {
      <div class="drawer-scrim" (click)="close()"></div>
      <div class="drawer">
        <div class="dhd">
          <div>
            <h2 style="font-size:18px">{{ selected.title || selected.domain }}</h2>
            <a class="muted small mono" [href]="'https://' + selected.domain" target="_blank">{{ selected.domain }} ↗</a>
            <div class="chips" style="margin-top:8px"><span [class]="badge(selected.category)">{{ selected.verdict }}</span></div>
          </div>
          <button class="close" (click)="close()">✕</button>
        </div>
        <div class="dbd">
          @if (selected.description) {
            <div class="section-title">Descripción del sitio</div>
            <div class="bubble">{{ selected.description }}</div>
          }

          <div class="section-title">Tecnología CCaaS</div>
          <div class="bubble">
            @if (selected.technologies.length) {
              <div class="chips">@for (t of selected.technologies; track t) { <span [class]="badge(selected.category)">{{ t }}</span> }</div>
            } @else { <span class="muted small">Ninguna detectada.</span> }
          </div>

          <div class="section-title">Stack detectado</div>
          @if (selected.stack.length) {
            <div class="chips">@for (t of selected.stack; track t) { <span class="badge gray">{{ t }}</span> }</div>
          } @else { <div class="muted small">Sin tecnologías generales detectadas.</div> }

          <div class="section-title">Contacto</div>
          <div class="bubble">
            @if (selected.linkedin_url) { <div><a [href]="selected.linkedin_url" target="_blank" class="mono small">{{ selected.linkedin_url }}</a></div> }
            @for (e of selected.emails; track e) { <div class="mono small">{{ e }}</div> }
            @if (!selected.linkedin_url && !selected.emails.length) { <span class="muted small">Sin datos de contacto en la home.</span> }
          </div>

          <div class="muted small" style="margin-top:10px">Analizado {{ date(selected.detected_at) }}</div>
          @if (selected.category !== 'error') {
            <div style="margin-top:12px"><button class="btn sm primary" (click)="contactos(selected.domain)">Traer empleados de esta empresa →</button></div>
          }
        </div>
      </div>
    }
  `,
})
export class AnalyzePage {
  private api = inject(ApiService);
  private router = inject(Router);

  raw = '';
  results: TechDetection[] = [];
  loading = false;
  error: string | null = null;
  ran = false;
  saving = false;
  saved: string | null = null;
  selected: TechDetection | null = null;
  date = fmtDate;

  open(r: TechDetection): void {
    this.selected = r;
  }
  close(): void {
    this.selected = null;
  }

  analyze(): void {
    const domains = this.raw
      .split(/[\n,]+/)
      .map((d) => d.trim())
      .filter(Boolean);
    if (!domains.length) return;
    this.loading = true;
    this.error = null;
    this.saved = null;
    this.api.analyzeCompanies(domains).subscribe({
      next: (r) => {
        this.results = r;
        this.loading = false;
        this.ran = true;
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
      },
    });
  }

  contactos(domain: string): void {
    void this.router.navigate(['/profiles'], { queryParams: { domain } });
  }

  saveableCount(): number {
    return this.results.filter((r) => r.category !== 'error').length;
  }

  saveAsLeads(): void {
    const items = this.results
      .filter((r) => r.category !== 'error')
      .map((r) => ({
        full_name: r.domain,
        company: r.domain,
        headline: r.verdict,
        tags: ['analizado', ...r.technologies],
        notes: r.verdict,
      }));
    if (!items.length) return;
    this.saving = true;
    this.saved = null;
    this.api.importLeads(items).subscribe({
      next: (res) => {
        this.saving = false;
        this.saved = `Guardados: ${res.created} nuevos · ${res.skipped} ya existían`;
      },
      error: (e) => {
        this.saving = false;
        this.error = apiError(e);
      },
    });
  }

  badge(category: string): string {
    const variant = category === 'competitor' ? 'green' : category === 'target' ? 'blue' : 'gray';
    return 'badge ' + variant;
  }
}
