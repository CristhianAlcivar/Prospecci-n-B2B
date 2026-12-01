import { DecimalPipe } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { TargetCompany } from '../core/models';
import { LiveCountsService } from '../core/live-counts.service';
import { stageLabel } from '../core/sales';
import { avatarClass, bandClass, companyStatusClass, scoreClass, stageClass, techClass } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError, fmtDate } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';

/** Qué cuentas muestra la lista según su estado de contacto. */
type ContactFilter = 'pending' | 'contacted' | 'all';

/** `decision_maker_count` es un campo aditivo del API que aún no está en `TargetCompany` (core/models.ts). */
type CompanyRow = TargetCompany & { decision_maker_count?: number };

/** "BANCOS Y SEGUROS" / "banca" → "Bancos y seguros" / "Banca" (tipo oración). */
function sentenceCase(v: string | null | undefined): string {
  const t = (v ?? '').trim().toLowerCase();
  return t ? t.charAt(0).toUpperCase() + t.slice(1) : '';
}

@Component({
  selector: 'app-companies',
  imports: [FormsModule, RouterLink, KpiCard, StateBlock, DecimalPipe, Icon],
  styles: [
    `
      /* Una cuenta ya contactada está fuera de la rotación: se atenúa para que
         no compita visualmente con el trabajo pendiente. */
      table.tbl tbody tr.done td { opacity: 0.62; }
      table.tbl tbody tr.done td.sel { opacity: 1; box-shadow: inset 3px 0 0 var(--pos); }
      /* actividad económica: una sola línea; el texto completo va en el title */
      .activity { display: block; max-width: 210px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--fs-sm); color: var(--text-2); }
      .co-link { display: inline-flex; align-items: center; gap: 6px; }
      .dm { display: inline-flex; align-items: center; gap: 4px; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Empresas calificadas</h1>
        <div class="sub">Tus cuentas con su banda (A+, A, B, C), su etapa de venta y sus contactos. Abre una para ver el brief, los empleados y la evidencia.</div>
      </div>
      <!-- The discovery-filter form used to live embedded here; it was a third
           "search" scattered across the app, so it moved to /pipeline where the
           filter is defined right next to its execution. Keep only a discreet
           pointer so users who came here looking for it still find their way. -->
      <div class="actions">
        <a class="btn" routerLink="/pipeline"><app-icon name="zap" /> Definir filtro y ejecutar pipeline</a>
      </div>
    </div>

    <div class="page">
      @if (!loading && !loadError && companies.length) {
        <div class="kpi-grid">
          <app-kpi-card label="Cuentas en la vista" [value]="companies.length" tone="primary" icon="building" />
          <app-kpi-card label="Banda A+ y A" [value]="topBand" [tone]="topBand ? 'signal' : 'neutral'" icon="star" hint="las que más encajan" />
          <app-kpi-card label="Con decisores" [value]="withDecisionMakers" [tone]="withDecisionMakers ? 'pos' : 'neutral'" icon="users" hint="contacto con poder de decisión" />
          <app-kpi-card label="Sin contactos" [value]="withoutContacts" [tone]="withoutContacts ? 'warn' : 'neutral'" icon="alert" hint="falta encontrar a quién escribir" />
        </div>
      }

      <div class="toolbar">
        <input class="input search" aria-label="Buscar empresas" placeholder="Buscar por nombre, dominio o actividad…" [(ngModel)]="query" />
        <div class="filter-group">
          <span class="filter-label">Cuenta</span>
          <div class="chips">
            @for (b of bands; track b) {
              <button type="button" class="chip" [class.on]="bandFilter === b" (click)="bandFilter = bandFilter === b ? '' : b">
                @if (b) { <span class="dot {{ bandCls(b) }}" aria-hidden="true"></span> }{{ b === '' ? 'Todas' : b }}
              </button>
            }
          </div>
        </div>
        <div class="filter-group">
          <span class="filter-label">Contacto</span>
          <div class="chips">
            @for (f of contactFilters; track f.value) {
              <button type="button" class="chip" [class.on]="contactFilter === f.value" (click)="setContactFilter(f.value)" [title]="f.hint">{{ f.label }}</button>
            }
          </div>
        </div>
        <span class="count">{{ filtered.length }} de {{ companies.length }}</span>
      </div>

      @if (selectedCount) {
        <div class="bulk-bar">
          <b>{{ selectedCount }} seleccionada(s)</b>
          @if (contactFilter === 'contacted') {
            <button class="btn sm" (click)="bulkContacted(false)" [disabled]="marking">
              <app-icon name="refresh" [size]="14" /> Devolver a pendientes
            </button>
          } @else {
            <button class="btn sm primary" (click)="bulkContacted(true)" [disabled]="marking">
              @if (marking) { <span class="spinner"></span> Marcando… }
              @else { <app-icon name="check" [size]="14" /> Ya las contacté }
            </button>
          }
          <span class="muted small">Salen de Prioridades, de la preparación automática y del pipeline.</span>
          <div class="spacer"></div>
          <button class="btn sm ghost" (click)="clearSelection()">Limpiar selección</button>
        </div>
      }

      <div class="card clip">
        <div class="bd flush">
          <app-state-block [loading]="loading" [error]="loadError" [empty]="!loading && !loadError && !companies.length" [skeleton]="6"
            emptyArt="folder" [emptyTitle]="emptyTitle" [emptyText]="emptyText"
            [ctaLabel]="emptyCta" [ctaLink]="contactFilter === 'all' ? '/pipeline' : null" (cta)="setContactFilter(contactFilter === 'pending' ? 'contacted' : 'pending')">
            <div class="table-wrap flush">
              <table class="tbl">
                <thead><tr>
                  <th class="sel">
                    <input type="checkbox" [checked]="allSelected" (change)="toggleAll()" aria-label="Seleccionar todo lo visible" title="Seleccionar todo lo visible" />
                  </th>
                  <th>Empresa</th>
                  <th>Actividad económica</th>
                  <th>Banda</th>
                  <th>Etapa de venta</th>
                  <th>Tecnología</th>
                  <th class="num">Empleados y facturación</th>
                  <th class="num">Señales</th>
                  <th>Contactos</th>
                  <th>Estado</th>
                  <th><span class="sr-only">Seguimiento</span></th>
                </tr></thead>
                <tbody>
                  @for (c of filtered; track c.id) {
                    <tr [class.done]="!!c.contacted_at" [class.selected]="selected.has(c.id)" [routerLink]="['/companies', c.id]">
                      <td class="sel" (click)="$event.stopPropagation()">
                        <input type="checkbox" [checked]="selected.has(c.id)" (change)="toggle(c.id)" [attr.aria-label]="'Seleccionar ' + c.name" />
                      </td>
                      <td>
                        <div class="row sm nowrap">
                          <span class="avatar round {{ avatar(c.name) }}" aria-hidden="true">{{ (c.name || '?').slice(0, 1).toUpperCase() }}</span>
                          <div class="min-0">
                            <div class="row xs">
                              <span class="cell-name">{{ c.name }}</span>
                              @if (c.contacted_at) {
                                <span class="badge tone-pos" [title]="contactedTitle(c)"><app-icon name="check" [size]="11" />Contactada</span>
                              }
                            </div>
                            <div class="cell-sub mono">{{ c.domain || 's/ sitio' }}</div>
                          </div>
                        </div>
                      </td>
                      <td>
                        @if (c.industry) { <span class="activity" [title]="sentence(c.industry)">{{ sentence(c.industry) }}</span> }
                        @else { <span class="muted small">—</span> }
                      </td>
                      <td>
                        @if (c.account_band) { <span class="badge {{ bandCls(c.account_band) }}">{{ c.account_band }}</span> }
                        @else { <span class="muted small">—</span> }
                      </td>
                      <td><span class="badge {{ stageCls(c.sales_stage) }}"><span class="dot" aria-hidden="true"></span>{{ stageName(c.sales_stage) }}</span></td>
                      <td><span class="badge {{ techCls(c.tech_category) }}">{{ techLabel(c.tech_category) }}</span></td>
                      <td class="num">
                        {{ c.employee_count !== null ? (c.employee_count | number) : '—' }}
                        @if (c.annual_revenue) { <div class="cell-sub" [title]="'Facturación: ' + c.annual_revenue">{{ c.annual_revenue }}</div> }
                      </td>
                      <td class="num">
                        @if (c.signals_checked_at) { <b class="fg-tone tabular {{ scoreCls(c.signal_score) }}">{{ c.signal_score }}</b> }
                        @else { <span class="muted small">—</span> }
                      </td>
                      <td>
                        @if (c.contact_count) {
                          <div class="row xs nowrap">
                            <span class="badge tone-neutral" [title]="c.contact_count + ' contacto(s) guardado(s)'"><app-icon name="user" [size]="11" />{{ c.contact_count }}</span>
                            @if (dmCount(c); as dm) {
                              <span class="badge tone-pos" [title]="dm + ' con poder de decisión'"><app-icon name="star" [size]="11" />{{ dm }} {{ dm === 1 ? 'decisor' : 'decisores' }}</span>
                            }
                          </div>
                        } @else { <span class="muted small">Sin contactos</span> }
                      </td>
                      <td><span class="badge {{ statusCls(c.status) }}">{{ statusLabel(c.status) }}</span></td>
                      <td (click)="$event.stopPropagation()">
                        <a class="btn sm co-link" [routerLink]="['/companies', c.id]" [queryParams]="{ tab: 'seguimiento' }"
                          [attr.aria-label]="'Seguimiento de ' + c.name" title="Abrir el seguimiento comercial de la cuenta">
                          <app-icon name="task" [size]="13" /> Seguimiento
                        </a>
                      </td>
                    </tr>
                  } @empty {
                    <tr class="static">
                      <td colspan="11"><div class="empty-hint">Ninguna empresa coincide con la búsqueda o la banda elegida.</div></td>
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
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);

  avatar = avatarClass;
  bandCls = bandClass;
  stageCls = stageClass;
  stageName = stageLabel;
  techCls = techClass;
  statusCls = companyStatusClass;
  scoreCls = scoreClass;
  sentence = sentenceCase;

  companies: CompanyRow[] = [];
  loading = true;
  marking = false;
  loadError: string | null = null;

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

  get filtered(): CompanyRow[] {
    const q = this.query.trim().toLowerCase();
    return this.companies.filter((c) => {
      if (this.bandFilter && c.account_band !== this.bandFilter) return false;
      if (!q) return true;
      return [c.name, c.domain, c.industry].filter(Boolean).some((v) => v!.toLowerCase().includes(q));
    });
  }

  get topBand(): number {
    return this.companies.filter((c) => c.account_band === 'A+' || c.account_band === 'A').length;
  }

  get withDecisionMakers(): number {
    return this.companies.filter((c) => this.dmCount(c) > 0).length;
  }

  get withoutContacts(): number {
    return this.companies.filter((c) => !c.contact_count).length;
  }

  /** Decisores de la cuenta (campo aditivo del API; 0 si el backend aún no lo manda). */
  dmCount(c: CompanyRow): number {
    return c.decision_maker_count ?? 0;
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
    return 'Define tu filtro de interés y ejecuta el pipeline: el agente descubre, investiga y califica las empresas por ti.';
  }

  get emptyCta(): string {
    return this.contactFilter === 'all' ? 'Definir filtro y ejecutar pipeline' : this.contactFilter === 'pending' ? 'Ver ya contactadas' : 'Ver pendientes';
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

  /** Marca (o devuelve a pendientes) todas las cuentas seleccionadas; el aviso ofrece deshacerlo. */
  bulkContacted(contacted: boolean): void {
    const ids = [...this.selected];
    if (!ids.length || this.marking) return;
    this.marking = true;
    const req = contacted
      ? this.api.markManyContacted(ids)
      : this.api.unmarkManyContacted(ids);
    req.subscribe({
      next: (r) => {
        this.marking = false;
        this.clearSelection();
        this.loadCompanies(true);
        this.live.refresh(true);
        this.toast.success(r.message, {
          action: { label: 'Deshacer', run: () => this.undoContacted(ids, contacted) },
        });
      },
      error: (e) => {
        this.marking = false;
        this.toast.error(apiError(e));
      },
    });
  }

  /** Inversa de marcar/devolver: aplica la operación contraria a las mismas cuentas. */
  private undoContacted(ids: string[], wasContacted: boolean): void {
    const req = wasContacted ? this.api.unmarkManyContacted(ids) : this.api.markManyContacted(ids);
    req.subscribe({
      next: () => {
        this.loadCompanies(true);
        this.live.refresh(true);
        this.toast.info(wasContacted ? 'Cuentas devueltas a pendientes.' : 'Cuentas marcadas de nuevo como contactadas.');
      },
      error: (e) => this.toast.error(apiError(e)),
    });
  }

  contactedTitle(c: TargetCompany): string {
    const when = fmtDate(c.contacted_at);
    const channel = c.contact_channel ? ` · ${c.contact_channel}` : '';
    const note = c.contact_note ? ` · ${c.contact_note}` : '';
    return `Contactada el ${when}${channel}${note}`;
  }

  loadCompanies(quiet = false): void {
    if (!quiet) this.loading = true;
    this.loadError = null;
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
        this.loadError = apiError(e);
        this.loading = false;
        this.toast.error(this.loadError);
      },
    });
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
  statusLabel(st: string): string {
    const m: Record<string, string> = { qualified: 'Calificada', review: 'Revisar', disqualified: 'Descartada' };
    return m[st] || st;
  }
}
