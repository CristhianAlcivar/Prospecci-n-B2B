import { AfterViewInit, Component, ElementRef, EventEmitter, HostListener, Input, OnChanges, OnDestroy, Output, ViewChild, inject } from '@angular/core';
import { Router } from '@angular/router';

import { ApiService } from '../core/api.service';
import {
  countryName,
  displayName,
  intOrDash,
  locationText,
  moneyOrDash,
  sortedOpportunities,
  sourcesFor,
  tierLabel,
} from '../core/discovery';
import { EcCompany, ProductScore } from '../core/models';
import { ToastService } from '../core/toast.service';
import { tierClass } from '../core/tones';
import { apiError } from '../core/util';
import { Icon } from './icon';

/**
 * Panel lateral con el resumen comercial de UNA empresa del descubrimiento.
 * No navega ni toca la lista de resultados: se abre encima y al cerrarse
 * devuelve el foco a la fila que lo abrió. Llama a GET /ec-companies/{ruc}.
 *
 * Con un backend anterior (sin `opportunities`) muestra el perfil Genesys de
 * siempre en lugar de las oportunidades por solución.
 */
@Component({
  selector: 'app-company-drawer',
  imports: [Icon],
  styles: [
    `
      .cd { width: min(620px, 94vw); background: var(--bg); }
      .cd:focus { outline: none; }
      .cd .dhd { background: var(--surface); }
      .sec { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: var(--sp-3) var(--sp-4); box-shadow: var(--shadow-xs); }
      .sec.ai { border-color: var(--ai-border); background: linear-gradient(135deg, var(--ai-soft), var(--surface) 60%); }
      .sec h3 { font-size: var(--fs-md); font-weight: 600; margin: 0 0 var(--sp-2); }
      .facts { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 10px var(--sp-3); margin: 0; }
      .facts dt { font-size: var(--fs-xs); color: var(--muted); font-weight: 500; }
      .facts dd { margin: 1px 0 0; font-size: var(--fs-base); overflow-wrap: anywhere; }
      .unknown { color: var(--muted-2); cursor: help; }
      .opp { padding: var(--sp-2) 0; border-top: 1px solid var(--border); }
      .opp:first-of-type { border-top: 0; padding-top: 0; }
      .opp summary { cursor: pointer; display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; }
      .opp .nums { font-size: var(--fs-sm); color: var(--text-2); font-variant-numeric: tabular-nums; }
      .aff { display: inline-block; width: 56px; height: 6px; border-radius: var(--radius-pill); background: var(--surface-3); overflow: hidden; vertical-align: middle; }
      .aff > i { display: block; height: 100%; background: var(--ai); border-radius: inherit; }
      .opp ul { margin: 4px 0 0; padding-left: 18px; font-size: var(--fs-sm); color: var(--text-2); }
      .opp .lbl { font-size: var(--fs-xs); font-weight: 500; color: var(--muted); margin-top: var(--sp-2); }
      .disclaimer { font-size: var(--fs-xs); color: var(--muted); margin-top: var(--sp-2); font-style: italic; }
      .group + .group { margin-top: var(--sp-3); padding-top: var(--sp-3); border-top: 1px solid var(--border); }
      .group h4 { font-size: var(--fs-xs); font-weight: 500; color: var(--text-2); margin: 0 0 4px; }
      .note { font-size: var(--fs-xs); color: var(--muted); }
      .skel { display: flex; flex-direction: column; gap: var(--sp-3); }
      @media (max-width: 900px) { .cd { width: 100vw; max-width: 100vw; } .cd .dbd { padding: 14px; } }
    `,
  ],
  template: `
    <div class="drawer-scrim" (click)="close.emit()"></div>
    <aside #panel class="drawer cd" role="dialog" aria-modal="true" aria-labelledby="cd-title" tabindex="-1" (keydown)="trap($event)">
      <div class="dhd">
        <div class="min-0 grow">
          <h2 id="cd-title" class="break">{{ company ? name(company) : fallbackName || 'Empresa' }}</h2>
          @if (company; as c) {
            <div class="row sm mt-1">
              <span class="muted small mono">RUC {{ c.ruc }}</span>
              @if (c.country) { <span class="badge gray">{{ countryLabel(c.country) }}</span> }
              @if (inactive(c)) { <span class="badge red">{{ c.legal_status }}</span> }
            </div>
          }
        </div>
        <button #closeBtn type="button" class="close" aria-label="Cerrar panel" title="Cerrar (Esc)" (click)="close.emit()">×</button>
      </div>

      <div class="dbd stack md">
        @if (loading) {
          <div class="skel" role="status" aria-label="Cargando empresa…">
            <div class="skeleton block"></div><div class="skeleton block"></div><div class="skeleton block"></div>
          </div>
        } @else if (error) {
          <div class="alert error" role="alert">
            <div class="grow">{{ error }}</div>
            <button type="button" class="btn sm" (click)="load()">Reintentar</button>
          </div>
        } @else if (company; as c) {
          <!-- Información general -->
          <section class="sec" aria-labelledby="cd-gen">
            <h3 id="cd-gen">Información general</h3>
            <dl class="facts">
              <div><dt>Razón social</dt><dd>{{ c.name }}</dd></div>
              <div><dt>Ubicación</dt><dd>{{ loc(c) }}</dd></div>
              <div><dt>Actividad</dt><dd>{{ c.activity || '—' }}@if (c.ciiu_code) { <span class="muted"> ({{ c.ciiu_code }})</span> }</dd></div>
              <div><dt>Tipo de compañía</dt><dd>{{ c.company_type || '—' }}</dd></div>
              <div><dt>Situación legal</dt><dd>{{ c.legal_status || '—' }}</dd></div>
              @if (c.tax_status) { <div><dt>Situación tributaria</dt><dd>{{ c.tax_status }}</dd></div> }
              @if (c.incorporation_date) { <div><dt>Constitución</dt><dd>{{ c.incorporation_date }}</dd></div> }
              @if (c.address) { <div><dt>Dirección</dt><dd>{{ c.address }}</dd></div> }
            </dl>
          </section>

          <!-- Oportunidades comerciales -->
          <section class="sec ai" aria-labelledby="cd-opp">
            <h3 id="cd-opp">Oportunidades comerciales</h3>
            @if (opps.length) {
              @for (o of opps; track o.product_key; let first = $first) {
                <details class="opp" [open]="first">
                  <summary>
                    <b>{{ o.product_name }}</b>
                    <span class="badge {{ tierCls(o.tier) }}">{{ tierText(o.tier) }}</span>
                    <span class="nums" title="Prioridad comercial (0 a 100)">Prioridad {{ o.priority }}</span>
                    <span class="nums" title="Afinidad estimada (0 a 100)">· Afinidad {{ o.affinity }}</span>
                    <span class="aff" aria-hidden="true"><i [style.width.%]="o.affinity"></i></span>
                  </summary>
                  @if ((o.factors ?? []).length) {
                    <div class="lbl">Por qué</div>
                    <ul>@for (f of o.factors; track $index) { <li><b>{{ f.label }}:</b> {{ f.detail }}</li> }</ul>
                  }
                  @if ((o.available ?? []).length) {
                    <div class="lbl">Datos disponibles</div>
                    <div class="chips">@for (a of o.available; track a) { <span class="badge pos">{{ a }}</span> }</div>
                  }
                  @if ((o.missing ?? []).length) {
                    <div class="lbl">Datos que faltan</div>
                    <div class="chips">@for (a of o.missing; track a) { <span class="badge gray">{{ a }}</span> }</div>
                  }
                  @if ((o.needs_validation ?? []).length) {
                    <div class="lbl">Por validar con la empresa</div>
                    <ul>@for (a of o.needs_validation; track a) { <li>{{ a }}</li> }</ul>
                  }
                  @if (o.confidence) { <div class="note mt-2">Confianza en la estimación: {{ tierText(o.confidence).toLowerCase() }}.</div> }
                  <div class="disclaimer">{{ o.disclaimer || defaultDisclaimer }}</div>
                </details>
              }
            } @else {
              <!-- Backend anterior: solo existe el encaje con Genesys -->
              <div class="row sm">
                <b>Genesys Cloud CX</b>
                <span class="badge {{ tierCls(c.genesys_tier) }}">{{ c.genesys_score }} · {{ c.genesys_tier }}</span>
              </div>
              @if (c.genesys_reason) { <p class="small mt-2 mb-0">{{ c.genesys_reason }}</p> }
              <div class="disclaimer">{{ defaultDisclaimer }}</div>
            }
          </section>

          <!-- Contactos -->
          <section class="sec" aria-labelledby="cd-con">
            <h3 id="cd-con">Contactos</h3>
            <div class="group">
              <h4>Canales corporativos</h4>
              @if (c.phone) {
                <div class="row sm">
                  <app-icon name="phone" [size]="14" />
                  <a class="link mono" [href]="'tel:' + c.phone">{{ c.phone }}</a>
                  <button type="button" class="btn sm ghost" (click)="copy(c.phone)" aria-label="Copiar teléfono">Copiar</button>
                  <span class="note">Teléfono oficial del registro</span>
                </div>
              } @else { <div class="note">Sin teléfono corporativo en el registro.</div> }
              @if (c.website) {
                <div class="row sm mt-2"><app-icon name="globe" [size]="14" />
                  <a class="link break" [href]="webHref(c.website)" target="_blank" rel="noopener noreferrer">{{ c.website }}</a></div>
              }
            </div>
            <div class="group">
              <h4>Responsables identificados</h4>
              @if (c.legal_rep_name) {
                <div><b>{{ c.legal_rep_name }}</b>
                  @if (c.legal_rep_title) { <span class="muted"> · {{ c.legal_rep_title }}</span> }
                  @if (c.legal_rep_is_company) { <span class="badge gray">es otra empresa</span> }
                </div>
                <div class="note">Representante legal según el registro; no necesariamente es quien decide la compra.</div>
              } @else { <div class="note">Aún no hay responsables identificados.</div> }
            </div>
            @if (titles.length) {
              <div class="group">
                <h4>Cargos recomendados pendientes de identificar</h4>
                <div class="chips">@for (t of titles; track t) { <span class="tag">{{ t }}</span> }</div>
                <div class="note mt-1">Con las personas que ocupan estos cargos conviene abrir la conversación.</div>
              </div>
            }
          </section>

          <!-- Finanzas -->
          <section class="sec" aria-labelledby="cd-fin">
            <h3 id="cd-fin">Finanzas @if (c.fiscal_year) { <span class="muted small">· ejercicio {{ c.fiscal_year }}</span> }</h3>
            <dl class="facts">
              @for (r of finance(c); track r.label) {
                <div><dt>{{ r.label }}</dt>
                  <dd>@if (r.unknown) { <span class="unknown" title="desconocido">—</span> } @else { {{ r.text }} }</dd></div>
              }
            </dl>
            @if (!c.has_financials) { <div class="note mt-2">Esta empresa no tiene estados financieros cargados.</div> }
          </section>

          <!-- Fuentes y calidad de datos -->
          <section class="sec" aria-labelledby="cd-src">
            <h3 id="cd-src">Fuentes y calidad de los datos</h3>
            <ul class="small" style="margin:0;padding-left:18px">
              @for (s of sources(c); track s.name) { <li><b>{{ s.name }}</b>: {{ s.detail }}</li> }
            </ul>
            <dl class="facts mt-2">
              @if (c.last_balance_year) { <div><dt>Último balance presentado</dt><dd>{{ c.last_balance_year }}</dd></div> }
              @if (c.directory_updated_at) { <div><dt>Directorio actualizado</dt><dd>{{ c.directory_updated_at.slice(0, 10) }}</dd></div> }
              @if (best; as b) {
                @if (b.data_quality !== null && b.data_quality !== undefined) { <div><dt>Calidad de datos</dt><dd>{{ b.data_quality }} de 100</dd></div> }
                @if (b.model_version) { <div><dt>Modelo de puntuación</dt><dd class="mono small">{{ b.model_version }}</dd></div> }
              }
            </dl>
          </section>
        }
      </div>

      <div class="dft">
        <button type="button" class="btn" (click)="close.emit()">Cerrar</button>
        <button type="button" class="btn" [disabled]="!ruc" (click)="goDetail()">Abrir ficha completa</button>
        <button type="button" class="btn primary" [disabled]="!ruc" (click)="goDetail()"
          title="Abre la ficha, donde se investiga la empresa para venta">Investigar para venta</button>
      </div>
    </aside>
  `,
})
export class CompanyDrawer implements OnChanges, AfterViewInit, OnDestroy {
  private api = inject(ApiService);
  private router = inject(Router);
  private toast = inject(ToastService);

  @Input({ required: true }) ruc = '';
  @Input() country: string | null = null;
  /** Nombre que ya se conoce por la fila, mientras llega el detalle. */
  @Input() fallbackName = '';
  @Output() close = new EventEmitter<void>();

  @ViewChild('panel') panelEl!: ElementRef<HTMLElement>;
  @ViewChild('closeBtn') closeBtn!: ElementRef<HTMLButtonElement>;

  company: EcCompany | null = null;
  loading = true;
  error: string | null = null;
  opps: ProductScore[] = [];
  titles: string[] = [];
  best: ProductScore | null = null;
  readonly defaultDisclaimer = 'Afinidad estimada a partir de datos del registro; no es probabilidad de cierre.';

  name = displayName;
  loc = locationText;
  tierCls = tierClass;
  tierText = tierLabel;
  sources = (c: EcCompany) => sourcesFor(c.country);
  private opener: HTMLElement | null =
    typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null;

  ngOnChanges(): void {
    this.load();
  }

  ngAfterViewInit(): void {
    setTimeout(() => this.closeBtn?.nativeElement.focus());
  }

  ngOnDestroy(): void {
    const el = this.opener;
    if (el && el !== document.body && el.isConnected) el.focus({ preventScroll: true });
  }

  load(): void {
    if (!this.ruc) return;
    this.loading = true;
    this.error = null;
    const ruc = this.ruc;
    this.api.ecCompany(ruc, this.country).subscribe({
      next: (c) => {
        if (ruc !== this.ruc) return;
        this.company = c;
        this.opps = sortedOpportunities(c.opportunities);
        this.best = this.opps[0] ?? null;
        this.titles = this.best?.suggested_titles ?? [];
        this.loading = false;
      },
      error: (e) => {
        this.loading = false;
        this.error = (e as { status?: number })?.status === 404 ? 'No encontramos esta empresa en el catálogo.' : apiError(e);
      },
    });
  }

  countryLabel(code: string | null | undefined): string {
    return countryName(code);
  }
  inactive(c: EcCompany): boolean {
    return !!c.legal_status && c.legal_status.trim().toUpperCase() !== 'ACTIVA';
  }
  webHref(w: string): string {
    return /^https?:\/\//i.test(w) ? w : `https://${w}`;
  }

  finance(c: EcCompany): { label: string; text: string; unknown: boolean }[] {
    const m = (v: number | null | undefined) => ({ text: moneyOrDash(v, c.currency), unknown: v === null || v === undefined });
    return [
      { label: 'Ventas', ...m(c.revenue) },
      { label: 'Ingresos totales', ...m(c.total_income) },
      { label: 'Activos', ...m(c.assets) },
      { label: 'Patrimonio', ...m(c.equity) },
      { label: 'Utilidad neta', ...m(c.net_profit) },
      { label: 'Capital suscrito', ...m(c.subscribed_capital) },
      { label: 'Empleados', text: intOrDash(c.employees), unknown: c.employees === null || c.employees === undefined },
    ];
  }

  copy(text: string | null | undefined): void {
    if (!text) return;
    if (!navigator.clipboard) {
      this.toast.error('Tu navegador no permite copiar automáticamente');
      return;
    }
    navigator.clipboard.writeText(text).then(
      () => this.toast.success('Teléfono copiado'),
      () => this.toast.error('No se pudo copiar'),
    );
  }

  goDetail(): void {
    this.router.navigate(['/buscar', this.ruc]);
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.close.emit();
  }

  trap(ev: KeyboardEvent): void {
    if (ev.key !== 'Tab') return;
    const root = this.panelEl.nativeElement;
    const items = Array.from(
      root.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'),
    ).filter((e) => e.offsetParent !== null);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (ev.shiftKey && (active === first || active === root)) {
      ev.preventDefault();
      last.focus();
    } else if (!ev.shiftKey && active === last) {
      ev.preventDefault();
      first.focus();
    }
  }
}
