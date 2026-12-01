import { DecimalPipe } from '@angular/common';
import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { EcCompany, ProgressStep, SalesIntel } from '../core/models';
import { StepsWatch } from '../core/steps-watch';
import { ToastService } from '../core/toast.service';
import { tierClass } from '../core/tones';
import { apiError } from '../core/util';
import { AgentTrace } from '../shared/agent-trace';
import { SalesIntelCard } from '../shared/sales-intel-card';

/**
 * Registry record for one Ecuadorian company (/buscar/:ruc) — the SuperCías
 * data AS FILED: official phone, legal representative, address, financials and
 * CIIU activity. Instant and free (no Apollo call); the paid step ("Buscar
 * empleados", i.e. the old row button from /buscar) lives here as an explicit
 * action so the seller reads the official record before spending credits.
 * The primary action is "Investigar para venta": the web research + call
 * approach sheet (same endpoint and component as the /buscar agent).
 */
import { Icon } from '../shared/icon';
@Component({
  selector: 'app-ec-company-detail',
  imports: [FormsModule, DecimalPipe, RouterLink, AgentTrace, SalesIntelCard, Icon],
  styles: [
    `
      /* The official phone is THE deliverable of this page for a seller:
         oversized and dialable in one tap. */
      .phone-big {
        display: inline-block; font-family: var(--font-display); font-size: var(--fs-xl); font-weight: 700; letter-spacing: -0.01em;
        font-variant-numeric: tabular-nums; color: var(--text);
      }
      .phone-big:hover { color: var(--primary); }
      /* Grey = the "representative" is another company, not a person to call. */
      .rep-company { color: var(--muted-2); }

      /* Guía de 3 etapas: dónde está el vendedor y qué botón toca ahora. */
      .guide { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--sp-2); }
      @media (max-width: 720px) { .guide { grid-template-columns: 1fr; } }
      .stage {
        display: flex; gap: var(--sp-3); align-items: flex-start; padding: 12px 14px;
        border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface);
      }
      .stage.now { border-color: var(--primary-border); background: var(--primary-soft); }
      .stage .n {
        width: 24px; height: 24px; border-radius: 50%; flex-shrink: 0; display: inline-grid; place-items: center;
        font-size: var(--fs-xs); font-weight: 600; border: 1.5px solid var(--border-strong); color: var(--muted);
      }
      .stage.now .n { border-color: var(--primary); color: var(--primary); }
      .stage.ok .n { background: var(--brand); border-color: var(--brand-strong); color: var(--brand-ink); }
      .stage .t { font-weight: 600; font-size: var(--fs-base); color: var(--text); }
      .stage .d { font-size: var(--fs-sm); color: var(--muted); margin-top: 2px; }
      .stage .btn { margin-top: var(--sp-2); }
      .facts.dense .v { font-family: var(--font-display); font-variant-numeric: tabular-nums; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <a routerLink="/buscar" class="back">← Búsqueda inteligente</a>
        @if (company) {
          <h1>{{ company.name }}</h1>
          <div class="chips mt-2">
            <span class="mono muted small">RUC {{ company.ruc }}</span>
            @if (company.legal_status) {
              <span class="badge" [class.green]="!inactive()" [class.red]="inactive()"
                title="Situación legal en el registro oficial">{{ company.legal_status }}</span>
            }
            <span class="badge {{ tierCls(company.genesys_tier) }}" [title]="company.genesys_reason">
              Genesys {{ company.genesys_score }} · {{ company.genesys_tier }}
            </span>
            @if (company.company_type) { <span class="badge gray">{{ company.company_type }}</span> }
          </div>
        } @else {
          <h1>Empresa del registro</h1>
        }
      </div>
      @if (company) {
        <div class="actions">
          <button class="btn ghost" routerLink="/buscar">← Volver a la búsqueda</button>
          <button class="btn" (click)="prospect()" [disabled]="prospecting || investigating"
            title="Promueve la empresa a cuenta y trae sus empleados de varias fuentes: Apollo (usa créditos) + web pública de la empresa">
            @if (prospecting) { <span class="spinner"></span> Buscando… }
            @else { Buscar empleados }
          </button>
          <button class="btn primary" (click)="investigate()" [disabled]="investigating || prospecting"
            title="Investiga la web de la empresa y arma el enfoque de llamada: dolor, decisores, señales de compra (tarda entre 1 y 3 minutos)">
            @if (investigating) { <span class="spinner"></span> Investigando… }
            @else { Investigar para venta }
          </button>
        </div>
      }
    </div>

    <div class="page medium">
      @if (company) {
        @let st = stage();
        <ol class="guide m-0 p-0" style="list-style: none" aria-label="Cómo avanzar con esta empresa">
          <li class="stage" [class.ok]="st > 1" [class.now]="st === 1">
            <span class="n">@if (st > 1) { <app-icon name="check" [size]="13" /> } @else { 1 }</span>
            <div>
              <div class="t">Revisa el registro</div>
              <div class="d">
                @if (inactive()) { Ojo: la empresa figura como {{ company.legal_status }}. }
                @else if (company.phone) { Ya tienes el teléfono oficial y el representante legal. }
                @else { El registro no trae teléfono: la investigación buscará uno. }
              </div>
            </div>
          </li>
          <li class="stage" [class.ok]="st > 2" [class.now]="st === 2">
            <span class="n">@if (st > 2) { <app-icon name="check" [size]="13" /> } @else { 2 }</span>
            <div>
              <div class="t">Investiga para venta</div>
              <div class="d">Dolor probable, decisores y un guion de llamada (1–3 min).</div>
              @if (st === 2) {
                <button class="btn primary sm" (click)="investigate()" [disabled]="investigating || prospecting">
                  @if (investigating) { <span class="spinner"></span> Investigando… } @else { Investigar ahora }
                </button>
              }
            </div>
          </li>
          <li class="stage" [class.now]="st === 3">
            <span class="n">3</span>
            <div>
              <div class="t">Contacta y registra</div>
              <div class="d">
                @if (st === 3) { Sigue el plan de contacto de la ficha de venta, aquí abajo. }
                @else { Llama, escribe y anota el resultado en seguimiento. }
              </div>
            </div>
          </li>
        </ol>
      }
      @if (investigating) {
        <div class="alert info plain">
          <span class="spinner"></span>
          <div>Investigando a {{ company?.name }} para venta… Lee su sitio, busca en la web y arma el enfoque: tarda entre 1 y 3 minutos.</div>
        </div>
        <app-agent-trace [steps]="watch.steps" [live]="true" />
      }
      @if (!investigating && trace.length) {
        <details class="small muted">
          <summary style="cursor: pointer">Ver qué hizo cada agente en esta investigación</summary>
          <app-agent-trace [steps]="trace" />
        </details>
      }
      @if (intel) {
        <div class="card">
          <div class="hd"><h3>Ficha de venta</h3></div>
          <div class="bd">
            <app-sales-intel-card [intel]="intel" [busy]="investigating || prospecting"
              [officialPhone]="company?.phone" (retryDomain)="investigate($event)" (findPeople)="prospect()" />
          </div>
        </div>
      }
      @if (askFor) {
        <!-- The prospecting flow could not confirm the official site: ask the
             seller for the domain, pre-filling the backend's best guess. -->
        <div class="alert warning">
          <div class="stack sm">
            <div>{{ askFor.message }}</div>
            <div class="input-row wrap">
              <input class="input" placeholder="empresa.com.ec" [(ngModel)]="domainInput" (keyup.enter)="prospect(domainInput)" />
              <button class="btn primary" (click)="prospect(domainInput)" [disabled]="!domainInput.trim() || prospecting">Buscar empleados</button>
              <button class="btn" (click)="askFor = null">Cancelar</button>
            </div>
            @if (askFor.suggested) {
              <div class="small">Sugerencia: precargué <b>{{ askFor.suggested }}</b> — verifica que sea el sitio correcto antes de continuar.</div>
            }
          </div>
        </div>
      }

      @if (loading) {
        <div class="state"><span class="spinner"></span><div class="loading-text">Cargando ficha del registro…</div></div>
      } @else if (notFound) {
        <div class="state">
          <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="search" [size]="20" /></span>
          <h4>RUC no encontrado</h4>
          <div>Ese RUC no está en el catálogo SuperCías cargado. Vuelve a la búsqueda e inténtalo con el nombre.</div>
          <button class="btn" routerLink="/buscar">← Volver a la búsqueda</button>
        </div>
      } @else if (loadError) {
        <div class="state"><span class="tone-chip tone-neg" aria-hidden="true"><app-icon name="alert" [size]="20" /></span><h4>Algo salió mal</h4><div>{{ loadError }}</div></div>
      } @else if (company) {
        <div class="grid cols-2">
          <div class="card">
            <div class="hd"><h3>Contacto oficial</h3></div>
            <div class="bd stack">
              <div>
                @if (company.phone) {
                  <a class="phone-big" [href]="'tel:' + company.phone">{{ company.phone }}</a>
                } @else {
                  <div class="muted">Sin teléfono en el registro</div>
                }
              </div>
              <div class="fact">
                <div class="k">Representante legal</div>
                @if (company.legal_rep_name) {
                  <div class="v" [class.rep-company]="company.legal_rep_is_company">{{ company.legal_rep_name }}</div>
                  @if (company.legal_rep_title) { <div class="muted small">{{ company.legal_rep_title }}</div> }
                  @if (company.legal_rep_is_company) {
                    <div class="muted small mt-1">Es otra sociedad, no una persona — busca un contacto operativo.</div>
                  }
                } @else {
                  <div class="v muted">—</div>
                }
              </div>
              <div class="fact">
                <div class="k">Dirección</div>
                <div class="v">{{ fullAddress() }}</div>
              </div>
              @if (company.directory_updated_at) {
                <div class="muted small">Directorio SuperCías actualizado: {{ fmtDay(company.directory_updated_at) }}</div>
              }
            </div>
          </div>

          <div class="card ai">
            <div class="hd">
              <h3>Perfil Genesys</h3>
              <div class="spacer"></div>
              <span class="badge {{ tierCls(company.genesys_tier) }}">
                {{ company.genesys_score }} · {{ company.genesys_tier }}
              </span>
            </div>
            <div class="bd stack">
              @if (company.genesys_sector) {
                <div class="fact"><div class="k">Sector detectado</div><div class="v">{{ company.genesys_sector }}</div></div>
              }
              <div class="fact">
                <div class="k">Por qué encaja</div>
                <div class="v">{{ company.genesys_reason || 'Sin explicación registrada.' }}</div>
              </div>
              <div class="muted small">
                Probabilidad (0-100) de que la empresa necesite un contact center tipo Genesys, estimada por sector, tamaño y facturación.
              </div>
            </div>
          </div>

          <div class="card">
            <div class="hd">
              <h3>Finanzas</h3>
              <div class="spacer"></div>
              @if (company.fiscal_year) { <span class="sub">balance {{ company.fiscal_year }}</span> }
            </div>
            <div class="bd facts dense">
              <div class="fact"><div class="k">Ventas</div><div class="v">{{ company.revenue !== null ? money(company.revenue) : '—' }}</div></div>
              <div class="fact"><div class="k">Ingresos totales</div><div class="v">{{ company.total_income !== null && company.total_income !== undefined ? money(company.total_income) : '—' }}</div></div>
              <div class="fact">
                <div class="k">Utilidad neta</div>
                <div class="v" [style.color]="profitColor()">{{ company.net_profit !== null ? money(company.net_profit) : '—' }}</div>
              </div>
              <div class="fact"><div class="k">Activos</div><div class="v">{{ company.assets !== null ? money(company.assets) : '—' }}</div></div>
              <div class="fact"><div class="k">Patrimonio</div><div class="v">{{ company.equity !== null ? money(company.equity) : '—' }}</div></div>
              <div class="fact"><div class="k">Empleados</div><div class="v">{{ company.employees !== null ? (company.employees | number) : '—' }}</div></div>
              <div class="fact"><div class="k">Capital suscrito</div><div class="v">{{ company.subscribed_capital != null ? money(company.subscribed_capital) : '—' }}</div></div>
              <div class="fact"><div class="k">Constitución</div><div class="v">{{ fmtDay(company.incorporation_date) }}</div></div>
              <div class="fact"><div class="k">Último balance</div><div class="v">{{ company.last_balance_year ?? '—' }}</div></div>
            </div>
          </div>

          <div class="card">
            <div class="hd"><h3>Datos del registro</h3></div>
            <div class="bd facts dense">
              <div class="fact"><div class="k">RUC</div><div class="v mono">{{ company.ruc }}</div></div>
              @if (company.expediente) {
                <div class="fact"><div class="k">Expediente</div><div class="v mono">{{ company.expediente }}</div></div>
              }
              <div class="fact"><div class="k">Tipo de compañía</div><div class="v">{{ company.company_type || '—' }}</div></div>
              <div class="fact"><div class="k">Situación legal</div><div class="v">{{ company.legal_status || '—' }}</div></div>
              <div class="fact"><div class="k">Provincia</div><div class="v">{{ company.province || '—' }}</div></div>
              <div class="fact"><div class="k">Cantón</div><div class="v">{{ company.canton || '—' }}</div></div>
            </div>
          </div>

          <div class="card span-all">
            <div class="hd">
              <h3>Actividad</h3>
              <div class="spacer"></div>
              @if (company.ciiu_code) { <span class="badge gray mono">CIIU {{ company.ciiu_code }}</span> }
              @if (company.ciiu_section) { <span class="badge gray">{{ company.ciiu_section }}</span> }
            </div>
            <div class="bd"><div class="prose">{{ company.activity || 'Sin actividad registrada.' }}</div></div>
          </div>
        </div>
      }
    </div>
  `,
})
export class EcCompanyDetailPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private toast = inject(ToastService);

  company: EcCompany | null = null;
  loading = true;
  notFound = false;
  loadError: string | null = null;

  // Prospecting state (moved verbatim from the /buscar row button): promote to
  // a target company + pull employees, asking for the domain when unresolved.
  prospecting = false;
  askFor: { message: string; suggested: string | null } | null = null;
  domainInput = '';
  // Ficha de venta (endpoint sales-intel). Si viene needs_domain, la propia
  // tarjeta pide el sitio y reintenta vía investigate(domain).
  intel: SalesIntel | null = null;
  investigating = false;
  // Paso a paso de los agentes: en vivo (watch) y el de la última investigación.
  watch = new StepsWatch(inject(ApiService));
  trace: ProgressStep[] = [];

  ngOnInit(): void {
    const ruc = this.route.snapshot.paramMap.get('ruc') ?? '';
    this.api.ecCompany(ruc).subscribe({
      next: (c) => {
        this.company = c;
        this.loading = false;
      },
      error: (e) => {
        this.loading = false;
        // 404 = the RUC is simply not in the catalog — a normal outcome that
        // deserves its own message, not a generic error banner.
        if ((e as { status?: number })?.status === 404) this.notFound = true;
        else this.loadError = apiError(e);
      },
    });
  }

  ngOnDestroy(): void {
    this.watch.clear();
  }

  investigate(domain?: string): void {
    if (this.investigating || this.prospecting || !this.company) return;
    this.investigating = true;
    this.trace = [];
    const name = this.company.name;
    const progressId = this.watch.start();
    this.api.salesIntel(this.company.ruc, { domain: domain?.trim() || undefined, progressId }).subscribe({
      next: (res) => {
        this.investigating = false;
        this.intel = res;
        this.watch.stop((steps) => (this.trace = steps));
        if (res.status === 'needs_domain') this.toast.info('Falta confirmar el sitio web: indícalo en la ficha de venta');
        else this.toast.success(`Ficha de venta de ${res.name || name} lista${res.account_band ? ' · banda ' + res.account_band : ''}`);
      },
      error: (e) => {
        this.investigating = false;
        this.watch.stop((steps) => (this.trace = steps));
        this.toast.error(`No se pudo investigar a ${name}: ${apiError(e)}`);
      },
    });
  }

  prospect(domain?: string): void {
    if (this.prospecting || this.investigating || !this.company) return;
    this.prospecting = true;
    this.api.prospectFromRegistry(this.company.ruc, domain?.trim() || undefined).subscribe({
      next: (res) => {
        this.prospecting = false;
        if (res.needs_domain) {
          // Couldn't confirm the official site — ask the user, pre-filling the
          // suggested domain so one Enter usually resolves it.
          this.askFor = { message: res.message, suggested: res.suggested_domain };
          if (res.suggested_domain && !this.domainInput.trim()) {
            this.domainInput = res.suggested_domain;
          }
          return;
        }
        this.askFor = null;
        this.domainInput = '';
        if (res.company) {
          this.toast.success(`${res.company.name} ya es una cuenta · ${res.employees_found} empleados encontrados`);
          // Land on the company ficha, Empleados tab.
          void this.router.navigate(['/companies', res.company.id], {
            queryParams: { tab: 'people' },
          });
        } else {
          this.toast.info(res.message);
        }
      },
      error: (e) => {
        this.prospecting = false;
        this.toast.error(`No se pudieron buscar empleados: ${apiError(e)}`);
      },
    });
  }

  /** Etapa actual de la guía: 2 = falta investigar, 3 = ya hay ficha de venta. */
  stage(): 1 | 2 | 3 {
    if (!this.company) return 1;
    return this.intel?.status === 'ok' ? 3 : 2;
  }

  /** ~19% of the registry is in dissolution/liquidation — anything not ACTIVA
   * gets the soft-red badge. */
  inactive(): boolean {
    const s = this.company?.legal_status;
    return !!s && s.trim().toUpperCase() !== 'ACTIVA';
  }

  /** One readable line out of the four address fields, skipping blanks and
   * de-duplicating city/canton when the registry repeats them. */
  fullAddress(): string {
    const c = this.company;
    if (!c) return '—';
    const parts = [c.address, c.city, c.canton, c.province]
      .map((p) => (p || '').trim())
      .filter(Boolean);
    const seen = new Set<string>();
    const unique = parts.filter((p) => {
      const key = p.toUpperCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
    return unique.length ? unique.join(', ') : '—';
  }

  profitColor(): string {
    const p = this.company?.net_profit;
    if (p === null || p === undefined) return 'inherit';
    return p >= 0 ? 'var(--pos, #16a34a)' : 'var(--neg, #dc2626)';
  }

  /** Date-only formatter. Manual reordering (not `new Date`) because parsing
   * "YYYY-MM-DD" as UTC midnight would show the PREVIOUS day in Ecuador
   * (UTC-5); non-ISO registry text passes through untouched. */
  fmtDay(iso: string | null | undefined): string {
    if (!iso) return '—';
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
    return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
  }

  /** Encaje Genesys: alto = verde, medio = ámbar, bajo = pizarra (core/tones.ts). Alto nunca es rojo. */
  tierCls(tier: string): string {
    return tierClass(tier);
  }

  // Same compact money format the /buscar table uses, so figures read the same
  // on both surfaces.
  money(value: number): string {
    const abs = Math.abs(value);
    if (abs >= 1_000_000) return `US$ ${(value / 1_000_000).toFixed(1)}M`;
    if (abs >= 1_000) return `US$ ${(value / 1_000).toFixed(0)}K`;
    return `US$ ${value.toFixed(0)}`;
  }
}
