import { Component, DestroyRef, OnDestroy, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Subject, catchError, debounceTime, of, switchMap } from 'rxjs';

import { ApiService } from '../core/api.service';
import { DeferredDeletes } from '../core/deferred-delete';
import { Flash } from '../core/flash';
import { SalesProject, TargetCompany } from '../core/models';
import { PROJECT_STATUSES, fmtDay, fmtMoney, projectBadge, projectStatusLabel } from '../core/sales';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';

const OPEN = ['oportunidad', 'propuesta', 'negociacion'];
const WON = ['ganado', 'en_ejecucion', 'entregado'];

/** Proyectos de todas las cuentas: totales, filtros, cambio de estado en línea, alta y edición. */
@Component({
  selector: 'app-projects',
  imports: [FormsModule, RouterLink, StateBlock, KpiCard, Icon],
  styles: [
    `
      td.num { font-family: var(--font-display); font-variant-numeric: tabular-nums; }
      td b { font-weight: 600; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Proyectos</h1>
        <div class="sub">Las oportunidades y proyectos de todas tus cuentas, con su monto y estado.</div>
      </div>
      <div class="actions">
        <button class="btn primary" (click)="openForm(null)">+ Nuevo proyecto</button>
      </div>
    </div>
    <div class="page">
      <div class="kpi-grid">
        <app-kpi-card label="En pipeline" [value]="money(pipeline)" tone="info" icon="money"
          hint="oportunidad, propuesta y negociación" />
        <app-kpi-card label="Ganado" [value]="money(won)" tone="pos" icon="trophy" hint="ganado, en ejecución y entregado" />
        <app-kpi-card label="Proyectos" [value]="filtered.length" tone="primary" icon="folder" hint="con los filtros actuales" />
      </div>

      @if (formOpen) {
        <div class="card">
          <div class="hd"><h3>{{ editId ? 'Editar proyecto' : 'Nuevo proyecto' }}</h3></div>
          <div class="bd">
            <div class="form-grid">
              @if (!editId) {
                <div class="field">
                  <label for="pj-q">Buscar cuenta</label>
                  <input id="pj-q" class="input" type="search" placeholder="Nombre o dominio…"
                    [ngModel]="companyQuery" (ngModelChange)="searchCompanies($event)" />
                </div>
                <div class="field">
                  <label for="pj-co">Cuenta <span class="req">*</span></label>
                  <select id="pj-co" class="select" [(ngModel)]="form.companyId">
                    <option value="">{{ companiesLoading ? 'Buscando…' : companies.length ? 'Elige la cuenta…' : 'Sin coincidencias' }}</option>
                    @for (c of companies; track c.id) { <option [value]="c.id">{{ c.name }}{{ c.domain ? ' · ' + c.domain : '' }}{{ c.is_client ? ' · cliente' : '' }}</option> }
                  </select>
                  @if (companies.length >= companyLimit) {
                    <div class="muted small">Se muestran las {{ companyLimit }} primeras; escribe para afinar.</div>
                  }
                </div>
              }
              <div class="field span-all">
                <label for="pj-name">Nombre <span class="req">*</span></label>
                <input id="pj-name" class="input" placeholder="Ej: Migración contact center a Genesys Cloud" [(ngModel)]="form.name" />
              </div>
              <div class="field">
                <label for="pj-st">Estado</label>
                <select id="pj-st" class="select" [(ngModel)]="form.status">
                  @for (s of statuses; track s.key) { <option [value]="s.key">{{ s.label }}</option> }
                </select>
              </div>
              <div class="field">
                <label for="pj-amt">Monto (USD)</label>
                <input id="pj-amt" class="input" type="number" min="0" step="any" [(ngModel)]="form.amount" />
              </div>
              <div class="field">
                <label for="pj-close">Cierre estimado</label>
                <input id="pj-close" class="input" type="date" [(ngModel)]="form.close" />
              </div>
              <div class="field">
                <label for="pj-prob">Probabilidad (%)</label>
                <input id="pj-prob" class="input" type="number" min="0" max="100" step="5"
                  [placeholder]="'Según estado: ' + defaultProb(form.status) + ' %'" [(ngModel)]="form.probability" />
                <div class="muted small">Pondera el monto en el forecast. Vacío = la del estado.</div>
              </div>
              <div class="field">
                <label for="pj-owner">Responsable</label>
                <input id="pj-owner" class="input" list="pj-owners" placeholder="Tú, si lo dejas vacío" [(ngModel)]="form.owner" />
                <datalist id="pj-owners">
                  @for (o of owners; track o) { <option [value]="o"></option> }
                </datalist>
              </div>
            </div>
          </div>
          <div class="ft">
            <div class="spacer"></div>
            <button class="btn ghost" (click)="formOpen = false">Cancelar</button>
            <button class="btn primary" (click)="save()" [disabled]="saving || !form.name.trim() || (!editId && !form.companyId)">
              {{ saving ? 'Guardando…' : editId ? 'Guardar cambios' : 'Crear proyecto' }}
            </button>
          </div>
        </div>
      }

      <div class="row sm">
        <input class="input" style="max-width: 320px" type="search" placeholder="Buscar proyecto o cuenta…"
          aria-label="Buscar proyecto" [(ngModel)]="search" />
        <select class="select" style="width: auto" aria-label="Filtrar por estado" [(ngModel)]="statusFilter">
          <option value="">Todos los estados</option>
          @for (s of statuses; track s.key) { <option [value]="s.key">{{ s.label }}</option> }
        </select>
      </div>

      <app-state-block [loading]="loading" [error]="loadError" [empty]="!loading && !filtered.length" [skeleton]="5"
        [emptyTitle]="projects.length ? 'Ningún proyecto coincide' : 'Sin proyectos'"
        [emptyText]="projects.length ? 'Prueba con otro texto o con otro estado.' : 'Crea un proyecto para dar seguimiento a una oportunidad concreta.'"
        [emptyArt]="projects.length ? 'search' : 'folder'" [ctaLabel]="projects.length ? '' : 'Nuevo proyecto'" (cta)="openForm(null)">
        <div class="table-wrap">
          <table class="tbl static">
            <thead>
              <tr><th>Proyecto</th><th>Cuenta</th><th>Responsable</th><th>Estado</th><th class="num">Monto</th><th class="num">Prob.</th><th>Cierre estimado</th><th class="actions"></th></tr>
            </thead>
            <tbody>
              @for (p of filtered; track p.id) {
                <tr class="tone-stripe {{ badge(p.status) }}" [class.flash]="flash.has(p.id)">
                  <td style="min-width: 200px"><b>{{ p.name }}</b></td>
                  <td>
                    <a [routerLink]="['/companies', p.company_id]" [queryParams]="{ tab: 'seguimiento' }">{{ p.company_name }}</a>
                  </td>
                  <td>{{ p.owner || '—' }}</td>
                  <td>
                    <select class="select sm toned {{ badge(p.status) }}" style="width: auto" aria-label="Estado de {{ p.name }}"
                      (change)="setStatus(p, $any($event.target))">
                      @for (s of statuses; track s.key) { <option [value]="s.key" [selected]="s.key === p.status">{{ s.label }}</option> }
                    </select>
                  </td>
                  <td class="num">{{ money(p.amount, p.currency) }}</td>
                  <td class="num" [title]="p.probability === null ? 'Por defecto del estado' : 'Ajustada a mano'">{{ p.win_probability }}%{{ p.probability === null ? '' : '*' }}</td>
                  <td>{{ day(p.expected_close_date) }}</td>
                  <td class="actions">
                    <button type="button" class="btn ghost icon sm" title="Editar" aria-label="Editar proyecto" (click)="openForm(p)"><app-icon name="edit" [size]="15" /></button>
                    <button type="button" class="btn ghost icon sm" title="Borrar" aria-label="Borrar proyecto" (click)="remove(p)"><app-icon name="trash" [size]="15" /></button>
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </app-state-block>
    </div>
  `,
})
export class ProjectsPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private route = inject(ActivatedRoute);
  private deletes = inject(DeferredDeletes);
  private alive = true;
  /** Destello de la fila recién creada o cambiada (clave = id del proyecto). */
  flash = new Flash();

  statuses = PROJECT_STATUSES;
  projects: SalesProject[] = [];
  companies: TargetCompany[] = [];
  companyQuery = '';
  companiesLoading = false;
  readonly companyLimit = 50;
  private companyQuery$ = new Subject<string>();
  private destroyRef = inject(DestroyRef);
  loading = true;
  loadError: string | null = null;
  search = '';
  statusFilter = '';

  formOpen = false;
  editId: string | null = null;
  saving = false;
  form = this.emptyForm();

  money = fmtMoney;
  day = fmtDay;
  badge = projectBadge;
  statusLabel = projectStatusLabel;

  private emptyForm() {
    return {
      companyId: '',
      name: '',
      status: 'oportunidad',
      amount: null as number | null,
      close: '',
      probability: null as number | null,
      owner: '',
    };
  }

  ngOnInit(): void {
    this.load();
    // Búsqueda de cuentas en el servidor: con cientos de cuentas no cabe cargarlas todas.
    this.companyQuery$
      .pipe(
        debounceTime(250),
        switchMap((q) =>
          this.api
            .listCompanies({ search: q.trim(), limit: this.companyLimit })
            .pipe(catchError(() => of([] as TargetCompany[]))),
        ),
        takeUntilDestroyed(this.destroyRef),
      )
      .subscribe((c) => {
        this.companies = c;
        this.companiesLoading = false;
        if (!c.some((x) => x.id === this.form.companyId)) this.form.companyId = '';
      });
    // "Nuevo proyecto" desde Clientes: llega con la cuenta ya elegida.
    const params = this.route.snapshot.queryParamMap;
    const cuenta = params.get('cuenta');
    if (cuenta) {
      this.openForm(null, false);
      this.form.companyId = cuenta;
      this.searchCompanies(params.get('nombre') ?? '');
    }
  }

  ngOnDestroy(): void {
    this.alive = false;
    this.flash.clear();
  }

  searchCompanies(q: string): void {
    this.companyQuery = q;
    this.companiesLoading = true;
    this.companyQuery$.next(q);
  }

  /** `flashId`: proyecto que destella al llegar (creado o restaurado). Lo que espera un borrado sigue oculto. */
  private load(flashId?: string): void {
    this.api.listProjects().subscribe({
      next: (p) => {
        if (!this.alive) return;
        this.projects = p.filter((x) => !this.deletes.isPending('project:' + x.id));
        this.loading = false;
        this.flash.mark(flashId);
      },
      error: (e) => {
        this.loadError = apiError(e);
        this.loading = false;
      },
    });
  }

  /** Filtros en el cliente: la lista completa ya está cargada. */
  get filtered(): SalesProject[] {
    const q = this.search.trim().toLowerCase();
    return this.projects.filter(
      (p) =>
        (!this.statusFilter || p.status === this.statusFilter) &&
        (!q || `${p.name} ${p.company_name}`.toLowerCase().includes(q)),
    );
  }
  /** Responsables ya usados, para sugerirlos en el formulario. */
  get owners(): string[] {
    return [...new Set(this.projects.map((p) => p.owner).filter((o) => !!o))].sort();
  }
  defaultProb(status: string): number {
    return ({ oportunidad: 10, propuesta: 40, negociacion: 70 } as Record<string, number>)[status] ?? (WON.includes(status) ? 100 : 0);
  }
  get pipeline(): number {
    return this.filtered.filter((p) => OPEN.includes(p.status)).reduce((n, p) => n + (p.amount ?? 0), 0);
  }
  get won(): number {
    return this.filtered.filter((p) => WON.includes(p.status)).reduce((n, p) => n + (p.amount ?? 0), 0);
  }

  openForm(p: SalesProject | null, loadCompanies = true): void {
    this.editId = p?.id ?? null;
    this.form = p
      ? {
          companyId: p.company_id,
          name: p.name,
          status: p.status,
          amount: p.amount,
          close: p.expected_close_date ?? '',
          probability: p.probability,
          owner: p.owner,
        }
      : this.emptyForm();
    this.formOpen = true;
    if (!p && loadCompanies) this.searchCompanies('');
  }

  save(): void {
    const f = this.form;
    const body = {
      name: f.name.trim(),
      status: f.status,
      amount: f.amount === null || (f.amount as unknown) === '' ? null : Number(f.amount),
      expected_close_date: f.close || null,
      probability:
        f.probability === null || (f.probability as unknown) === '' ? null : Math.round(Number(f.probability)),
      // Al crear, vacío = el backend asigna al usuario actual.
      ...(f.owner.trim() || this.editId ? { owner: f.owner.trim() || null } : {}),
    };
    this.saving = true;
    const editing = !!this.editId;
    const req = this.editId
      ? this.api.updateProject(this.editId, body)
      : this.api.createProject(f.companyId, body);
    req.subscribe({
      next: (saved) => {
        this.saving = false;
        this.formOpen = false;
        this.toast.success(editing ? `Proyecto "${saved.name}" actualizado` : `Proyecto "${saved.name}" creado`);
        this.load(saved.id);
      },
      error: (e) => {
        this.saving = false;
        this.toast.error(`${editing ? 'No se pudo guardar el proyecto' : 'No se pudo crear el proyecto'}: ${apiError(e)}`);
      },
    });
  }

  /** Si el API falla, el select vuelve al estado guardado: el binding no cambia, así que no lo haría solo. */
  setStatus(p: SalesProject, el: HTMLSelectElement): void {
    const status = el.value;
    if (status === p.status) return;
    this.api.updateProject(p.id, { status }).subscribe({
      next: (u) => {
        this.projects = this.projects.map((x) => (x.id === u.id ? u : x));
        this.flash.mark(u.id);
        // Sin "Deshacer": cerrar/reabrir un proyecto sella o borra su fecha de cierre.
        this.toast.success(`"${p.name}" pasa a ${projectStatusLabel(status)}`);
      },
      error: (e) => {
        this.toast.error(`No se pudo cambiar el estado de "${p.name}": ${apiError(e)}`);
        el.value = p.status;
      },
    });
  }

  /**
   * Borrado con "Deshacer": la fila desaparece ya y el DELETE sale al cerrarse
   * el aviso (o al salir de la página). "Deshacer" lo cancela antes de enviarlo.
   */
  remove(p: SalesProject): void {
    this.projects = this.projects.filter((x) => x.id !== p.id);
    this.deletes.schedule({
      key: 'project:' + p.id,
      message: `Proyecto "${p.name}" eliminado`,
      path: `/sales/projects/${p.id}`,
      commit: () => this.api.deleteProject(p.id),
      restore: () => {
        if (this.alive) this.load(p.id);
      },
    });
  }
}
