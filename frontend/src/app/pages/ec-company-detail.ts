import { DecimalPipe } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { EcCompany } from '../core/models';
import { apiError } from '../core/util';

/**
 * Registry record for one Ecuadorian company (/buscar/:ruc) — the SuperCías
 * data AS FILED: official phone, legal representative, address, financials and
 * CIIU activity. Instant and free (no Apollo call); the paid step ("Buscar
 * empleados", i.e. the old row button from /buscar) lives here as an explicit
 * action so the seller reads the official record before spending credits.
 */
@Component({
  selector: 'app-ec-company-detail',
  imports: [FormsModule, DecimalPipe, RouterLink],
  styles: [
    `
      .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 14px; }
      .span-all { grid-column: 1 / -1; }
      /* The official phone is THE deliverable of this page for a seller:
         oversized and dialable in one tap. */
      .phone-big { display: inline-block; font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; color: var(--text, #0f172a); text-decoration: none; }
      .phone-big:hover { color: var(--primary, #4f46e5); }
      .fact { margin-top: 14px; }
      .fact .k { font-size: 11.5px; color: var(--muted, #64748b); font-weight: 600; text-transform: uppercase; letter-spacing: 0.03em; }
      .fact .v { font-size: 13.5px; margin-top: 2px; word-break: break-word; }
      .facts { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 4px 18px; }
      .facts .fact { margin-top: 0; }
      /* Grey = the "representative" is another company, not a person to call. */
      .rep-company { color: var(--muted, #94a3b8); }
      .status-ok { color: var(--pos, #16a34a); background: var(--pos-bg, #dcfce7); border-color: #bbf7d0; }
      /* Soft red for dissolution/liquidation — visible but not alarmist. */
      .status-bad { color: #b91c1c; background: #fef2f2; border-color: #fecaca; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <a routerLink="/buscar" class="muted small">← Búsqueda inteligente</a>
        @if (company) {
          <h1 style="margin-top:6px">{{ company.name }}</h1>
          <div class="chips" style="margin-top:8px; align-items:center">
            <span class="mono muted small">RUC {{ company.ruc }}</span>
            @if (company.legal_status) {
              <span class="badge" [class.status-ok]="!inactive()" [class.status-bad]="inactive()"
                title="Situación legal en el registro oficial">{{ company.legal_status }}</span>
            }
            <span class="badge" [title]="company.genesys_reason"
              [style.background]="genesysBg(company.genesys_tier)"
              [style.color]="genesysColor(company.genesys_tier)"
              [style.border]="'1px solid ' + genesysColor(company.genesys_tier) + '40'">
              Genesys {{ company.genesys_score }} · {{ company.genesys_tier }}
            </span>
            @if (company.company_type) { <span class="badge gray">{{ company.company_type }}</span> }
          </div>
        } @else {
          <h1 style="margin-top:6px">Empresa del registro</h1>
        }
      </div>
      <div class="spacer"></div>
      @if (company) {
        <button class="btn primary" (click)="prospect()" [disabled]="prospecting"
          title="Promueve la empresa a cuenta y trae sus empleados (Apollo — usa créditos)">
          @if (prospecting) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Buscando… }
          @else { 👥 Buscar empleados }
        </button>
        <button class="btn" routerLink="/buscar">← Volver a la búsqueda</button>
      }
    </div>

    <div class="page">
      @if (notice) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--pos); background:var(--pos-bg); border:1px solid #bbf7d0">✓ {{ notice }}</div>
      }
      @if (error) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--neg); background:var(--neg-bg); border:1px solid #fecaca">⚠️ {{ error }}</div>
      }
      @if (askFor) {
        <!-- The prospecting flow could not confirm the official site: ask the
             seller for the domain, pre-filling the backend's best guess. -->
        <div class="card" style="margin-bottom:12px; border-color:var(--warm, #f59e0b)">
          <div class="bd">
            <div style="margin-bottom:6px">{{ askFor.message }}</div>
            <div style="display:flex; gap:8px; margin-top:8px">
              <input class="input" style="flex:1" placeholder="empresa.com.ec" [(ngModel)]="domainInput" (keyup.enter)="prospect(domainInput)" />
              <button class="btn primary" (click)="prospect(domainInput)" [disabled]="!domainInput.trim() || prospecting">Buscar empleados</button>
              <button class="btn" (click)="askFor = null">Cancelar</button>
            </div>
            @if (askFor.suggested) {
              <div class="muted small" style="margin-top:6px">Sugerencia: precargué <b>{{ askFor.suggested }}</b> — verifica que sea el sitio correcto antes de continuar.</div>
            }
          </div>
        </div>
      }

      @if (loading) {
        <div class="state"><span class="spinner"></span><div class="muted" style="margin-top:10px">Cargando ficha del registro…</div></div>
      } @else if (notFound) {
        <div class="state">
          <div class="ico">🔎</div>
          <h4>RUC no encontrado</h4>
          <div>Ese RUC no está en el catálogo SuperCías cargado. Vuelve a la búsqueda e inténtalo con el nombre.</div>
          <button class="btn" style="margin-top:14px" routerLink="/buscar">← Volver a la búsqueda</button>
        </div>
      } @else if (loadError) {
        <div class="state"><div class="ico">⚠️</div><h4>Algo salió mal</h4><div>{{ loadError }}</div></div>
      } @else if (company) {
        <div class="cards">
          <div class="card">
            <div class="hd"><h3>☎ Contacto oficial</h3></div>
            <div class="bd">
              @if (company.phone) {
                <a class="phone-big" [href]="'tel:' + company.phone">{{ company.phone }}</a>
              } @else {
                <div class="muted">Sin teléfono en el registro</div>
              }
              <div class="fact">
                <div class="k">Representante legal</div>
                @if (company.legal_rep_name) {
                  <div class="v" [class.rep-company]="company.legal_rep_is_company">{{ company.legal_rep_name }}</div>
                  @if (company.legal_rep_title) { <div class="muted small">{{ company.legal_rep_title }}</div> }
                  @if (company.legal_rep_is_company) {
                    <div class="muted small" style="margin-top:2px">Es otra sociedad, no una persona — busca un contacto operativo.</div>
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
                <div class="muted small" style="margin-top:14px">Directorio SuperCías actualizado: {{ fmtDay(company.directory_updated_at) }}</div>
              }
            </div>
          </div>

          <div class="card">
            <div class="hd">
              <h3>📊 Finanzas</h3>
              @if (company.fiscal_year) { <span class="muted small">balance {{ company.fiscal_year }}</span> }
            </div>
            <div class="bd facts">
              <div class="fact"><div class="k">Ventas</div><div class="v">{{ company.revenue !== null ? money(company.revenue) : '—' }}</div></div>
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

          <div class="card span-all">
            <div class="hd">
              <h3>🏭 Actividad</h3>
              @if (company.ciiu_code) { <span class="badge gray mono">CIIU {{ company.ciiu_code }}</span> }
            </div>
            <div class="bd" style="font-size:13.5px; line-height:1.5">{{ company.activity || 'Sin actividad registrada.' }}</div>
          </div>
        </div>
      }
    </div>
  `,
})
export class EcCompanyDetailPage implements OnInit {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);

  company: EcCompany | null = null;
  loading = true;
  notFound = false;
  loadError: string | null = null;

  // Prospecting state (moved verbatim from the /buscar row button): promote to
  // a target company + pull employees, asking for the domain when unresolved.
  prospecting = false;
  askFor: { message: string; suggested: string | null } | null = null;
  domainInput = '';
  notice: string | null = null;
  error: string | null = null;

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

  prospect(domain?: string): void {
    if (this.prospecting || !this.company) return;
    this.prospecting = true;
    this.error = null;
    this.notice = null;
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
          // Land on the company ficha, Empleados tab.
          void this.router.navigate(['/companies', res.company.id], {
            queryParams: { tab: 'people' },
          });
        } else {
          this.notice = res.message;
        }
      },
      error: (e) => {
        this.prospecting = false;
        this.error = apiError(e);
      },
    });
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

  genesysColor(tier: string): string {
    return tier === 'alto' ? '#dc2626' : tier === 'medio' ? '#d97706' : '#64748b';
  }

  genesysBg(tier: string): string {
    return tier === 'alto' ? '#fef2f2' : tier === 'medio' ? '#fffbeb' : '#f1f5f9';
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
