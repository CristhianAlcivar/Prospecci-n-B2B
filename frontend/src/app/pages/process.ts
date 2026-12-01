import { Component, DestroyRef, HostListener, OnDestroy, OnInit, ViewChild, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { switchMap } from 'rxjs';

import { ApiService } from '../core/api.service';
import { Flash } from '../core/flash';
import { LiveCountsService } from '../core/live-counts.service';
import { AccountCard, SalesNextTask, SalesSummary } from '../core/models';
import { fmtMoney, stageLabel } from '../core/sales';
import { stageClass } from '../core/tones';
import {
  CLOSED_STAGE_OPTS,
  OPEN_STAGES,
  QUICK_FILTERS,
  QuickFilter,
  SORT_OPTIONS,
  SortKey,
  filterAccounts,
  funnel,
  isUntouched,
  sortAccounts,
  suggestStart,
} from '../core/sales-board';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { stageMovedMessage } from '../shared/account-sales-panel';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';
import { AccountDrawer } from './process/account-drawer';
import { CardAction, ProcessCard } from './process/process-card';
import { ProcessList } from './process/process-list';

type View = 'tablero' | 'lista';
const VIEW_KEY = 'proceso.vista';
const SORT_KEY = 'proceso.orden';
/** Tarjetas visibles por columna cerrada antes de "Ver todas". */
const LANE_LIMIT = 5;

/** Tablero de CUENTAS por etapa del proceso comercial; cada cuenta se trabaja en un panel lateral. */
@Component({
  selector: 'app-process',
  imports: [FormsModule, KpiCard, StateBlock, ProcessCard, ProcessList, AccountDrawer],
  template: `
    <div class="topbar">
      <div>
        <h1>Proceso comercial</h1>
        <div class="sub">Haz clic en una cuenta para trabajarla aquí mismo. Arrastra la tarjeta a otra etapa (también a Ganada o Perdida, a la derecha) o usa su selector.</div>
      </div>
      <div class="actions">
        <div class="segmented" role="group" aria-label="Vista">
          <button type="button" [class.on]="view === 'tablero'" [attr.aria-pressed]="view === 'tablero'" (click)="setView('tablero')">Tablero</button>
          <button type="button" [class.on]="view === 'lista'" [attr.aria-pressed]="view === 'lista'" (click)="setView('lista')">Lista</button>
        </div>
      </div>
    </div>
    <div class="page">
      @if (summary) {
        <div class="kpi-grid">
          <app-kpi-card label="Cuentas abiertas" [value]="summary.open_accounts" tone="primary" icon="kanban"
            [hint]="summary.won_accounts + ' ganadas · ' + summary.lost_accounts + ' perdidas'" />
          <app-kpi-card label="Monto en pipeline" [value]="money(summary.pipeline_amount)" tone="info" icon="money"
            link="/proyectos" [hint]="summary.open_projects + ' proyectos abiertos'" />
          <app-kpi-card label="Monto ganado" [value]="money(summary.won_amount)" tone="pos" icon="trophy"
            [hint]="summary.active_projects + ' en ejecución'" />
          <app-kpi-card label="Pasos vencidos" [value]="summary.tasks_overdue" icon="alert" link="/seguimiento"
            [tone]="summary.tasks_overdue > 0 ? 'neg' : 'neutral'"
            [hint]="summary.tasks_today + ' para hoy · ' + summary.tasks_week + ' esta semana'" />
          <app-kpi-card label="Actividad (7 días)" [value]="summary.activities_7d" tone="signal" icon="activity"
            hint="llamadas, correos y reuniones" />
        </div>
      }

      <app-state-block [loading]="loading" [error]="loadError" [empty]="!loading && !accounts.length"
        emptyTitle="Aún no hay cuentas" emptyText="Cuando califiques empresas aparecerán aquí, en la etapa Descubrimiento.">
        <div class="stack md">
          @if (starter; as s) {
            <div class="guide" role="note">
              <div class="min-0 grow">
                <b>Empieza aquí:</b> aún no hay seguimiento. Abre <b class="break">{{ s.name }}</b>, cuenta en una frase qué hablaste
                y deja el próximo paso; el tablero se ordenará solo por urgencia.
              </div>
              <div class="row sm">
                <button type="button" class="btn primary sm" (click)="openAccount(s, 'actividad')">Registrar primera actividad</button>
                <button type="button" class="btn sm" (click)="openAccount(s, 'paso')">Añadir próximo paso</button>
              </div>
            </div>
          }

          <!-- ============ EMBUDO ============ -->
          <div class="funnel-wrap">
            <div class="funnel" role="group" aria-label="Embudo por etapa (clic para filtrar)">
              @for (f of funnelSteps; track f.key) {
                <button type="button" class="fstep {{ stageCls(f.key) }}" [class.on]="stage === f.key" [class.over]="overStage === f.key" [attr.aria-pressed]="stage === f.key"
                  [attr.aria-label]="f.label + ': ' + f.count + ' cuentas' + (f.amount ? ', ' + money(f.amount) : '') + '. Filtrar por esta etapa'"
                  (click)="toggleStage(f.key)" (dragover)="allowDrop($event, f.key)" (dragleave)="overStage = null" (drop)="drop($event, f.key)">
                  <span class="fl"><span class="dot" aria-hidden="true"></span><span class="truncate">{{ f.label }}</span></span>
                  <span class="fn"><b>{{ f.count }}</b>@if (f.amount > 0) {<span class="fa">{{ money(f.amount) }}</span>}</span>
                  <span class="meter"><i [style.width.%]="f.pct"></i></span>
                </button>
              }
            </div>
          </div>

          <!-- ============ FILTROS ============ -->
          <div class="toolbar flush">
            <input class="input search" type="search" placeholder="Buscar cuenta o industria…"
              aria-label="Buscar cuenta" [(ngModel)]="search" />
            <div class="chips" role="group" aria-label="Filtros rápidos">
              @for (q of quickFilters; track q.key) {
                <button type="button" class="chip" [class.on]="quick.includes(q.key)" [attr.aria-pressed]="quick.includes(q.key)"
                  (click)="toggleQuick(q.key)">{{ q.label }} <b>{{ quickCount(q.key) }}</b></button>
              }
            </div>
            <label class="sort">
              <span class="filter-label">Orden</span>
              <select class="select sm" aria-label="Ordenar tarjetas" [ngModel]="sort" (ngModelChange)="setSort($event)">
                @for (o of sortOptions; track o.key) { <option [value]="o.key">{{ o.label }}</option> }
              </select>
            </label>
            <span class="count">
              {{ visible.length }} de {{ accounts.length }} cuentas
              @if (filtering) { · <button type="button" class="linklike" (click)="clearFilters()">Quitar filtros</button> }
            </span>
          </div>
          @if (stage) {
            <div class="alert info sm"><div>Mostrando solo <b>{{ label(stage) }}</b>.</div>
              <button type="button" class="btn ghost sm" (click)="stage = null">Ver todas las etapas</button></div>
          }

          @if (view === 'tablero') {
            <!-- ============ TABLERO ============ -->
            <div class="board-wrap">
              <div class="board">
                @for (s of openStages; track s.key) {
                  <section class="col {{ stageCls(s.key) }}" [class.over]="overStage === s.key" [class.dim]="stage && stage !== s.key"
                    [class.empty]="!group(s.key).length"
                    [attr.aria-label]="s.label" (dragover)="allowDrop($event, s.key)" (dragleave)="leave($event, s.key)" (drop)="drop($event, s.key)">
                    <header class="chd">
                      <span class="dot" aria-hidden="true"></span>
                      <span class="cl">{{ s.label }}</span>
                      <span class="cnt">{{ group(s.key).length }}</span>
                    </header>
                    @if (amount(s.key) > 0) { <div class="camt">{{ money(amount(s.key)) }}</div> }
                    <div class="clist">
                      @for (c of group(s.key); track c.company_id) {
                        <app-process-card [c]="c" [busy]="completing === c.company_id" draggable="true"
                          [class.dragging]="dragId === c.company_id" [class.active]="openId === c.company_id" [class.flash]="flash.has(c.company_id)"
                          (dragstart)="dragStart($event, c)" (dragend)="dragEnd()"
                          (open)="openAccount(c)" (act)="openAccount(c, $event)" (complete)="completeNext(c)" (stagePick)="pick($event, c)" />
                      } @empty {
                        <div class="cempty">{{ filtering ? 'Ninguna con estos filtros' : 'Sin cuentas' }}</div>
                      }
                    </div>
                  </section>
                }
                <div class="lane">
                  @for (s of closedStages; track s.key) {
                    <section class="col closed {{ stageCls(s.key) }}"
                      [class.over]="overStage === s.key" [class.dim]="stage && stage !== s.key" [attr.aria-label]="s.label"
                      (dragover)="allowDrop($event, s.key)" (dragleave)="leave($event, s.key)" (drop)="drop($event, s.key)">
                      <header class="chd">
                        <span class="dot" aria-hidden="true"></span>
                        <span class="cl">{{ s.label }}</span>
                        <span class="cnt">{{ group(s.key).length }}</span>
                      </header>
                      @if (amount(s.key) > 0) { <div class="camt">{{ money(amount(s.key)) }}</div> }
                      <div class="clist">
                        @for (c of laneItems(s.key); track c.company_id) {
                          <app-process-card [c]="c" [mini]="true" draggable="true" [class.dragging]="dragId === c.company_id" [class.flash]="flash.has(c.company_id)"
                            [class.active]="openId === c.company_id" (dragstart)="dragStart($event, c)" (dragend)="dragEnd()"
                            (open)="openAccount(c)" (stagePick)="pick($event, c)" />
                        } @empty {
                          <div class="cempty">{{ dragId ? 'Suelta aquí' : 'Arrastra aquí' }}</div>
                        }
                        @if (group(s.key).length > laneItems(s.key).length) {
                          <button type="button" class="btn ghost sm" (click)="stage = s.key">Ver las {{ group(s.key).length }}</button>
                        }
                      </div>
                    </section>
                  }
                </div>
              </div>
            </div>
          } @else {
            <app-process-list [rows]="visible" [busyId]="completing" [activeId]="openId" [flash]="flash"
              (open)="openAccount($event)" (act)="openAccount($event.c, $event.a)" (complete)="completeNext($event)"
              (stagePick)="pick($event.ev, $event.c)" />
          }
        </div>
      </app-state-block>
    </div>

    @if (openId) {
      <app-account-drawer [companyId]="openId" [card]="byId(openId)" [focusRequest]="focusReq"
        (close)="closeAccount()" (accountChange)="fromPanel($event)" />
    }

    @if (lostFor; as c) {
      <div class="modal-scrim" (click)="cancelLost()"></div>
      <div class="modal" role="dialog" aria-modal="true" aria-label="Motivo de pérdida">
        <div class="mhd"><h3 class="break">Marcar "{{ c.name }}" como perdida</h3></div>
        <div class="mbd">
          <div class="field">
            <label for="lost-r">¿Por qué se perdió? <span class="req">*</span></label>
            <input id="lost-r" class="input" placeholder="Ej: eligieron a la competencia, sin presupuesto…"
              [(ngModel)]="lostReason" (keyup.enter)="confirmLost()" />
          </div>
        </div>
        <div class="mft">
          <button class="btn ghost" (click)="cancelLost()">Cancelar</button>
          <button class="btn danger" (click)="confirmLost()" [disabled]="!lostReason.trim()">Marcar como perdida</button>
        </div>
      </div>
    }
  `,
  styles: [
    `
      /* móvil: KPIs en dos columnas y más bajos, para que el tablero asome en la primera pantalla */
      @media (max-width: 640px) {
        .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
        .kpi-grid > :last-child:nth-child(odd) { grid-column: 1 / -1; }
        :host ::ng-deep .kpi-grid .kpi { padding: 10px 12px 12px; }
        :host ::ng-deep .kpi-grid .kpi .value { font-size: var(--fs-xl); margin-top: 4px; }
        :host ::ng-deep .kpi-grid .kpi .delta { margin-top: 4px; font-size: var(--fs-xs); }
      }
      .guide { display: flex; gap: var(--sp-3) var(--sp-4); align-items: center; flex-wrap: wrap; padding: 12px 16px;
        border-radius: var(--radius); border: 1px solid var(--primary-border); background: var(--primary-soft);
        color: var(--primary-700); font-size: var(--fs-sm); }

      /* ---- embudo ---- */
      .funnel-wrap { container-type: inline-size; }
      .funnel { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 6px; }
      .fstep { all: unset; box-sizing: border-box; cursor: pointer; display: flex; flex-direction: column; gap: 4px; min-width: 0;
        padding: 8px 10px 9px; border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface);
        transition: border-color var(--dur-fast) var(--ease), background var(--dur-fast) var(--ease), transform var(--dur-fast) var(--ease); }
      .fstep:hover { transform: translateY(-1px); border-color: var(--tone-solid); }
      .fstep:focus-visible { box-shadow: 0 0 0 3px var(--focus); }
      .fstep.on { border-color: var(--tone-solid); background: var(--tone-bg); box-shadow: inset 0 0 0 1px var(--tone-solid); }
      .fstep.on .fl { color: var(--tone); }
      .fstep.over { border-color: var(--primary); background: var(--primary-soft); }
      .fl { display: flex; align-items: center; gap: 6px; min-width: 0; font-size: var(--fs-xs); font-weight: 500; color: var(--text-2); }
      .fn { display: flex; align-items: baseline; gap: 6px; min-width: 0; }
      .fn b { font: 700 var(--fs-xl)/1.1 var(--font-display); font-variant-numeric: tabular-nums; }
      .fa { font-size: var(--fs-xs); color: var(--text-2); font-variant-numeric: tabular-nums; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .fstep .meter { height: 4px; }
      @container (max-width: 760px) {
        .funnel { grid-template-columns: repeat(4, minmax(0, 1fr)); }
      }

      .sort { display: inline-flex; align-items: center; gap: 8px; }
      .sort .select { width: auto; }

      /* ---- tablero: columnas con ancho cómodo; si no caben, el tablero se desplaza en horizontal (no la página) ---- */
      .board-wrap { container-type: inline-size; overflow-x: auto; margin: 0 -4px; padding: 0 4px 6px;
        scrollbar-width: thin; scroll-snap-type: x proximity; }
      .board { display: flex; gap: 10px; align-items: flex-start; }
      /* columna: fondo suave, barra superior del color de la etapa y cabecera limpia; las tarjetas mandan */
      .col { position: relative; flex: 1 1 220px; min-width: 0; background: var(--surface-2); border: 1px solid var(--border);
        border-radius: var(--radius-lg); scroll-snap-align: start;
        transition: border-color var(--dur-fast), background var(--dur-fast), opacity var(--dur-fast), flex-basis var(--dur-fast); }
      .col::before { content: ''; position: absolute; inset: -1px -1px auto; height: 3px; border-radius: var(--radius-lg) var(--radius-lg) 0 0;
        background: var(--tone-solid, var(--border-strong)); }
      /* etapas vacías: carril vertical estrecho (sigue aceptando tarjetas), para dejar el sitio a las que tienen cuentas */
      .col.empty { flex: 0 0 46px; align-self: stretch; min-width: 46px; min-height: 220px; display: flex; flex-direction: column; }
      .col.empty .chd { writing-mode: vertical-rl; padding: 12px 0 10px; align-self: center; gap: 8px; }
      .col.empty .cl { overflow: visible; color: var(--text-2); font-weight: 500; }
      .col.empty .cnt { writing-mode: horizontal-tb; color: var(--muted-2); }
      .col.empty .clist { flex: 1; padding: 0 6px 6px; min-height: 0; }
      .col.empty .cempty { flex: 1; padding: 0; font-size: 0; border-color: transparent; }
      .col.empty:hover { border-color: var(--border-strong); }
      .col.empty.over .cempty { border-color: var(--primary); }
      .col.dim { opacity: 0.55; }
      .col.over { border-color: var(--primary); background: var(--primary-soft); opacity: 1; }
      .chd { padding: 12px 12px 6px; display: flex; align-items: center; gap: 7px; }
      .chd .dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; background: var(--tone-solid, var(--muted)); }
      .cl { font-family: var(--font-display); font-weight: 600; font-size: var(--fs-sm); color: var(--text); flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .cnt { flex-shrink: 0; min-width: 22px; height: 20px; padding: 0 7px; border-radius: var(--radius-pill); display: grid; place-items: center;
        font-family: var(--font-display); font-size: var(--fs-xs); font-weight: 600; font-variant-numeric: tabular-nums; color: var(--text-2);
        background: var(--surface); border: 1px solid var(--border); }
      .camt { padding: 0 12px; margin-top: -2px; font-family: var(--font-display); font-size: var(--fs-xs); font-weight: 500; color: var(--text-2); font-variant-numeric: tabular-nums; }
      .clist { padding: 6px 8px 8px; display: flex; flex-direction: column; gap: 8px; min-height: 52px; }
      .cempty { color: var(--muted-2); font-size: var(--fs-xs); text-align: center; padding: 14px 6px; border: 1.5px dashed var(--border);
        border-radius: var(--radius-md); transition: border-color var(--dur-fast), color var(--dur-fast); }
      .col.over .cempty { border-color: var(--primary); color: var(--primary); }
      .lane { display: flex; flex-direction: column; gap: 10px; flex: 0 0 168px; min-width: 0; }
      .board > .col:not(.empty) { min-width: 220px; }
      .col.closed { flex: none; background: var(--tone-bg); border-color: var(--tone-border, var(--border)); }
      .col.closed .cl { color: var(--tone); }
      .col.closed .cnt { color: var(--tone); border-color: var(--tone-border, var(--border)); }
      .col.closed.over { border-color: var(--primary); background: var(--primary-soft); }
      .col.closed .clist { padding: 4px 6px 6px; gap: 6px; min-height: 44px; }
      .col.closed .cempty { border-color: var(--tone-border, var(--border)); color: var(--tone); opacity: 0.8; }

      /* móvil: una columna apilada; las vacías se quedan en su cabecera */
      @container (max-width: 600px) {
        .board { flex-direction: column; align-items: stretch; min-width: 0; }
        .col, .col.empty, .lane { flex: none; }
        .board > .col:not(.empty) { min-width: 0; }
        .col.empty { min-height: 0; display: block; }
        .col.empty .chd { writing-mode: horizontal-tb; padding: 12px 12px 6px; align-self: auto; }
        .col.empty .clist { padding: 6px 8px 8px; }
        .col.empty .cempty { font-size: var(--fs-xs); border-color: var(--border); }
        .col .cempty { padding: 6px; }
      }
    `,
  ],
})
export class ProcessPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);
  /** Destello de la tarjeta/fila recién cambiada (clave = company_id). */
  flash = new Flash();
  private router = inject(Router);
  private route = inject(ActivatedRoute);
  private destroyRef = inject(DestroyRef);

  @ViewChild(AccountDrawer) drawer?: AccountDrawer;

  openStages = OPEN_STAGES;
  closedStages = CLOSED_STAGE_OPTS;
  quickFilters = QUICK_FILTERS;
  sortOptions = SORT_OPTIONS;

  accounts: AccountCard[] = [];
  summary: SalesSummary | null = null;
  loading = true;
  loadError: string | null = null;

  // filtros y vista
  search = '';
  stage: string | null = null;
  quick: QuickFilter[] = [];
  sort: SortKey = SORT_OPTIONS.find((o) => o.key === this.read(SORT_KEY))?.key ?? 'urgencia';
  view: View = this.read(VIEW_KEY) === 'lista' ? 'lista' : 'tablero';

  // panel lateral
  openId: string | null = null;
  focusReq: { target: CardAction } | null = null;
  completing: string | null = null;

  // arrastre y pérdida
  dragId: string | null = null;
  overStage: string | null = null;
  lostFor: AccountCard | null = null;
  lostReason = '';

  money = (n: number) => fmtMoney(n);
  label = stageLabel;
  stageCls = stageClass;

  ngOnInit(): void {
    this.route.queryParamMap.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((p) => {
      const id = p.get('cuenta');
      if (id !== this.openId) {
        if (!id) this.focusReq = null;
        this.openId = id;
      }
    });
    this.api.salesBoard().subscribe({
      next: (b) => {
        this.accounts = b.accounts;
        this.loading = false;
      },
      error: (e) => {
        this.loadError = apiError(e);
        this.loading = false;
      },
    });
    this.loadSummary();
  }

  ngOnDestroy(): void {
    this.flash.clear();
  }

  private loadSummary(): void {
    this.api.salesSummary().subscribe({ next: (s) => (this.summary = s), error: () => {} });
  }

  // --- preferencias (localStorage puede no existir o lanzar) ---
  private read(key: string): string | null {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  }
  private write(key: string, v: string): void {
    try {
      localStorage.setItem(key, v);
    } catch {
      /* sin almacenamiento: la preferencia dura la sesión */
    }
  }
  setView(v: View): void {
    this.view = v;
    this.write(VIEW_KEY, v);
  }
  setSort(k: SortKey): void {
    this.sort = k;
    this.write(SORT_KEY, k);
  }

  // --- filtros (memo: la plantilla los consulta muchas veces por ciclo) ---
  private memo: { key: string; acc: AccountCard[]; visible: AccountCard[]; base: AccountCard[] } | null = null;
  private compute() {
    const key = `${this.search}|${this.stage}|${this.quick.join(',')}|${this.sort}`;
    if (this.memo && this.memo.key === key && this.memo.acc === this.accounts) return this.memo;
    const now = Date.now();
    const base = filterAccounts(this.accounts, { search: this.search }, now);
    const visible = sortAccounts(filterAccounts(base, { stage: this.stage, quick: this.quick }, now), this.sort, now);
    this.memo = { key, acc: this.accounts, visible, base };
    return this.memo;
  }
  /** Cuentas que pasan búsqueda, etapa y filtros rápidos, ya ordenadas. */
  get visible(): AccountCard[] {
    return this.compute().visible;
  }
  get filtering(): boolean {
    return !!(this.search.trim() || this.stage || this.quick.length);
  }
  /** El embudo refleja búsqueda y filtros rápidos, pero no el filtro de etapa (para poder cambiarlo). */
  get funnelSteps() {
    const m = this.compute();
    const k = 'f:' + m.key;
    if (this.fMemo?.k !== k || this.fMemo.acc !== this.accounts) {
      this.fMemo = { k, acc: this.accounts, v: funnel(filterAccounts(m.base, { quick: this.quick })) };
    }
    return this.fMemo.v;
  }
  private fMemo: { k: string; acc: AccountCard[]; v: ReturnType<typeof funnel> } | null = null;
  /** Cuántas cuentas daría cada chip por sí solo (con la búsqueda y la etapa actuales). */
  quickCount(q: QuickFilter): number {
    return filterAccounts(this.compute().base, { stage: this.stage, quick: [q] }).length;
  }
  group(stage: string): AccountCard[] {
    return this.visible.filter((a) => a.sales_stage === stage);
  }
  laneItems(stage: string): AccountCard[] {
    const g = this.group(stage);
    return this.stage === stage ? g : g.slice(0, LANE_LIMIT);
  }
  amount(stage: string): number {
    return this.group(stage).reduce((n, a) => n + (a.pipeline_amount || 0), 0);
  }
  toggleStage(key: string): void {
    this.stage = this.stage === key ? null : key;
  }
  toggleQuick(q: QuickFilter): void {
    this.quick = this.quick.includes(q) ? this.quick.filter((x) => x !== q) : [...this.quick, q];
  }
  clearFilters(): void {
    this.search = '';
    this.stage = null;
    this.quick = [];
  }
  /** Cuenta sugerida para empezar cuando todavía no hay ningún seguimiento. */
  get starter(): AccountCard | null {
    return isUntouched(this.accounts) ? suggestStart(this.accounts) : null;
  }
  byId(id: string): AccountCard | null {
    return this.accounts.find((a) => a.company_id === id) ?? null;
  }

  // --- panel lateral (la URL manda: ?cuenta=<id>) ---
  openAccount(c: AccountCard, action?: CardAction): void {
    this.focusReq = action ? { target: action } : null;
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { cuenta: c.company_id },
      queryParamsHandling: 'merge',
      replaceUrl: !!this.openId,
    });
  }
  closeAccount(): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { cuenta: null },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }
  @HostListener('document:keydown.escape')
  onEscape(): void {
    if (this.lostFor) this.cancelLost();
    else if (this.openId) this.closeAccount();
  }
  /** El panel volvió a cargar la cuenta: repinta su tarjeta y los KPIs si algo cambió. */
  fromPanel(card: AccountCard): void {
    const cur = this.byId(card.company_id);
    if (cur && JSON.stringify(cur) === JSON.stringify(card)) return;
    if (cur) this.replace(card);
    else this.accounts = [...this.accounts, card];
    this.flash.mark(card.company_id);
    this.loadSummary();
  }

  // --- completar el próximo paso desde la tarjeta ---
  completeNext(c: AccountCard): void {
    const t = c.next_task;
    if (!t || this.completing) return;
    this.completing = c.company_id;
    this.api
      .updateTask(t.id, { status: 'hecha' })
      .pipe(switchMap(() => this.api.companySales(c.company_id)))
      .subscribe({
        next: (d) => {
          this.completing = null;
          this.afterTaskChange(d.account);
          // Volver a pendiente deja el paso exactamente como estaba.
          this.toast.success(`Paso completado: ${t.title}`, {
            action: { label: 'Deshacer', run: () => this.reopen(c, t) },
          });
        },
        error: (e) => {
          this.completing = null;
          this.toast.error(`No se pudo completar "${t.title}" en ${c.name}: ${apiError(e)}`);
        },
      });
  }
  private reopen(c: AccountCard, t: SalesNextTask): void {
    this.api
      .updateTask(t.id, { status: 'pendiente' })
      .pipe(switchMap(() => this.api.companySales(c.company_id)))
      .subscribe({
        next: (d) => {
          this.afterTaskChange(d.account);
          this.toast.info(`Paso vuelto a pendiente: ${t.title}`);
        },
        error: (e) => this.toast.error(`No se pudo deshacer: ${apiError(e)}`),
      });
  }
  private afterTaskChange(card: AccountCard): void {
    this.replace(card);
    this.flash.mark(card.company_id);
    this.loadSummary();
    this.live.refresh(true);
    if (this.openId === card.company_id) this.drawer?.refresh();
  }

  // --- arrastrar y soltar (HTML5 nativo) ---
  dragStart(ev: DragEvent, c: AccountCard): void {
    this.dragId = c.company_id;
    ev.dataTransfer?.setData('text/plain', c.company_id);
    if (ev.dataTransfer) ev.dataTransfer.effectAllowed = 'move';
  }
  dragEnd(): void {
    this.dragId = null;
    this.overStage = null;
  }
  allowDrop(ev: DragEvent, stage: string): void {
    if (!this.dragId) return;
    ev.preventDefault();
    this.overStage = stage;
  }
  /** Solo se apaga al salir de la columna, no al pasar por encima de sus tarjetas. */
  leave(ev: DragEvent, stage: string): void {
    const to = ev.relatedTarget as Node | null;
    if (to && (ev.currentTarget as HTMLElement).contains(to)) return;
    if (this.overStage === stage) this.overStage = null;
  }
  drop(ev: DragEvent, stage: string): void {
    ev.preventDefault();
    const id = this.dragId ?? ev.dataTransfer?.getData('text/plain');
    this.dragId = null;
    this.overStage = null;
    const c = this.accounts.find((a) => a.company_id === id);
    if (c) this.move(c, stage);
  }

  /** Selector de la tarjeta/fila; para "Perdida" el select vuelve a su valor hasta confirmar el motivo. */
  pick(ev: Event, c: AccountCard): void {
    const el = ev.target as HTMLSelectElement;
    const stage = el.value;
    if (stage === 'perdida') el.value = c.sales_stage;
    this.move(c, stage);
  }

  // --- mover de etapa (optimista, con reversión) ---
  move(c: AccountCard, stage: string): void {
    if (stage === c.sales_stage) return;
    if (stage === 'perdida') {
      this.lostReason = '';
      this.lostFor = c;
      setTimeout(() => document.getElementById('lost-r')?.focus());
      return;
    }
    this.apply(c, stage, '');
  }
  cancelLost(): void {
    this.lostFor = null;
  }
  confirmLost(): void {
    const c = this.lostFor;
    if (!c || !this.lostReason.trim()) return;
    this.lostFor = null;
    this.apply(c, 'perdida', this.lostReason.trim());
  }

  /**
   * Sin "Deshacer" a propósito: la inversa (mover de vuelta) no restaura el
   * estado previo completo — deja otro `cambio_etapa` en el historial, reinicia
   * los días en la etapa y no quita la marca de contactada que pone Contacto+.
   */
  private apply(c: AccountCard, stage: string, lostReason: string): void {
    const prev = { ...c };
    this.replace({ ...c, sales_stage: stage, days_in_stage: 0, lost_reason: lostReason });
    this.api.setCompanyStage(c.company_id, { stage, lost_reason: lostReason }).subscribe({
      next: (card) => {
        this.replace(card);
        this.flash.mark(card.company_id);
        this.toast.success(stageMovedMessage(stage, !prev.contacted_at && !!card.contacted_at, c.name));
        this.loadSummary();
        this.live.refresh(true); // contactada = sale de Prioridades
        if (this.openId === c.company_id) this.drawer?.refresh();
      },
      error: (e) => {
        this.replace(prev);
        this.toast.error(`No se pudo mover "${c.name}" a ${stageLabel(stage)}: ${apiError(e)}. La tarjeta vuelve a ${stageLabel(prev.sales_stage)}.`);
      },
    });
  }
  private replace(card: AccountCard): void {
    this.accounts = this.accounts.map((a) => (a.company_id === card.company_id ? card : a));
  }
}
