import { Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { LeadImportResult } from '../core/models';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';

const EXAMPLE = `[
  { "full_name": "Ana Torres", "headline": "Gerente de CX", "company": "Banco Ejemplo", "email": "ana@ejemplo.com" },
  { "full_name": "Luis Mora", "company": "Retail Andino", "linkedin_url": "https://www.linkedin.com/in/luis-mora" }
]`;

@Component({
  selector: 'app-import-leads',
  imports: [FormsModule, RouterLink, Icon, KpiCard],
  template: `
    <div class="topbar">
      <div>
        <h1>Importar leads</h1>
        <div class="sub">Pega un array JSON de prospectos para cargarlos en el CRM. Se omiten los duplicados (por LinkedIn o por nombre y empresa).</div>
      </div>
    </div>

    <div class="page medium">
      <div class="with-aside right">
        <div class="card">
          <div class="hd">
            <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="upload" /></span>
            <h3>Pegar JSON</h3>
            <span class="spacer"></span>
            <button class="btn sm ghost" type="button" (click)="useExample()"><app-icon name="file" [size]="14" /> Usar un ejemplo</button>
          </div>
          <div class="bd">
            <textarea class="input mono tall" rows="16" aria-label="JSON de leads"
              placeholder='[{"full_name":"Nombre","company":"Empresa","email":"a@b.com"}]'
              [(ngModel)]="raw"></textarea>
            @if (error) { <div class="alert error sm mt-3" role="alert">{{ error }}</div> }
            <div class="form-actions">
              <button class="btn primary" (click)="doImport()" [disabled]="loading || !raw.trim()">
                @if (loading) { <span class="spinner"></span> Importando… }
                @else { <app-icon name="upload" /> Importar leads }
              </button>
              @if (raw.trim() && !loading) {
                <button class="btn ghost" type="button" (click)="clear()">Vaciar</button>
              }
            </div>
          </div>
        </div>

        <div class="stack">
          <div class="card">
            <div class="hd"><span class="tone-chip tone-pos" aria-hidden="true"><app-icon name="check-circle" /></span><h3>Resultado</h3></div>
            <div class="bd">
              @if (result) {
                <div class="stack md">
                  <div class="kpi-grid">
                    <app-kpi-card label="Creados" [value]="result.created" [tone]="result.created ? 'pos' : 'neutral'" icon="check-circle" />
                    <app-kpi-card label="Duplicados" [value]="result.skipped" tone="neutral" icon="inbox" hint="omitidos" />
                  </div>
                  <div class="muted small">{{ result.total }} recibidos en total.</div>
                  <a class="btn primary sm" routerLink="/leads">Ver leads <app-icon name="arrow-right" [size]="14" /></a>
                </div>
              } @else {
                <div class="muted small">Aquí verás cuántos leads se crearon y cuántos ya existían.</div>
              }
            </div>
          </div>

          <div class="card">
            <div class="hd"><span class="tone-chip tone-info" aria-hidden="true"><app-icon name="note" /></span><h3>Formato</h3></div>
            <div class="bd stack md">
              <div class="help">Un array JSON de leads, o un objeto con la clave <code>leads</code>.</div>
              <div class="chips">
                <span class="badge tone-primary">full_name · requerido</span>
                @for (f of optional; track f) { <span class="tag">{{ f }}</span> }
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  `,
})
export class ImportLeadsPage {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private router = inject(Router);

  raw = '';
  loading = false;
  /** Solo errores de validación del JSON pegado. */
  error: string | null = null;
  result: LeadImportResult | null = null;
  optional = ['headline', 'company', 'linkedin_url', 'email', 'tags', 'notes'];

  useExample(): void {
    this.raw = EXAMPLE;
    this.error = null;
  }

  clear(): void {
    this.raw = '';
    this.error = null;
  }

  doImport(): void {
    this.error = null;
    this.result = null;
    let leads: unknown;
    try {
      const parsed = JSON.parse(this.raw);
      leads = Array.isArray(parsed) ? parsed : (parsed as { leads?: unknown }).leads;
    } catch (e) {
      this.error = 'JSON inválido: ' + (e as Error).message;
      return;
    }
    if (!Array.isArray(leads) || !leads.length) {
      this.error = 'Pega un array JSON de leads (o un objeto con la clave "leads").';
      return;
    }
    this.loading = true;
    this.api.importLeads(leads).subscribe({
      next: (r) => {
        this.result = r;
        this.loading = false;
        const dup = r.skipped ? ` (${r.skipped} duplicado${r.skipped === 1 ? '' : 's'} omitido${r.skipped === 1 ? '' : 's'})` : '';
        this.toast.success(`${r.created} lead${r.created === 1 ? '' : 's'} importado${r.created === 1 ? '' : 's'}${dup}.`, {
          action: { label: 'Ver leads', run: () => void this.router.navigate(['/leads']) },
        });
      },
      error: (e) => {
        this.loading = false;
        this.toast.error(apiError(e));
      },
    });
  }
}
