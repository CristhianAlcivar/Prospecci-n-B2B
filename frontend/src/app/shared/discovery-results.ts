import { Component, ElementRef, EventEmitter, HostListener, Input, OnChanges, Output, inject } from '@angular/core';

import {
  COLUMNS,
  ColumnKey,
  affinityTitle,
  displayName,
  intOrDash,
  loadColumns,
  locationText,
  moneyOrDash,
  pageInfo,
  PageInfo,
  saveColumns,
  sentenceCase,
  tierLabel,
  titleCase,
  countryName,
  placeText,
  uniformValue,
} from '../core/discovery';
import { EcCompany, ProductScoreBrief } from '../core/models';
import { ToastService } from '../core/toast.service';
import { tierClass } from '../core/tones';
import { Icon } from './icon';

/** Nivel de afinidad; si el backend no lo manda, se deduce de la cifra (mismos cortes que el puntuador). */
function tierOf(tier: string | null | undefined, affinity: number): string {
  const t = { alto: 'alta', medio: 'media', bajo: 'baja' }[tier ?? ''] ?? tier;
  if (t === 'alta' || t === 'media' || t === 'baja') return t;
  return affinity >= 70 ? 'alta' : affinity >= 40 ? 'media' : 'baja';
}

const AVATAR_TONES = ['indigo', 'sky', 'teal', 'violet', 'amber', 'orange', 'green'];

/** Cifra de afinidad de una fila: producto activo, mejor producto o (backend anterior) Genesys. */
interface Fit {
  product: string;
  affinity: number;
  tier: string;
}

/**
 * Resultados del descubrimiento: tabla con selección múltiple, columnas que se
 * pueden ocultar, cabeceras ordenables y paginación; en pantallas estrechas
 * (<720 px) se muestran tarjetas. Solo presenta y emite: quien la usa decide
 * qué hacer con el orden, la página o la fila (que abre el panel lateral).
 *
 * `interactive` = el backend sabe aplicar cambios al estado de la búsqueda
 * (ordenar y paginar). Si no, esos controles no se muestran.
 */
@Component({
  selector: 'app-discovery-results',
  imports: [Icon],
  styles: [
    `
      :host { display: block; }
      .bar { display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; padding: 12px 16px; border-bottom: 1px solid var(--border); font-size: var(--fs-sm); background: var(--surface); }
      .bar .grow { flex: 1 1 auto; }
      .sel-bar { background: var(--brand-soft); color: var(--brand-ink); font-weight: 600; }
      .menu-wrap { position: relative; }
      .menu { position: absolute; right: 0; top: calc(100% + 4px); z-index: 5; min-width: 240px; padding: 8px; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; box-shadow: var(--shadow-md); animation: rise var(--dur-fast) var(--ease) both; }
      .menu label { display: flex; align-items: center; gap: 8px; padding: 7px 8px; font-size: var(--fs-sm); cursor: pointer; border-radius: var(--radius-xs); }
      .menu label:hover { background: var(--surface-2); }
      th.sortable { cursor: pointer; user-select: none; }
      th.sortable:hover { color: var(--text); }
      th .sort { display: inline-flex; align-items: center; gap: 4px; background: none; border: 0; padding: 0; font: inherit; color: inherit; cursor: pointer; }
      th .sort.on { color: var(--ai-ink); }
      tr.co-row:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .name { min-width: 220px; max-width: 340px; }
      /* Nombres largos del registro: dos líneas como mucho; el completo va en el title. */
      .clamp { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
      .name .row-name { display: flex; align-items: flex-start; gap: 6px; }
      .industry { min-width: 180px; max-width: 280px; }
      /* Lo que comparten todas las filas se dice una vez, aquí, y sale de la tabla. */
      .shared { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; color: var(--muted); min-width: 0; }
      .shared .lbl { font: 500 11px/1.4 var(--font-mono); letter-spacing: 0.08em; text-transform: uppercase; }
      .shared .val { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px; background: var(--surface-2); border: 1px solid var(--border); color: var(--text-2); font-weight: 500; }
      .unknown { color: var(--muted-2); cursor: help; }
      .tel-ico { display: inline-grid; place-items: center; width: 28px; height: 28px; border-radius: 50%; color: var(--pos); background: var(--pos-bg); }
      .tel-ico:hover { background: var(--pos-border); }
      .pager { display: flex; align-items: center; gap: var(--sp-2); padding: 12px 16px; border-top: 1px solid var(--border); font-size: var(--fs-sm); color: var(--text-2); }
      .pager .label { margin-right: auto; font-variant-numeric: tabular-nums; }

      /* Tarjetas para pantallas estrechas */
      .cards { display: none; }
      .co-card { display: block; width: 100%; text-align: left; padding: 14px 16px; border: 0; border-bottom: 1px solid var(--border); background: var(--surface); font: inherit; color: inherit; cursor: pointer; }
      .co-card:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .co-card.selected { background: var(--brand-soft); }
      .co-card .top { display: flex; align-items: flex-start; gap: 10px; }
      .co-card .meta { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 8px; font-size: var(--fs-xs); color: var(--text-2); }
      @media (max-width: 720px) {
        .desktop { display: none; }
        .cards { display: block; }
      }
    `,
  ],
  template: `
    <div class="bar">
      @if (selectedCount) {
        <span class="sel-bar" style="padding:2px 10px;border-radius:999px" role="status">{{ selectedCount }} seleccionada(s)</span>
        <button type="button" class="btn sm" (click)="copyPhones()" title="Copia los teléfonos corporativos de las empresas seleccionadas">Copiar teléfonos</button>
        <button type="button" class="btn sm ghost" (click)="clearSelection()">Quitar selección</button>
      } @else if (sharedFacts.length) {
        <div class="shared" role="note" aria-label="Datos que comparten todas las empresas de esta página">
          <span class="lbl">Todas</span>
          @for (f of sharedFacts; track f.key) {
            <span class="val" [title]="f.title">{{ f.text }}</span>
          }
        </div>
      }
      <span class="grow"></span>
      <div class="menu-wrap">
        <button type="button" class="btn sm" aria-haspopup="true" [attr.aria-expanded]="menuOpen" (click)="menuOpen = !menuOpen">
          Columnas
        </button>
        @if (menuOpen) {
          <div class="menu" role="group" aria-label="Columnas visibles">
            @for (c of columnList; track c.key) {
              <label><input type="checkbox" [checked]="visible.includes(c.key)" (change)="toggleColumn(c.key)" /> {{ c.label }}</label>
            }
          </div>
        }
      </div>
    </div>

    <div class="table-wrap flush desktop">
      <table class="tbl dr-table" aria-label="Empresas encontradas">
        <thead>
          <tr>
            <th class="sel"><input type="checkbox" aria-label="Seleccionar todas las empresas de esta página"
              [checked]="allSelected" (change)="toggleAll()" /></th>
            <th [attr.aria-sort]="sortAttr('name')">
              @if (interactive) { <button type="button" class="sort" [class.on]="orderBy === 'name'" (click)="sort.emit('name')" title="Ordenar por nombre">Empresa {{ arrow('name') }}</button> }
              @else { Empresa }
            </th>
            @if (col('location')) { <th>{{ sameCountry ? 'Ubicación' : 'País y ubicación' }}</th> }
            @if (col('industry')) { <th>Industria</th> }
            @if (show('revenue')) {
              <th class="num" [attr.aria-sort]="sortAttr('revenue')">
                @if (interactive) { <button type="button" class="sort" [class.on]="orderBy === 'revenue'" (click)="sort.emit('revenue')" title="Ordenar por ventas">Ventas {{ arrow('revenue') }}</button> } @else { Ventas }
              </th>
            }
            @if (show('employees')) {
              <th class="num" [attr.aria-sort]="sortAttr('employees')">
                @if (interactive) { <button type="button" class="sort" [class.on]="orderBy === 'employees'" (click)="sort.emit('employees')" title="Ordenar por empleados">Empleados {{ arrow('employees') }}</button> } @else { Empleados }
              </th>
            }
            @if (col('product')) { <th>Producto recomendado</th> }
            @if (col('affinity')) {
              <th [attr.aria-sort]="sortAttr('priority')" title="Afinidad estimada con la solución; no es probabilidad de cierre">
                @if (interactive) { <button type="button" class="sort" [class.on]="isAffinityOrder()" (click)="sort.emit('priority')" title="Ordenar por prioridad comercial">Afinidad {{ isAffinityOrder() ? '↓' : '' }}</button> } @else { Afinidad }
              </th>
            }
            @if (col('contact')) { <th class="center">Contacto</th> }
            <th class="actions"><span class="sr-only">Acciones</span></th>
          </tr>
        </thead>
        <tbody>
          @for (c of rows; track c.id) {
            <tr class="co-row" tabindex="0" [class.selected]="isSelected(c)" [attr.aria-label]="'Ver detalle de ' + name(c)"
              (click)="open.emit(c)" (keydown.enter)="open.emit(c)" (keydown.space)="$event.preventDefault(); open.emit(c)"
              [title]="activity(c)">
              <td class="sel" (click)="$event.stopPropagation()" (keydown.enter)="$event.stopPropagation()" (keydown.space)="$event.stopPropagation()">
                <input type="checkbox" [checked]="isSelected(c)" (change)="toggle(c)" [attr.aria-label]="'Seleccionar ' + name(c)" />
              </td>
              <td class="name">
                <div class="dr-co">
                  <span class="dr-av" [attr.data-tone]="avatarTone(c)" aria-hidden="true">{{ initials(c) }}</span>
                  <div class="dr-co-txt">
                    <div class="row-name">
                      <span class="cell-name clamp" [title]="name(c)">{{ name(c) }}</span>
                      @if (inactive(c)) { <span class="badge red" title="Situación legal en el registro: no está activa">{{ legal(c) }}</span> }
                    </div>
                    <div class="cell-sub mono">{{ c.ruc }}</div>
                  </div>
                </div>
              </td>
              @if (col('location')) { <td class="small">{{ loc(c) }}</td> }
              @if (col('industry')) { <td class="small industry"><span class="clamp" [title]="activity(c)">{{ activity(c) || '—' }}</span></td> }
              @if (show('revenue')) {
                <td class="num">@if (c.revenue === null || c.revenue === undefined) { <span class="unknown" title="desconocido">—</span> } @else {
                  <div class="dr-money">{{ money(c.revenue, c.currency) }}</div>
                  <span class="dr-mbar" [title]="'Ventas frente a la mayor de esta página'"><i [style.width.%]="revPct(c)"></i></span>
                }</td>
              }
              @if (show('employees')) {
                <td class="num">@if (c.employees === null || c.employees === undefined) { <span class="unknown" title="desconocido">—</span> } @else { {{ ints(c.employees) }} }</td>
              }
              @if (col('product')) { <td class="small">{{ fit(c)?.product || '—' }}</td> }
              @if (col('affinity')) {
                <td>
                  @if (fit(c); as f) {
                    <span class="dr-aff" [attr.data-tier]="f.tier" [title]="affTitle(f)">
                      <b>{{ f.affinity }}</b>
                      <span class="dr-aff-track"><i [style.width.%]="f.affinity"></i></span>
                      <small>{{ tierText(f.tier) }}</small>
                    </span>
                  } @else { <span class="unknown" title="desconocido">—</span> }
                </td>
              }
              @if (col('contact')) {
                <td class="center" (click)="$event.stopPropagation()">
                  @if (c.phone) {
                    <a class="tel-ico" [href]="'tel:' + c.phone" [title]="'Llamar al ' + c.phone" [attr.aria-label]="'Llamar a ' + name(c) + ' al ' + c.phone"><app-icon name="phone" [size]="14" /></a>
                  } @else { <span class="unknown" title="Sin teléfono corporativo">—</span> }
                </td>
              }
              <td class="actions">
                <button type="button" class="btn sm dr-go" [disabled]="busy" (click)="$event.stopPropagation(); investigate.emit(c)"
                  (keydown.enter)="$event.stopPropagation()" (keydown.space)="$event.stopPropagation()" aria-label="Investigar para venta"
                  title="Investiga la web de la empresa y arma el enfoque de llamada (tarda entre 1 y 3 minutos)"><app-icon name="sparkles" [size]="14" /> Investigar</button>
              </td>
            </tr>
          }
        </tbody>
      </table>
    </div>

    <div class="cards">
      @for (c of rows; track c.id) {
        <div class="co-card" [class.selected]="isSelected(c)" role="button" tabindex="0" [attr.aria-label]="'Ver detalle de ' + name(c)"
          (click)="open.emit(c)" (keydown.enter)="open.emit(c)" (keydown.space)="$event.preventDefault(); open.emit(c)">
          <div class="top">
            <input type="checkbox" [checked]="isSelected(c)" (click)="$event.stopPropagation()" (change)="toggle(c)" [attr.aria-label]="'Seleccionar ' + name(c)" />
            <div class="grow">
              <div class="cell-name clamp" [title]="name(c)">{{ name(c) }}</div>
              @if (!hidden.has('location')) { <div class="cell-sub">{{ loc(c) }}</div> }
            </div>
            @if (!hidden.has('affinity')) {
              @if (fit(c); as f) { <span class="badge {{ tierCls(f.tier) }}" [title]="affTitle(f)">{{ tierText(f.tier) }} · {{ f.affinity }}</span> }
            }
          </div>
          <div class="meta">
            <span title="Ventas">Ventas: {{ money(c.revenue, c.currency) }}</span>
            <span>Empleados: {{ ints(c.employees) }}</span>
            @if (!hidden.has('product')) {
              @if (fit(c); as f) { <span>{{ f.product }}</span> }
            }
            @if (c.phone) { <a [href]="'tel:' + c.phone" (click)="$event.stopPropagation()" class="link">Llamar {{ c.phone }}</a> }
          </div>
        </div>
      }
    </div>

    @if (interactive && page.total > 0) {
      <nav class="pager" aria-label="Paginación de resultados">
        <span class="label small muted" role="status">{{ page.label }}</span>
        <button type="button" class="btn sm" [disabled]="!page.hasPrev || busy" (click)="paginate.emit(page.prevOffset)">Anterior</button>
        <button type="button" class="btn sm" [disabled]="!page.hasNext || busy" (click)="paginate.emit(page.nextOffset)">Siguiente</button>
      </nav>
    } @else if (total > rows.length) {
      <div class="pager small muted">Mostrando {{ rows.length }} de {{ ints(total) }} coincidencias: afina con más criterios (provincia, tamaño, sector).</div>
    }
  `,
})
export class DiscoveryResults implements OnChanges {
  private toast = inject(ToastService);
  private host = inject(ElementRef<HTMLElement>);

  @Input() rows: EcCompany[] = [];
  @Input() total = 0;
  @Input() offset = 0;
  @Input() limit = 0;
  @Input() orderBy: string | null = null;
  @Input() interactive = false;
  @Input() busy = false;

  @Output() open = new EventEmitter<EcCompany>();
  @Output() investigate = new EventEmitter<EcCompany>();
  @Output() sort = new EventEmitter<string>();
  @Output() paginate = new EventEmitter<number>();

  columnList = COLUMNS;
  visible: ColumnKey[] = loadColumns();
  menuOpen = false;
  page: PageInfo = pageInfo(0, 0, 0, 0);
  private selection = new Map<string, EcCompany>();

  money = moneyOrDash;
  ints = intOrDash;
  tierCls = tierClass;
  tierText = tierLabel;

  /** Columnas que se ocultan porque todas las filas dicen lo mismo. */
  hidden = new Set<ColumnKey>();
  /** Todas las filas son del mismo país: la ubicación muestra solo ciudad/provincia. */
  sameCountry = false;
  sharedFacts: { key: string; text: string; title: string }[] = [];
  private maxRevenue = 0;

  ngOnChanges(): void {
    this.page = pageInfo(this.offset, this.limit, this.total, this.rows.length);
    this.computeShared();
  }

  private computeShared(): void {
    const rows = this.rows;
    this.maxRevenue = rows.reduce((m, c) => Math.max(m, c.revenue ?? 0), 0);
    const facts: { key: string; text: string; title: string }[] = [];
    const hidden = new Set<ColumnKey>();

    const country = uniformValue(rows, (c) => countryName(c.country));
    const place = uniformValue(rows, (c) => {
      const p = placeText(c);
      return p === '—' ? null : p;
    });
    this.sameCountry = !!country;
    if (this.show('location') && (country || place)) {
      const text = [country, place].filter(Boolean).join(' · ');
      facts.push({ key: 'location', text, title: 'Ubicación común a todas las empresas de esta página' });
      if (place && (country || !rows.some((c) => c.country))) hidden.add('location');
    }

    const product = uniformValue(rows, (c) => this.fit(c)?.product);
    if (product && this.show('product')) {
      facts.push({ key: 'product', text: product, title: 'Producto recomendado para todas las empresas de esta página' });
      hidden.add('product');
    }

    const aff = uniformValue(rows, (c) => {
      const f = this.fit(c);
      return f ? `${f.tier}|${f.affinity}` : null;
    });
    if (aff && this.show('affinity')) {
      const f = this.fit(rows[0])!;
      facts.push({ key: 'affinity', text: `Afinidad ${this.tierText(f.tier).toLowerCase()} · ${f.affinity}`, title: this.affTitle(f) });
      hidden.add('affinity');
    }

    if (this.show('contact') && rows.length >= 3 && rows.every((c) => !c.phone)) {
      facts.push({ key: 'contact', text: 'Sin teléfono corporativo', title: 'Ninguna empresa de esta página tiene teléfono corporativo en el registro' });
      hidden.add('contact');
    }

    this.hidden = hidden;
    this.sharedFacts = facts;
  }

  /** Columna visible: elegida por el usuario y no redundante. */
  col(k: ColumnKey): boolean {
    return this.show(k) && !this.hidden.has(k);
  }

  @HostListener('document:click', ['$event'])
  closeMenu(ev: Event): void {
    if (this.menuOpen && !this.host.nativeElement.contains(ev.target)) this.menuOpen = false;
  }

  show(k: ColumnKey): boolean {
    return this.visible.includes(k);
  }

  toggleColumn(k: ColumnKey): void {
    this.visible = this.visible.includes(k) ? this.visible.filter((x) => x !== k) : COLUMNS.map((c) => c.key).filter((x) => x === k || this.visible.includes(x));
    saveColumns(this.visible);
    this.computeShared();
  }

  name(c: EcCompany): string {
    return titleCase(displayName(c));
  }
  loc(c: EcCompany): string {
    if (this.sameCountry) return placeText(c);
    const place = placeText(c);
    return [countryName(c.country), place === '—' ? '' : place].filter(Boolean).join(' · ') || locationText(c);
  }
  initials(c: EcCompany): string {
    const words = this.name(c).replace(/\b(S\.?A\.?S?|C\.?A\.?|CIA\.?|LTDA\.?|S\.?R\.?L\.?)\b/gi, '').split(/[\s-]+/).filter((w) => /\p{L}/u.test(w) && !/^(de|del|la|las|los|el|y|e|en)$/i.test(w));
    return ((words[0]?.[0] ?? '?') + (words[1]?.[0] ?? '')).toUpperCase();
  }
  avatarTone(c: EcCompany): string {
    let h = 0;
    for (const ch of c.ruc || this.name(c)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
    return AVATAR_TONES[h % AVATAR_TONES.length];
  }
  /** Ventas como % de la mayor de la página (para la barrita bajo la cifra). */
  revPct(c: EcCompany): number {
    return this.maxRevenue > 0 && c.revenue ? Math.max(3, Math.round((c.revenue / this.maxRevenue) * 100)) : 0;
  }
  activity(c: EcCompany): string {
    return sentenceCase(c.activity);
  }
  legal(c: EcCompany): string {
    return sentenceCase(c.legal_status);
  }
  inactive(c: EcCompany): boolean {
    return !!c.legal_status && c.legal_status.trim().toUpperCase() !== 'ACTIVA';
  }

  fit(c: EcCompany): Fit | null {
    const b: ProductScoreBrief | null | undefined = c.product_score ?? c.best_product;
    if (b) return { product: b.product_name, affinity: b.affinity, tier: tierOf(b.tier, b.affinity) };
    // Backend anterior: solo existe el encaje con Genesys.
    if (c.genesys_score !== undefined && c.genesys_score !== null)
      return { product: 'Genesys Cloud CX', affinity: c.genesys_score, tier: tierOf(c.genesys_tier, c.genesys_score) };
    return null;
  }
  affTitle(f: Fit): string {
    return affinityTitle(f.product, f.affinity, f.tier);
  }

  // --- orden ---
  isAffinityOrder(): boolean {
    return this.orderBy === 'priority' || this.orderBy === 'genesys_score';
  }
  arrow(key: string): string {
    return this.orderBy === key ? '↓' : '';
  }
  sortAttr(key: string): string | null {
    const on = key === 'priority' ? this.isAffinityOrder() : this.orderBy === key;
    return on ? 'descending' : null;
  }

  // --- selección ---
  get selectedCount(): number {
    return this.selection.size;
  }
  get allSelected(): boolean {
    return this.rows.length > 0 && this.rows.every((c) => this.isSelected(c));
  }
  private key(c: EcCompany): string {
    return `${c.country ?? 'EC'}:${c.ruc}`;
  }
  isSelected(c: EcCompany): boolean {
    return this.selection.has(this.key(c));
  }
  toggle(c: EcCompany): void {
    const k = this.key(c);
    if (this.selection.has(k)) this.selection.delete(k);
    else this.selection.set(k, c);
  }
  toggleAll(): void {
    const all = this.allSelected;
    for (const c of this.rows) {
      if (all) this.selection.delete(this.key(c));
      else this.selection.set(this.key(c), c);
    }
  }
  clearSelection(): void {
    this.selection.clear();
  }
  copyPhones(): void {
    const phones = [...this.selection.values()].filter((c) => !!c.phone).map((c) => `${this.name(c)}: ${c.phone}`);
    if (!phones.length) {
      this.toast.info('Ninguna de las empresas seleccionadas tiene teléfono corporativo');
      return;
    }
    if (!navigator.clipboard) {
      this.toast.error('Tu navegador no permite copiar automáticamente');
      return;
    }
    navigator.clipboard.writeText(phones.join('\n')).then(
      () => this.toast.success(`${phones.length} teléfono(s) copiado(s)`),
      () => this.toast.error('No se pudo copiar'),
    );
  }
}
