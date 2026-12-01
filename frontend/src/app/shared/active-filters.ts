import { Component, EventEmitter, Input, OnChanges, Output } from '@angular/core';
import { FormsModule } from '@angular/forms';

import {
  FormValues,
  buildFilterPatch,
  filterLabel,
  formFromFilters,
  legacyChips,
  originLabel,
  removePatch,
  visibleFilters,
} from '../core/discovery';
import { EcAppliedFilter, EcChatPatch, EcStateFilter, ProductInfo } from '../core/models';
import { Icon } from './icon';

/**
 * Filtros de la búsqueda como etiquetas eliminables (con el origen de cada una
 * en un estilo sutil) y un panel "Más filtros" para editarlos. Todo cambio sale
 * como `patch` para que el padre lo envíe al backend.
 *
 * Sin `filters` (backend anterior, sin estado de búsqueda) cae a las etiquetas
 * de solo lectura de `legacy`, sin ningún control que el backend no soporte.
 */
@Component({
  selector: 'app-active-filters',
  imports: [FormsModule, Icon],
  styles: [
    `
      :host { display: block; }
      .tag-filter {
        display: inline-flex; align-items: center; gap: 6px; min-height: 30px; padding: 4px 6px 4px 12px; border-radius: var(--radius-pill);
        font-size: var(--fs-xs); font-weight: 500; border: 1px solid var(--ai-border); background: var(--ai-soft); color: var(--ai-ink);
        animation: rise var(--dur-in) var(--ease) both;
      }
      .tag-filter.inherited { border-style: dashed; border-color: var(--border-strong); background: var(--surface); color: var(--text-2); }
      .tag-filter.default { border-color: var(--border); background: var(--surface-2); color: var(--muted); font-weight: 500; }
      .tag-filter.fixed { padding-right: 12px; }
      .tag-filter button {
        border: 0; background: transparent; color: inherit; cursor: pointer; width: 20px; height: 20px; border-radius: 50%;
        display: inline-grid; place-items: center; padding: 0;
      }
      .tag-filter button:hover { background: color-mix(in srgb, currentColor 14%, transparent); }
      .legend { font-size: var(--fs-xs); color: var(--muted); }
      .panel { margin-top: var(--sp-3); padding: var(--sp-4); border: 1px solid var(--border); border-radius: var(--radius); background: var(--surface); box-shadow: var(--shadow); animation: rise var(--dur-in) var(--ease) both; }
      .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: var(--sp-3); }
      .grid label { display: flex; flex-direction: column; gap: 6px; font-size: var(--fs-xs); font-weight: 500; color: var(--text-2); }
      .grid label.check { flex-direction: row; align-items: center; gap: 8px; align-self: end; min-height: 36px; }
      .panel .foot { display: flex; gap: var(--sp-2); justify-content: flex-end; margin-top: var(--sp-3); }
    `,
  ],
  template: `
    <div class="chips" role="list" aria-label="Filtros aplicados">
      @if (filters) {
        @for (f of shown; track f.field) {
          <span class="tag-filter {{ f.origin }}" [class.fixed]="!f.removable || !editable" role="listitem" [title]="origin(f.origin)">
            {{ label(f) }}<span class="sr-only"> ({{ origin(f.origin) }})</span>
            @if (f.removable && editable) {
              <button type="button" [attr.aria-label]="'Quitar filtro: ' + label(f)" [disabled]="disabled" (click)="remove(f)">
                <app-icon name="x" [size]="12" />
              </button>
            }
          </span>
        }
        @if (!shown.length) { <span class="muted small">Sin filtros: se muestran todas las coincidencias.</span> }
        @if (editable) {
          <button type="button" class="btn sm ghost" [attr.aria-expanded]="open" [disabled]="disabled" (click)="toggle()">
            Más filtros
          </button>
        }
      } @else {
        @for (c of legacyList; track c.key) { <span class="badge gray" [title]="c.hint || ''">{{ c.label }}</span> }
      }
    </div>
    @if (filters && shown.length > 1 && hasMixedOrigins) {
      <div class="legend mt-1">Relleno lavanda: lo pediste · borde punteado: heredado · gris: aplicado por defecto.</div>
    }

    @if (open && editable) {
      <form class="panel" (ngSubmit)="apply()" aria-label="Más filtros">
        <div class="grid">
          <label>País
            <select class="select sm" name="country" [(ngModel)]="form['country']">
              <option [ngValue]="null">Todos</option><option value="EC">Ecuador</option><option value="PE">Perú</option>
            </select>
          </label>
          <label>Provincia<input class="input sm" name="province" [(ngModel)]="form['province']" placeholder="Ej. Pichincha" /></label>
          <label>Ciudad<input class="input sm" name="city" [(ngModel)]="form['city']" placeholder="Ej. Quito" /></label>
          <label>Sector<input class="input sm" name="sector" [(ngModel)]="form['sector']" placeholder="Ej. banca, call center" /></label>
          <label>Solución
            <select class="select sm" name="product" [(ngModel)]="form['product']">
              <option [ngValue]="null">Cualquier solución</option>
              @for (p of products; track p.key) { <option [value]="p.key">{{ p.name }}</option> }
            </select>
          </label>
          <label>Afinidad mínima
            <select class="select sm" name="min_tier" [(ngModel)]="form['min_tier']">
              <option [ngValue]="null">Cualquiera</option><option value="media">Media o mayor</option><option value="alta">Alta</option>
            </select>
          </label>
          <label>Ventas desde (US$)<input class="input sm" type="number" min="0" name="min_revenue" [(ngModel)]="form['min_revenue']" /></label>
          <label>Ventas hasta (US$)<input class="input sm" type="number" min="0" name="max_revenue" [(ngModel)]="form['max_revenue']" /></label>
          <label>Empleados desde<input class="input sm" type="number" min="0" name="min_employees" [(ngModel)]="form['min_employees']" /></label>
          <label>Empleados hasta<input class="input sm" type="number" min="0" name="max_employees" [(ngModel)]="form['max_employees']" /></label>
          <label>Situación legal<input class="input sm" name="legal_status" [(ngModel)]="form['legal_status']" placeholder="Ej. ACTIVA" /></label>
          <label class="check"><input type="checkbox" name="has_phone" [(ngModel)]="form['has_phone']" /> Solo con teléfono</label>
        </div>
        <div class="foot">
          <button type="button" class="btn sm" (click)="open = false">Cancelar</button>
          <button type="submit" class="btn primary sm" [disabled]="disabled || !changed()">Aplicar filtros</button>
        </div>
      </form>
    }
  `,
})
export class ActiveFilters implements OnChanges {
  /** Filtros del estado de la búsqueda; null = el backend no los envía. */
  @Input() filters: EcStateFilter[] | null = null;
  @Input() legacy: EcAppliedFilter | null = null;
  /** false = turno antiguo del hilo: etiquetas sin controles. */
  @Input() editable = true;
  @Input() disabled = false;
  @Input() products: ProductInfo[] = [];
  @Output() patch = new EventEmitter<EcChatPatch>();

  open = false;
  form: FormValues = {};
  shown: EcStateFilter[] = [];
  legacyList: { key: string; label: string; hint?: string }[] = [];

  ngOnChanges(): void {
    this.shown = visibleFilters(this.filters);
    this.legacyList = legacyChips(this.legacy);
    if (!this.open) this.form = formFromFilters(this.filters);
  }

  get hasMixedOrigins(): boolean {
    return new Set(this.shown.map((f) => f.origin)).size > 1;
  }

  label = filterLabel;
  origin = originLabel;

  toggle(): void {
    this.open = !this.open;
    if (this.open) this.form = { ...formFromFilters(this.filters) };
  }

  remove(f: EcStateFilter): void {
    this.patch.emit(removePatch(f.field));
  }

  changed(): boolean {
    return buildFilterPatch(formFromFilters(this.filters), this.form) !== null;
  }

  apply(): void {
    const p = buildFilterPatch(formFromFilters(this.filters), this.form);
    if (!p) return;
    this.patch.emit(p);
    this.open = false;
  }
}
