import { Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { LeadImportResult } from '../core/models';
import { apiError } from '../core/util';

@Component({
  selector: 'app-import-leads',
  imports: [FormsModule, RouterLink],
  template: `
    <div class="topbar">
      <div>
        <h1>Importar leads</h1>
        <div class="sub">Pega un array JSON de prospectos para cargarlos en el CRM (deduplica por LinkedIn o nombre+empresa)</div>
      </div>
    </div>

    <div class="page">
      <div class="grid" style="grid-template-columns: 1fr 320px">
        <div class="card" style="align-self:start">
          <div class="hd"><h3>Pegar JSON</h3></div>
          <div class="bd">
            <div class="field">
              <textarea class="input mono" rows="16"
                placeholder='[{"full_name":"Nombre","company":"Empresa","email":"a@b.com"}]'
                [(ngModel)]="raw"></textarea>
            </div>
            @if (error) { <div class="err-text" style="margin-bottom:10px">{{ error }}</div> }
            <button class="btn primary" (click)="doImport()" [disabled]="loading || !raw.trim()">
              @if (loading) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Importando… }
              @else { Importar }
            </button>
          </div>
        </div>

        <div class="card" style="align-self:start">
          <div class="hd"><h3>Resultado</h3></div>
          <div class="bd">
            @if (result) {
              <div style="display:flex; flex-direction:column; gap:10px">
                <div class="flex"><span>Creados</span><span class="spacer"></span><span class="badge green">{{ result.created }}</span></div>
                <div class="flex"><span>Duplicados (omitidos)</span><span class="spacer"></span><span class="badge gray">{{ result.skipped }}</span></div>
                <div class="flex"><span>Total recibidos</span><span class="spacer"></span><span class="badge blue">{{ result.total }}</span></div>
                <a class="btn sm" routerLink="/leads">Ver leads →</a>
              </div>
            } @else {
              <div class="muted small">
                Acepta un array JSON de leads, o un objeto con la clave <span class="mono">leads</span>.
                Campos por lead: <span class="mono">full_name</span> (requerido), headline, company,
                linkedin_url, email, tags, notes.
              </div>
            }
          </div>
        </div>
      </div>
    </div>
  `,
})
export class ImportLeadsPage {
  private api = inject(ApiService);

  raw = '';
  loading = false;
  error: string | null = null;
  result: LeadImportResult | null = null;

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
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
      },
    });
  }
}
