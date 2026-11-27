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
  tierLabel,
} from '../core/discovery';
import { EcCompany, ProductScoreBrief } from '../core/models';
import { ToastService } from '../core/toast.service';
import { tierClass } from '../core/tones';
import { Icon } from './icon';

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
      .bar { display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; padding: 8px 14px; border-bottom: 1px solid var(--border); font-size: 12.5px; }
      .bar .grow { flex: 1 1 auto; }
      .sel-bar { background: var(--primary-soft); color: var(--primary); font-weight: 600; }
      .menu-wrap { position: relative; }
      .menu { position: absolute; right: 0; top: calc(100% + 4px); z-index: 5; min-width: 220px; padding: 8px; background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md); box-shadow: var(--shadow-md); }
      .menu label { display: flex; align-items: center; gap: 8px; padding: 5px 6px; font-size: 13px; cursor: pointer; border-radius: 6px; }
      .menu label:hover { background: var(--surface-2); }
      th.sortable { cursor: pointer; user-select: none; }
      th.sortable:hover { color: var(--primary); }
      th .sort { display: inline-flex; align-items: center; gap: 4px; background: none; border: 0; padding: 0; font: inherit; color: inherit; cursor: pointer; }
      th .sort.on { color: var(--primary); }
      tr.co-row:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .name { min-width: 200px; max-width: 280px; }
      .name .cell-name { overflow-wrap: anywhere; }
      .unknown { color: var(--muted-2); cursor: help; }
      .tel-ico { display: inline-grid; place-items: center; width: 28px; height: 28px; border-radius: 50%; color: var(--pos); background: var(--pos-bg); }
      .tel-ico:hover { background: var(--pos-border); }
      .pager { display: flex; align-items: center; gap: var(--sp-2); padding: 10px 14px; }
      .pager .label { margin-right: auto; font-variant-numeric: tabular-nums; }

      /* Tarjetas para pantallas estrechas */
      .cards { display: none; }
      .co-card { display: block; width: 100%; text-align: left; padding: 12px 14px; border: 0; border-bottom: 1px solid var(--border); background: var(--surface); font: inherit; color: inherit; cursor: pointer; }
      .co-card:focus-visible { outline: 2px solid var(--primary); outline-offset: -2px; }
      .co-card.selected { background: var(--primary-soft); }
      .co-card .top { display: flex; align-items: flex-start; gap: 10px; }
      .co-card .meta { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 6px; font-size: 12.5px; color: var(--text-2); }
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
      <table class="tbl" aria-label="Empresas encontradas">
        <thead>
          <tr>
            <th class="sel"><input type="checkbox" aria-label="Seleccionar todas las empresas de esta página"
              [checked]="allSelected" (change)="toggleAll()" /></th>
            <th [attr.aria-sort]="sortAttr('name')">
              @if (interactive) { <button type="button" class="sort" [class.on]="orderBy === 'name'" (click)="sort.emit('name')" title="Ordenar por nombre">Empresa {{ arrow('name') }}</button> }
              @else { Empresa }
            </th>
            @if (show('location')) { <th>País y ubicación</th> }
            @if (show('industry')) { <th>Industria</th> }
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
            @if (show('product')) { <th>Producto recomendado</th> }
            @if (show('affinity')) {
              <th [attr.aria-sort]="sortAttr('priority')" title="Afinidad estimada con la solución; no es probabilidad de cierre">
                @if (interactive) { <button type="button" class="sort" [class.on]="isAffinityOrder()" (click)="sort.emit('priority')" title="Ordenar por prioridad comercial">Afinidad {{ isAffinityOrder() ? '↓' : '' }}</button> } @else { Afinidad }
              </th>
            }
            @if (show('contact')) { <th class="center">Contacto</th> }
            <th class="actions"><span class="sr-only">Acciones</span></th>
          </tr>
        </thead>
        <tbody>
          @for (c of rows; track c.id) {
            <tr class="co-row" tabindex="0" [class.selected]="isSelected(c)" [attr.aria-label]="'Ver detalle de ' + name(c)"
              (click)="open.emit(c)" (keydown.enter)="open.emit(c)" (keydown.space)="$event.preventDefault(); open.emit(c)"
              [title]="c.activity || ''">
              <td class="sel" (click)="$event.stopPropagation()" (keydown.enter)="$event.stopPropagation()" (keydown.space)="$event.stopPropagation()">
                <input type="checkbox" [checked]="isSelected(c)" (change)="toggle(c)" [attr.aria-label]="'Seleccionar ' + name(c)" />
              </td>
              <td class="name">
                <div class="cell-name">{{ name(c) }}
                  @if (inactive(c)) { <span class="badge red" title="Situación legal en el registro: no está activa">{{ c.legal_status }}</span> }
                </div>
                <div class="cell-sub mono">{{ c.ruc }}</div>
              </td>
              @if (show('location')) { <td class="small">{{ loc(c) }}</td> }
              @if (show('industry')) { <td class="small">{{ c.activity || '—' }}</td> }
              @if (show('revenue')) {
                <td class="num">@if (c.revenue === null || c.revenue === undefined) { <span class="unknown" title="desconocido">—</span> } @else { {{ money(c.revenue, c.currency) }} }</td>
              }
              @if (show('employees')) {
                <td class="num">@if (c.employees === null || c.employees === undefined) { <span class="unknown" title="desconocido">—</span> } @else { {{ ints(c.employees) }} }</td>
              }
              @if (show('product')) { <td class="small">{{ fit(c)?.product || '—' }}</td> }
              @if (show('affinity')) {
                <td>
                  @if (fit(c); as f) {
                    <span class="badge {{ tierCls(f.tier) }}" [title]="affTitle(f)">{{ tierText(f.tier) }} · {{ f.affinity }}</span>
                  } @else { <span class="unknown" title="desconocido">—</span> }
                </td>
              }
              @if (show('contact')) {
                <td class="center" (click)="$event.stopPropagation()">
                  @if (c.phone) {
                    <a class="tel-ico" [href]="'tel:' + c.phone" [title]="'Llamar al ' + c.phone" [attr.aria-label]="'Llamar a ' + name(c) + ' al ' + c.phone"><app-icon name="phone" [size]="14" /></a>
                  } @else { <span class="unknown" title="Sin teléfono corporativo">—</span> }
                </td>
              }
              <td class="actions">
                <button type="button" class="btn sm" [disabled]="busy" (click)="$event.stopPropagation(); investigate.emit(c)"
                  (keydown.enter)="$event.stopPropagation()" (keydown.space)="$event.stopPropagation()"
                  title="Investiga la web de la empresa y arma el enfoque de llamada (tarda entre 1 y 3 minutos)">Investigar para venta</button>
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
              <div class="cell-name break">{{ name(c) }}</div>
              <div class="cell-sub">{{ loc(c) }}</div>
            </div>
            @if (fit(c); as f) { <span class="badge {{ tierCls(f.tier) }}" [title]="affTitle(f)">{{ tierText(f.tier) }} · {{ f.affinity }}</span> }
          </div>
          <div class="meta">
            <span title="Ventas">Ventas: {{ money(c.revenue, c.currency) }}</span>
            <span>Empleados: {{ ints(c.employees) }}</span>
            @if (fit(c); as f) { <span>{{ f.product }}</span> }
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

  ngOnChanges(): void {
    this.page = pageInfo(this.offset, this.limit, this.total, this.rows.length);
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
  }

  name(c: EcCompany): string {
    return displayName(c);
  }
  loc(c: EcCompany): string {
    return locationText(c);
  }
  inactive(c: EcCompany): boolean {
    return !!c.legal_status && c.legal_status.trim().toUpperCase() !== 'ACTIVA';
  }

  fit(c: EcCompany): Fit | null {
    const b: ProductScoreBrief | null | undefined = c.product_score ?? c.best_product;
    if (b) return { product: b.product_name, affinity: b.affinity, tier: b.tier };
    // Backend anterior: solo existe el encaje con Genesys.
    if (c.genesys_score !== undefined && c.genesys_tier) return { product: 'Genesys Cloud CX', affinity: c.genesys_score, tier: c.genesys_tier };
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
    const phones = [...this.selection.values()].filter((c) => !!c.phone).map((c) => `${displayName(c)}: ${c.phone}`);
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
