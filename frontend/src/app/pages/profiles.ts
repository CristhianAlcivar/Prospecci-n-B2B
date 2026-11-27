import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';

import { ApiService } from '../core/api.service';
import { CompanyDiscoverResult } from '../core/models';
import { avatarClass } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';

@Component({
  selector: 'app-profiles',
  imports: [FormsModule, Icon, KpiCard, StateBlock],
  template: `
    <div class="topbar">
      <div>
        <h1>Buscar empleados</h1>
        <div class="sub">Escribe el dominio de una empresa: con Apollo traemos a sus empleados reales; sin Apollo extraemos el contacto público de su web.</div>
      </div>
    </div>

    <div class="page">
      <div class="with-aside">
        <div class="card">
          <div class="hd"><span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="building" /></span><h3>Empresa</h3></div>
          <div class="bd">
            <div class="field">
              <label for="p-domain">Dominio de la empresa <span class="req">*</span></label>
              <input id="p-domain" class="input" placeholder="genesys.com" [(ngModel)]="domain" (keyup.enter)="discover()" />
            </div>
            <div class="field">
              <label for="p-titles">Cargos (opcional)</label>
              <input id="p-titles" class="input" placeholder="Director Comercial, Head of CX" [(ngModel)]="titles" />
              <span class="help">Separados por comas.</span>
            </div>
            <div class="field">
              <label for="p-seniority">Seniority (opcional)</label>
              <input id="p-seniority" class="input" placeholder="c_suite, vp, director, manager" [(ngModel)]="seniorities" />
              <span class="help">Separados por comas.</span>
            </div>
            <div class="field">
              <label for="p-limit">Máximo de empleados</label>
              <input id="p-limit" class="input" type="number" min="1" max="100" [(ngModel)]="limit" />
            </div>
            <div class="form-actions mt-0">
              <button class="btn primary block" (click)="discover()" [disabled]="loading || !domain.trim()">
                @if (loading) { <span class="spinner"></span> Buscando… }
                @else { <app-icon name="search" /> Buscar y guardar empleados }
              </button>
            </div>
          </div>
        </div>

        <div class="stack">
          @if (result && !result.error) {
            <div class="kpi-grid">
              <app-kpi-card label="Encontrados" [value]="result.found" tone="info" icon="users" />
              <app-kpi-card label="Guardados nuevos" [value]="result.created" [tone]="result.created ? 'pos' : 'neutral'" icon="check-circle"
                link="/leads" hint="ver en Leads" />
              <app-kpi-card label="Ya existían" [value]="result.skipped" tone="neutral" icon="inbox" hint="no se duplican" />
            </div>
          }
          <div class="card">
            <div class="hd">
              <span class="tone-chip tone-info" aria-hidden="true"><app-icon name="users" /></span>
              <h3>Empleados @if (result) { <span class="badge gray">{{ result.found }}</span> }</h3>
              <span class="spacer"></span>
              @if (result && result.provider !== 'none') { <span class="tag">{{ result.provider }}</span> }
            </div>
            <div class="bd flush">
              <app-state-block [loading]="loading" [error]="null" [skeleton]="5"
                [empty]="!result || !result.employees.length"
                emptyArt="people" [emptyTitle]="result ? 'No encontramos empleados' : 'Busca los empleados de una empresa'"
                [emptyText]="result ? 'Prueba con otro dominio o quita los filtros de cargo y seniority.' : 'Escribe el dominio (por ejemplo genesys.com) y pulsa Buscar: los empleados quedan guardados como leads.'"
                ctaLabel="Escribir un dominio" (cta)="focusDomain()">
                <div class="table-wrap flush">
                  <table class="tbl static">
                    <thead><tr><th>Nombre</th><th>Cargo</th><th>Ubicación</th><th>Email</th><th>LinkedIn</th></tr></thead>
                    <tbody>
                      @for (e of result?.employees || []; track $index) {
                        <tr>
                          <td>
                            <div class="row sm nowrap">
                              <span class="avatar sm round {{ avatar(e.name) }}" aria-hidden="true">{{ (e.name || '?').slice(0, 1) }}</span>
                              <span class="cell-name">{{ e.name }}</span>
                            </div>
                          </td>
                          <td class="small">{{ e.title || '—' }}</td>
                          <td class="muted small">{{ e.location || '—' }}</td>
                          <td class="small">{{ e.email || '—' }}</td>
                          <td>@if (e.linkedin_url) { <a [href]="e.linkedin_url" target="_blank" rel="noopener" class="link small row xs">perfil <app-icon name="external" [size]="12" /></a> } @else { <span class="muted">—</span> }</td>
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
    </div>
  `,
})
export class ProfilesPage implements OnInit {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private toast = inject(ToastService);

  avatar = avatarClass;

  domain = '';
  titles = '';
  seniorities = '';
  limit = 25;

  result: CompanyDiscoverResult | null = null;
  loading = false;

  ngOnInit(): void {
    // "Traer contactos" desde el detector de tecnologías llega como ?domain=acme.com
    const domain = this.route.snapshot.queryParamMap.get('domain');
    if (domain) {
      this.domain = domain;
      this.discover();
    }
  }

  focusDomain(): void {
    document.getElementById('p-domain')?.focus();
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
          if (r.error) this.toast.error(r.error);
          else if (r.created) {
            this.toast.success(`${r.created} empleado${r.created === 1 ? '' : 's'} nuevo${r.created === 1 ? '' : 's'} guardado${r.created === 1 ? '' : 's'} como lead.`, {
              action: { label: 'Ver leads', run: () => void this.router.navigate(['/leads']) },
            });
          } else if (r.found) this.toast.info('Todos los empleados encontrados ya existían: no se guardó nada nuevo.');
          else this.toast.info('No se encontraron empleados para este dominio.');
        },
        error: (e) => {
          this.loading = false;
          this.toast.error(apiError(e));
        },
      });
  }
}
