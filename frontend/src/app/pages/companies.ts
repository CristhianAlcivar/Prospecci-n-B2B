import { DecimalPipe } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { TargetCompany } from '../core/models';
import { apiError, fmtDate } from '../core/util';
import { StateBlock } from '../shared/state-block';

/** Qué cuentas muestra la lista según su estado de contacto. */
type ContactFilter = 'pending' | 'contacted' | 'all';

@Component({
  selector: 'app-companies',
  imports: [FormsModule, RouterLink, StateBlock, DecimalPipe],
  styles: [
    `
      .toolbar { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 14px; }
      .chips { display: flex; gap: 6px; flex-wrap: wrap; }
      .chip { cursor: pointer; border: 1px solid var(--border, #e5e7eb); background: var(--surface, #fff); border-radius: 999px; padding: 5px 12px; font-size: 12.5px; color: var(--muted, #475569); }
      .chip.on { background: var(--primary, #4f46e5); color: #fff; border-color: var(--primary, #4f46e5); }
      .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
      .sel { width: 34px; text-align: center; }
      /* Barra de acción en masa: solo aparece con filas seleccionadas. */
      .bulk {
        display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
        margin-bottom: 12px; padding: 9px 14px; border-radius: 10px;
        background: var(--primary-soft, #eef2ff); border: 1px solid #c7d2fe; font-size: 13px;
      }
      /* Una cuenta ya contactada está fuera de la rotación: se atenúa para que
         no compita visualmente con el trabajo pendiente. */
      table.tbl tbody tr.done td { opacity: 0.62; }
      table.tbl tbody tr.done td.cell-name { box-shadow: inset 3px 0 0 var(--pos, #16a34a); }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Empresas calificadas</h1>
        <div class="sub">Tus cuentas, calificadas A+/A/B/C. Haz clic en una para abrir su ficha (brief, empleados, finanzas, contactos, evidencia).</div>
      </div>
    </div>

    <div class="page">
      @if (error) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--neg); background:var(--neg-bg); border:1px solid #fecaca">⚠️ {{ error }}</div>
      }
      @if (notice) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--pos); background:var(--pos-bg); border:1px solid #bbf7d0">✓ {{ notice }}</div>
      }

      <!-- The discovery-filter form used to live embedded here; it was a third
           "search" scattered across the app, so it moved to /pipeline where the
           filter is defined right next to its execution. Keep only a discreet
           pointer so users who came here looking for it still find their way. -->
      <div style="margin-bottom:12px; display:flex; justify-content:flex-end">
        <a class="btn sm" routerLink="/pipeline">Definir filtro y ejecutar pipeline →</a>
      </div>

      @if (selectedCount) {
        <div class="bulk">
          <b>{{ selectedCount }} seleccionada(s)</b>
          @if (contactFilter === 'contacted') {
            <button class="btn sm" (click)="bulkContacted(false)" [disabled]="marking">
              ↩ Devolver a pendientes
            </button>
          } @else {
            <button class="btn sm primary" (click)="bulkContacted(true)" [disabled]="marking">
              @if (marking) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Marcando… }
              @else { ✓ Ya las contacté }
            </button>
          }
          <span class="muted small">Salen de Prioridades, de la preparación automática y del pipeline.</span>
          <div class="spacer"></div>
          <button class="btn sm" (click)="clearSelection()">Limpiar selección</button>
        </div>
      }

      <div class="card">
        <div class="bd">
          <div class="toolbar">
            <input class="input" style="max-width:300px" placeholder="Buscar por nombre, dominio o industria…" [(ngModel)]="query" />
            <div class="chips">
              @for (b of bands; track b) {
                <span class="chip" [class.on]="bandFilter === b" (click)="bandFilter = bandFilter === b ? '' : b">{{ b === '' ? 'Todas' : b }}</span>
              }
            </div>
            <div class="chips" style="margin-left:6px">
              @for (f of contactFilters; track f.value) {
                <span class="chip" [class.on]="contactFilter === f.value" (click)="setContactFilter(f.value)" [title]="f.hint">{{ f.label }}</span>
              }
            </div>
            <div class="spacer"></div>
            <span class="muted small">{{ filtered.length }} de {{ companies.length }}</span>
          </div>

          <app-state-block [loading]="loading" [error]="null" [empty]="!loading && !companies.length"
            [emptyTitle]="emptyTitle" [emptyText]="emptyText">
            <div class="table-wrap">
              <table class="tbl">
                <thead><tr>
                  <th class="sel">
                    <input type="checkbox" [checked]="allSelected" (change)="toggleAll()" title="Seleccionar todo lo visible" />
                  </th>
                  <th>Empresa</th><th>Cuenta</th><th>Tecnología</th><th class="num">Empleados</th><th class="num">Facturación</th><th class="num">Señales</th><th class="num">Contactos</th><th>Estado</th>
                </tr></thead>
                <tbody>
                  @for (c of filtered; track c.id) {
                    <tr style="cursor:pointer" [class.done]="!!c.contacted_at" [routerLink]="['/companies', c.id]">
                      <td class="sel" (click)="$event.stopPropagation()">
                        <input type="checkbox" [checked]="selected.has(c.id)" (change)="toggle(c.id)" />
                      </td>
                      <td class="cell-name">{{ c.name }} <span class="muted small mono">{{ c.domain || 's/ sitio' }}</span>
                        @if (c.contacted_at) {
                          <span class="badge green" style="margin-left:6px" [title]="contactedTitle(c)">✓ Contactada</span>
                        }
                        @if (c.industry) { <div class="muted small">{{ c.industry }}</div> }
                      </td>
                      <td><span class="badge {{ bandBadge(c.account_band) }}"><b>{{ c.account_band || '—' }}</b></span></td>
                      <td><span class="badge {{ techCls(c.tech_category) }}">{{ techLabel(c.tech_category) }}</span></td>
                      <td class="num">{{ c.employee_count !== null ? (c.employee_count | number) : '—' }}</td>
                      <td class="num small">{{ c.annual_revenue || '—' }}</td>
                      <td class="num">@if (c.signals_checked_at) { <b>{{ c.signal_score }}</b> } @else { <span class="muted small">—</span> }</td>
                      <td class="num muted small">{{ c.people_count || c.contact_count }}</td>
                      <td><span class="badge {{ statusCls(c.status) }}">{{ statusLabel(c.status) }}</span></td>
                    </tr>
                  }
                </tbody>
              </table>
            </div>
          </app-state-block>
        </div>
      </div>
    </div>
  `,
})
export class CompaniesPage implements OnInit {
  private api = inject(ApiService);

  companies: TargetCompany[] = [];
  loading = true;
  marking = false;
  error: string | null = null;
  notice: string | null = null;

  query = '';
  bandFilter = '';
  bands = ['', 'A+', 'A', 'B', 'C'];

  /** Por defecto solo el trabajo pendiente: lo contactado ya está hecho. */
  contactFilter: ContactFilter = 'pending';
  contactFilters: Array<{ value: ContactFilter; label: string; hint: string }> = [
    { value: 'pending', label: 'Pendientes', hint: 'Cuentas que aún no has contactado' },
    { value: 'contacted', label: 'Ya contactadas', hint: 'Cuentas fuera de la rotación de prospección' },
    { value: 'all', label: 'Todas', hint: 'Pendientes y ya contactadas' },
  ];

  /** Selección para marcar en masa (ids; sobrevive al filtro de texto). */
  selected = new Set<string>();

  ngOnInit(): void {
    this.loadCompanies();
  }

  get filtered(): TargetCompany[] {
    const q = this.query.trim().toLowerCase();
    return this.companies.filter((c) => {
      if (this.bandFilter && c.account_band !== this.bandFilter) return false;
      if (!q) return true;
      return [c.name, c.domain, c.industry].filter(Boolean).some((v) => v!.toLowerCase().includes(q));
    });
  }

  get selectedCount(): number {
    return this.selected.size;
  }

  get allSelected(): boolean {
    const rows = this.filtered;
    return rows.length > 0 && rows.every((c) => this.selected.has(c.id));
  }

  get emptyTitle(): string {
    return this.contactFilter === 'contacted' ? 'Aún sin empresas contactadas' : 'Aún sin empresas';
  }

  get emptyText(): string {
    if (this.contactFilter === 'contacted') {
      return 'Cuando marques una cuenta como "Ya la contacté" aparecerá aquí, fuera de la rotación de prospección.';
    }
    if (this.contactFilter === 'pending') {
      return 'No queda ninguna cuenta pendiente: o están todas contactadas (míralas en "Ya contactadas") o aún no has descubierto empresas.';
    }
    return "Pulsa 'Descubrir empresas nuevas' en Prioridades, o define el filtro y ejecuta el pipeline.";
  }

  setContactFilter(value: ContactFilter): void {
    if (this.contactFilter === value) return;
    this.contactFilter = value;
    this.clearSelection();
    this.loadCompanies();
  }

  toggle(id: string): void {
    if (this.selected.has(id)) this.selected.delete(id);
    else this.selected.add(id);
  }

  toggleAll(): void {
    if (this.allSelected) this.clearSelection();
    else this.filtered.forEach((c) => this.selected.add(c.id));
  }

  clearSelection(): void {
    this.selected = new Set<string>();
  }

  /** Marca (o devuelve a pendientes) todas las cuentas seleccionadas. */
  bulkContacted(contacted: boolean): void {
    const ids = [...this.selected];
    if (!ids.length || this.marking) return;
    this.marking = true;
    this.error = null;
    this.notice = null;
    const req = contacted
      ? this.api.markManyContacted(ids)
      : this.api.unmarkManyContacted(ids);
    req.subscribe({
      next: (r) => {
        this.marking = false;
        this.notice = r.message;
        this.clearSelection();
        this.loadCompanies();
      },
      error: (e) => {
        this.marking = false;
        this.error = apiError(e);
      },
    });
  }

  contactedTitle(c: TargetCompany): string {
    const when = fmtDate(c.contacted_at);
    const channel = c.contact_channel ? ` · ${c.contact_channel}` : '';
    const note = c.contact_note ? ` · ${c.contact_note}` : '';
    return `Contactada el ${when}${channel}${note}`;
  }

  loadCompanies(): void {
    this.loading = true;
    const filters =
      this.contactFilter === 'all' ? {} : { contacted: this.contactFilter === 'contacted' };
    this.api.listCompanies(filters).subscribe({
      next: (cs) => {
        this.companies = cs;
        // Suelta de la selección lo que ya no está en pantalla.
        const visible = new Set(cs.map((c) => c.id));
        this.selected = new Set([...this.selected].filter((id) => visible.has(id)));
        this.loading = false;
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
      },
    });
  }

  bandBadge(band: string | null): string {
    const m: Record<string, string> = { 'A+': 'green', A: 'blue', B: 'amber', C: 'gray' };
    return m[band || ''] || 'gray';
  }
  techCls(cat: string): string {
    const m: Record<string, string> = { competitor: 'red', target: 'blue', none: 'gray', error: 'gray' };
    return m[cat] || 'gray';
  }
  techLabel(cat: string): string {
    const m: Record<string, string> = {
      competitor: 'Competencia',
      target: 'Genesys',
      none: 'Sin CCaaS',
      error: 'No accesible',
    };
    return m[cat] || '—';
  }
  statusCls(st: string): string {
    const m: Record<string, string> = { qualified: 'green', review: 'amber', disqualified: 'gray' };
    return m[st] || 'gray';
  }
  statusLabel(st: string): string {
    const m: Record<string, string> = { qualified: 'Calificada', review: 'Revisar', disqualified: 'Descartada' };
    return m[st] || st;
  }
}
