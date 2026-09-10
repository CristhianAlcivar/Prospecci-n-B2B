import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { CompanyDiscoverResult } from '../core/models';
import { apiError } from '../core/util';
import { StateBlock } from '../shared/state-block';

@Component({
  selector: 'app-profiles',
  imports: [FormsModule, RouterLink, StateBlock],
  template: `
    <div class="topbar">
      <div>
        <h1>Buscar empleados</h1>
        <div class="sub">Escribe el dominio de una empresa · con APOLLO_API_KEY buscamos a sus empleados reales · sin Apollo extraemos el contacto público de su web</div>
      </div>
    </div>

    <div class="page">
      <div class="grid" style="grid-template-columns: 360px 1fr">
        <div class="card" style="align-self:start">
          <div class="hd"><h3>Empresa</h3></div>
          <div class="bd">
            <div class="field">
              <label>Dominio de la empresa *</label>
              <input class="input" placeholder="genesys.com" [(ngModel)]="domain" (keyup.enter)="discover()" />
            </div>
            <div class="field">
              <label>Cargos (opcional)</label>
              <input class="input" placeholder="Director Comercial, Head of CX" [(ngModel)]="titles" />
            </div>
            <div class="field">
              <label>Seniority (opcional)</label>
              <input class="input" placeholder="c_suite, vp, director, manager" [(ngModel)]="seniorities" />
            </div>
            <div class="field">
              <label>Máximo de empleados</label>
              <input class="input" type="number" min="1" max="100" [(ngModel)]="limit" />
            </div>
            <button class="btn primary" (click)="discover()" [disabled]="loading || !domain.trim()">
              @if (loading) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Buscando… }
              @else { Buscar y guardar empleados }
            </button>
            @if (error) { <div class="err-text" style="margin-top:10px">{{ error }}</div> }
          </div>
        </div>

        <div class="card">
          <div class="hd">
            <h3>Empleados @if (result) { ({{ result.found }}) }</h3>
            <span class="spacer"></span>
            @if (result && result.provider !== 'none') { <span class="badge gray">{{ result.provider }}</span> }
          </div>
          <div class="bd" style="padding:0">
            @if (result && !result.error) {
              <div class="flex" style="padding:10px 14px; gap:10px; align-items:center; flex-wrap:wrap">
                <span class="badge green">Guardados {{ result.created }} nuevos</span>
                <span class="muted small">{{ result.skipped }} ya existían · {{ result.found }} encontrados</span>
                <span class="spacer"></span>
                <a class="btn sm" routerLink="/leads">Ver en Leads →</a>
              </div>
            }
            <app-state-block [loading]="loading" [error]="null"
              [empty]="!result || !result.employees.length"
              emptyTitle="Sin empleados"
              emptyText="Escribe el dominio de una empresa y pulsa Buscar.">
              <div class="table-wrap" style="border:0">
                <table class="tbl">
                  <thead><tr><th>Nombre</th><th>Cargo</th><th>Ubicación</th><th>Email</th><th>LinkedIn</th></tr></thead>
                  <tbody>
                    @for (e of result?.employees || []; track $index) {
                      <tr style="cursor:default">
                        <td class="cell-name">{{ e.name }}</td>
                        <td class="small">{{ e.title || '—' }}</td>
                        <td class="muted small">{{ e.location || '—' }}</td>
                        <td class="small">{{ e.email || '—' }}</td>
                        <td>@if (e.linkedin_url) { <a [href]="e.linkedin_url" target="_blank" class="mono small">perfil</a> } @else { — }</td>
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
  `,
})
export class ProfilesPage implements OnInit {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);

  domain = '';
  titles = '';
  seniorities = '';
  limit = 25;

  result: CompanyDiscoverResult | null = null;
  loading = false;
  error: string | null = null;

  ngOnInit(): void {
    // "Traer contactos" desde el detector de tecnologías llega como ?domain=acme.com
    const domain = this.route.snapshot.queryParamMap.get('domain');
    if (domain) {
      this.domain = domain;
      this.discover();
    }
  }

  private split(s: string): string[] {
    return s
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean);
  }

  discover(): void {
    if (!this.domain.trim() || this.loading) return;
    this.loading = true;
    this.error = null;
    this.api
      .discoverCompany({
        domain: this.domain.trim(),
        titles: this.split(this.titles),
        seniorities: this.split(this.seniorities),
        limit: Number(this.limit) || 25,
      })
      .subscribe({
        next: (r) => {
          this.loading = false;
          this.result = r;
          // The provider reports its own error (e.g. Apollo not configured).
          if (r.error) this.error = r.error;
        },
        error: (e) => {
          this.loading = false;
          this.error = apiError(e);
        },
      });
  }
}
