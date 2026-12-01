import { Component, ElementRef, EventEmitter, Input, OnDestroy, Output, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { DeferredDeletes } from '../core/deferred-delete';
import { Flash, changedIds } from '../core/flash';
import { LiveCountsService } from '../core/live-counts.service';
import { AccountCard, AccountSales, SalesActivity, SalesProject, SalesTask } from '../core/models';
import {
  ACTIVITY_TYPES,
  OUTCOMES,
  PROJECT_STATUSES,
  SALES_STAGES,
  ago,
  fmtDay,
  fmtMoney,
  fmtShort,
  isoToLocalInput,
  localInputToIso,
  outcomeBadge,
  outcomeLabel,
  projectBadge,
  projectStatusLabel,
  stageLabel,
  typeGlyph,
  typeLabel,
} from '../core/sales';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { activityClass, activityIcon, stageClass } from '../core/tones';
import { Icon } from './icon';
import { StateBlock } from './state-block';

/**
 * Panel de seguimiento de UNA cuenta: etapa, registro de actividad, próximos
 * pasos, línea de tiempo y proyectos. Todo en una sola vista para que el
 * vendedor vea de un vistazo dónde está la cuenta y qué toca hacer.
 */
@Component({
  selector: 'app-account-sales-panel',
  imports: [FormsModule, StateBlock, Icon],
  template: `
    <app-state-block [loading]="loading" [error]="loadError">
      @if (data; as d) {
        <div class="stack">
          <!-- ============ ETAPA ============ -->
          <div class="card" [class.flash]="flash.has('stage')">
            <div class="hd">
              <h3>Etapa del proceso</h3>
              <span class="sub">
                {{ stageLabel(d.account.sales_stage) }} · {{ d.account.days_in_stage }} d en esta etapa
              </span>
            </div>
            <div class="bd">
              <div class="stepper" role="group" aria-label="Etapa de la cuenta">
                @for (s of stages; track s.key; let i = $index) {
                  <button type="button" class="step {{ stageCls(s.key) }}" [class.cur]="s.key === d.account.sales_stage"
                    [class.done]="i < currentIndex(d)" [class.won]="s.key === 'ganada'" [class.lost]="s.key === 'perdida'"
                    [disabled]="stageBusy" [attr.aria-current]="s.key === d.account.sales_stage ? 'step' : null"
                    (click)="pickStage(s.key)">
                    <span class="sdot" aria-hidden="true">
                      @if (s.key === 'ganada') { <app-icon name="trophy" [size]="12" /> }
                      @else if (s.key === 'perdida') { <app-icon name="x" [size]="12" /> }
                      @else if (i < currentIndex(d)) { <app-icon name="check" [size]="12" /> }
                      @else { {{ i + 1 }} }
                    </span>
                    <span class="lbl">{{ s.label }}</span>
                  </button>
                }
              </div>
              @if (lostOpen) {
                <div class="box tint mt-3">
                  <div class="field">
                    <label for="lost-reason">¿Por qué se perdió? <span class="req">*</span></label>
                    <input id="lost-reason" class="input" placeholder="Ej: eligieron a la competencia, sin presupuesto…"
                      [(ngModel)]="lostReason" (keyup.enter)="confirmLost()" />
                  </div>
                  <div class="row sm">
                    <button class="btn danger sm" (click)="confirmLost()" [disabled]="stageBusy || !lostReason.trim()">Marcar como perdida</button>
                    <button class="btn ghost sm" (click)="lostOpen = false">Cancelar</button>
                  </div>
                </div>
              }
              @if (d.account.sales_stage === 'perdida' && d.account.lost_reason) {
                <div class="muted small mt-3">Motivo de pérdida: {{ d.account.lost_reason }}</div>
              }
            </div>
          </div>

          <!-- ============ REGISTRAR ACTIVIDAD ============ -->
          <div class="card">
            <div class="hd">
              <h3>Registrar actividad</h3>
              <span class="sub">Cuéntalo con tus palabras y revisa antes de guardar</span>
            </div>
            <div class="bd">
              <div class="field">
                <label for="quick-text">Cuéntame qué pasó</label>
                <textarea id="quick-text" class="input" rows="2"
                  placeholder="Ej: Llamé a Ana, le interesó, quiere propuesta el viernes"
                  [(ngModel)]="quickText"></textarea>
              </div>
              <div class="row sm">
                <button class="btn ai sm" (click)="interpret()" [disabled]="interpreting || quickText.trim().length < 3">
                  @if (interpreting) { <span class="spinner"></span> Interpretando… }
                  @else { <app-icon name="sparkles" /> Interpretar }
                </button>
                @if (!formOpen) {
                  <button class="btn sm" (click)="openManual()">Registrar manualmente</button>
                }
              </div>

              @if (formOpen) {
                <div class="box tint mt-3" [class.ai]="!!draftSource">
                  @if (draftSource) {
                    <div class="muted small mb-3">
                      Borrador {{ draftSource === 'llm' ? 'generado por IA' : 'sugerido' }}: revísalo y confirma. Nada se guarda hasta que pulses "Guardar".
                    </div>
                  }
                  @if (suggestedStage && suggestedStage !== d.account.sales_stage) {
                    <div class="alert info sm mb-3">
                      <div>Sugerencia: pasar la cuenta a <b>{{ stageLabel(suggestedStage) }}</b>.</div>
                      <button class="btn sm" (click)="applySuggested()" [disabled]="stageBusy">Aplicar</button>
                      <button class="btn ghost sm" (click)="suggestedStage = null">Descartar</button>
                    </div>
                  }
                  <div class="form-grid">
                    <div class="field">
                      <label for="a-type">Tipo</label>
                      <select id="a-type" class="select" [(ngModel)]="form.type">
                        @for (t of types; track t.key) { <option [value]="t.key">{{ t.label }}</option> }
                      </select>
                    </div>
                    <div class="field">
                      <label for="a-out">Resultado</label>
                      <select id="a-out" class="select" [(ngModel)]="form.outcome">
                        <option value="">Sin indicar</option>
                        @for (o of outcomes; track o.key) { <option [value]="o.key">{{ o.label }}</option> }
                      </select>
                    </div>
                    <div class="field">
                      <label for="a-contact">Contacto</label>
                      <input id="a-contact" class="input" placeholder="Con quién hablaste" [(ngModel)]="form.contact" />
                    </div>
                    @if (d.projects.length) {
                      <div class="field">
                        <label for="a-proj">Proyecto</label>
                        <select id="a-proj" class="select" [(ngModel)]="form.projectId">
                          <option value="">Ninguno</option>
                          @for (p of d.projects; track p.id) { <option [value]="p.id">{{ p.name }}</option> }
                        </select>
                      </div>
                    }
                    <div class="field span-all">
                      <label for="a-sum">Resumen <span class="req">*</span></label>
                      <textarea id="a-sum" class="input" rows="2" [(ngModel)]="form.summary"></textarea>
                    </div>
                    <div class="field">
                      <label for="a-next">Próximo paso</label>
                      <input id="a-next" class="input" placeholder="Ej: Enviar propuesta" [(ngModel)]="form.nextTitle" />
                    </div>
                    <div class="field">
                      <label for="a-due">Para cuándo</label>
                      <input id="a-due" class="input" type="datetime-local" [(ngModel)]="form.nextDue" />
                    </div>
                  </div>
                  <div class="row sm mt-3">
                    <button class="btn primary sm" (click)="saveActivity()" [disabled]="saving || !form.summary.trim()">
                      {{ saving ? 'Guardando…' : 'Guardar actividad' }}
                    </button>
                    <button class="btn ghost sm" (click)="cancelForm()">Cancelar</button>
                  </div>
                </div>
              }
            </div>
          </div>

          <div class="with-aside right" [class.stacked]="compact">
            <!-- ============ LÍNEA DE TIEMPO ============ -->
            <div class="card">
              <div class="hd"><h3>Qué se ha hecho</h3><span class="sub">{{ d.activities.length }} registros</span></div>
              <div class="bd">
                @if (!d.activities.length) {
                  <div class="empty-hint">Aún no hay actividad. Registra la primera arriba.</div>
                }
                <div class="atl">
                  @for (a of d.activities; track a.id) {
                    <div class="act-item" [class.sys]="a.type === 'cambio_etapa'" [class.flash]="flash.has('a:' + a.id)">
                      <span class="tone-chip round {{ actCls(a.type) }}" aria-hidden="true"><app-icon [name]="actIcon(a.type)" /></span>
                      <div class="grow">
                        <div class="row sm">
                          <b>{{ typeLabel(a.type) }}</b>
                          @if (a.outcome) { <span class="badge {{ outcomeBadge(a.outcome) }}">{{ outcomeLabel(a.outcome) }}</span> }
                          <span class="muted small">{{ short(a.occurred_at) }}</span>
                        </div>
                        <div class="break">{{ a.summary }}</div>
                        <div class="muted small">
                          @if (a.contact_name) { Con {{ a.contact_name }} · }
                          {{ a.created_by }}
                        </div>
                      </div>
                      <button type="button" class="btn ghost icon sm" title="Borrar" aria-label="Borrar actividad"
                        (click)="removeActivity(a)"><app-icon name="trash" [size]="15" /></button>
                    </div>
                  }
                </div>
              </div>
            </div>

            <!-- ============ PRÓXIMOS PASOS ============ -->
            <div class="card steps-card">
              <div class="hd"><h3>Próximos pasos</h3><span class="sub">{{ pending(d).length }} pendientes</span></div>
              <div class="bd stack md">
                <div class="row sm">
                  <input id="new-task" class="input grow" style="min-width: 180px" placeholder="Nuevo paso (Enter para añadir)" aria-label="Nuevo próximo paso"
                    [(ngModel)]="newTask" (keyup.enter)="addTask()" />
                  <input class="input" style="width: 170px" type="datetime-local" aria-label="Fecha del paso"
                    [(ngModel)]="newTaskDue" />
                  <button class="btn primary sm" (click)="addTask()" [disabled]="!newTask.trim() || addingTask">Añadir</button>
                </div>
                @if (!d.tasks.length) { <div class="empty-hint">Sin pasos pendientes. Define qué toca hacer después.</div> }
                @for (t of d.tasks; track t.id) {
                  <div class="tk" [class.done]="t.status === 'hecha'" [class.late]="t.overdue" [class.flash]="flash.has('t:' + t.id)">
                    <input type="checkbox" [checked]="t.status === 'hecha'" [attr.aria-label]="'Completar: ' + t.title"
                      (change)="toggleTask(t, $any($event.target))" />
                    <div class="grow">
                      <div class="break tt">{{ t.title }}</div>
                      @if (t.status === 'hecha') {
                        <div class="muted small">Hecha {{ short(t.done_at) }}</div>
                      } @else {
                        <input class="input sm tdue" type="datetime-local" aria-label="Fecha del paso"
                          [value]="local(t.due_at)" (change)="reschedule(t, $any($event.target))" />
                        @if (t.overdue) { <span class="badge tone-neg"><app-icon name="alert" [size]="11" />Vencida</span> }
                      }
                    </div>
                    <button type="button" class="btn ghost icon sm" title="Borrar" aria-label="Borrar paso"
                      (click)="removeTask(t)"><app-icon name="trash" [size]="15" /></button>
                  </div>
                }
              </div>
            </div>
          </div>

          <!-- ============ PROYECTOS ============ -->
          <div class="card">
            <div class="hd">
              <h3>Proyectos</h3>
              <span class="sub">{{ d.projects.length }} en esta cuenta</span>
              <span class="spacer"></span>
              @if (!projOpen) { <button class="btn sm" (click)="openProject(null)">+ Nuevo proyecto</button> }
            </div>
            <div class="bd stack md">
              @if (projOpen) {
                <div class="box tint">
                  <div class="form-grid">
                    <div class="field span-all">
                      <label for="p-name">Nombre <span class="req">*</span></label>
                      <input id="p-name" class="input" placeholder="Ej: Migración contact center a Genesys Cloud" [(ngModel)]="pForm.name" />
                    </div>
                    <div class="field">
                      <label for="p-st">Estado</label>
                      <select id="p-st" class="select" [(ngModel)]="pForm.status">
                        @for (s of projectStatuses; track s.key) { <option [value]="s.key">{{ s.label }}</option> }
                      </select>
                    </div>
                    <div class="field">
                      <label for="p-amt">Monto (USD)</label>
                      <input id="p-amt" class="input" type="number" min="0" step="any" [(ngModel)]="pForm.amount" />
                    </div>
                    <div class="field">
                      <label for="p-close">Cierre estimado</label>
                      <input id="p-close" class="input" type="date" [(ngModel)]="pForm.close" />
                    </div>
                  </div>
                  <div class="row sm mt-3">
                    <button class="btn primary sm" (click)="saveProject()" [disabled]="savingProject || !pForm.name.trim()">
                      {{ savingProject ? 'Guardando…' : pEditId ? 'Guardar cambios' : 'Crear proyecto' }}
                    </button>
                    <button class="btn ghost sm" (click)="projOpen = false">Cancelar</button>
                  </div>
                </div>
              }
              @if (!d.projects.length && !projOpen) {
                <div class="empty-hint">Esta cuenta aún no tiene proyectos. Crea uno cuando haya una oportunidad concreta.</div>
              }
              @for (p of d.projects; track p.id) {
                <div class="prj tone-stripe {{ projectBadge(p.status) }}" [class.flash]="flash.has('p:' + p.id)">
                  <div class="grow">
                    <b class="break">{{ p.name }}</b>
                    <div class="muted small">
                      {{ money(p.amount, p.currency) }} · Cierre estimado {{ day(p.expected_close_date) }}
                    </div>
                  </div>
                  <select class="select sm toned {{ projectBadge(p.status) }}" style="width: auto" aria-label="Estado del proyecto"
                    (change)="setProjectStatus(p, $any($event.target))">
                    @for (s of projectStatuses; track s.key) { <option [value]="s.key" [selected]="s.key === p.status">{{ s.label }}</option> }
                  </select>
                  <button type="button" class="btn ghost icon sm" title="Editar" aria-label="Editar proyecto"
                    (click)="openProject(p)"><app-icon name="edit" [size]="15" /></button>
                </div>
              }
            </div>
          </div>
        </div>
      }
    </app-state-block>
  `,
  styles: [
    `
      /* compact: dentro de un panel lateral estrecho, todo en una columna y los pasos antes del historial */
      .with-aside.stacked { grid-template-columns: minmax(0, 1fr); }
      .with-aside.stacked > .steps-card { order: -1; }
      .stepper { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
      /* stepper: cada etapa con su color (stage-* de core/tones.ts); la actual, rellena con su tinta */
      .step { display: inline-flex; align-items: center; gap: 8px; padding: 5px 12px 5px 5px; cursor: pointer;
        border: 1px solid var(--border); border-radius: var(--radius-pill); background: var(--surface);
        color: var(--muted); font: inherit; font-size: var(--fs-sm); transition: border-color var(--dur-fast), background var(--dur-fast); }
      .step:hover:not(:disabled) { border-color: var(--tone-solid); color: var(--text); }
      .step:disabled { cursor: wait; opacity: 0.7; }
      .sdot { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; font-size: var(--fs-xs); font-weight: 600; font-variant-numeric: tabular-nums;
        background: var(--surface); color: var(--tone); box-shadow: inset 0 0 0 1.5px var(--tone-solid); }
      .step.done { color: var(--text-2); }
      .step.done .sdot { background: var(--tone-bg); }
      .step.cur { border-color: var(--tone-solid); background: var(--tone-bg); color: var(--tone); font-weight: 600;
        box-shadow: inset 0 0 0 1px var(--tone-solid); }
      .step.cur .sdot { background: var(--tone); color: var(--surface); box-shadow: none; }
      .atl { display: flex; flex-direction: column; }
      .act-item { display: flex; gap: var(--sp-3); align-items: flex-start; padding: 10px 0; border-bottom: 1px dashed var(--border); }
      .act-item:last-child { border-bottom: 0; }
      .act-item.sys { color: var(--text-2); }
      .tk { display: flex; gap: var(--sp-3); align-items: flex-start; padding: 8px 10px; border: 1px solid var(--border);
        border-radius: var(--radius-md); background: var(--surface); }
      .tk.late { border-color: var(--neg-border); box-shadow: inset 3px 0 0 var(--neg-solid); }
      .tk.done .tt { text-decoration: line-through; color: var(--muted); }
      .tk input[type='checkbox'] { margin-top: 4px; }
      .tdue { width: 180px; margin-top: 4px; margin-right: 6px; }
      .prj { display: flex; gap: var(--sp-3); align-items: center; padding: 8px 10px 8px 13px; border: 1px solid var(--border);
        border-radius: var(--radius-md); background: var(--surface); flex-wrap: wrap; }
    `,
  ],
})
export class AccountSalesPanel implements OnDestroy {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);
  private deletes = inject(DeferredDeletes);
  private alive = true;
  /** Destello de lo recién creado/cambiado: claves 'stage', 'a:<id>', 't:<id>', 'p:<id>'. */
  flash = new Flash();

  private host = inject<ElementRef<HTMLElement>>(ElementRef);

  /** Se dispara cuando la etapa cambia, para que la cabecera del detalle se actualice. */
  @Output() stageChange = new EventEmitter<AccountCard>();
  /**
   * Opcional: la tarjeta de la cuenta tras CADA carga (inicial o refresco por
   * actividad, paso, proyecto o etapa). El tablero la usa para repintarse sin recargar.
   */
  @Output() accountChange = new EventEmitter<AccountCard>();

  /** Opcional: maqueta de una columna (panel lateral). */
  @Input() compact = false;

  /**
   * Opcional: lleva el foco a "registrar actividad" o a "nuevo paso" cuando el
   * panel está listo. Cada objeto nuevo es una petición nueva (aunque repita destino).
   */
  @Input() set focusRequest(r: { target: 'actividad' | 'paso' } | null) {
    this.pendingFocus = r?.target ?? null;
    if (this.data && !this.loading) this.applyFocus();
  }
  private pendingFocus: 'actividad' | 'paso' | null = null;

  @Input({ required: true }) set companyId(id: string) {
    if (id && id !== this._id) {
      this._id = id;
      this.load();
    }
  }
  private _id = '';

  data: AccountSales | null = null;
  loading = true;
  loadError: string | null = null;

  stages = SALES_STAGES;
  types = ACTIVITY_TYPES;
  outcomes = OUTCOMES;
  projectStatuses = PROJECT_STATUSES;

  // etapa
  stageBusy = false;
  lostOpen = false;
  lostReason = '';

  // actividad
  quickText = '';
  interpreting = false;
  formOpen = false;
  saving = false;
  draftSource: string | null = null;
  suggestedStage: string | null = null;
  form = this.emptyForm();

  // tareas
  newTask = '';
  newTaskDue = '';
  addingTask = false;

  // proyectos
  projOpen = false;
  pEditId: string | null = null;
  savingProject = false;
  pForm = this.emptyProject();

  // helpers para la plantilla
  stageLabel = stageLabel;
  typeLabel = typeLabel;
  outcomeLabel = outcomeLabel;
  outcomeBadge = outcomeBadge;
  projectBadge = projectBadge;
  glyph = typeGlyph;
  stageCls = stageClass;
  actCls = activityClass;
  actIcon = activityIcon;
  short = fmtShort;
  local = isoToLocalInput;
  money = fmtMoney;
  day = fmtDay;
  ago = ago;

  private emptyForm() {
    return { type: 'llamada', outcome: '', contact: '', summary: '', projectId: '', nextTitle: '', nextDue: '' };
  }
  private emptyProject() {
    return { name: '', status: 'oportunidad', amount: null as number | null, close: '' };
  }

  currentIndex(d: AccountSales): number {
    return this.stages.findIndex((s) => s.key === d.account.sales_stage);
  }
  pending(d: AccountSales): SalesTask[] {
    return d.tasks.filter((t) => t.status !== 'hecha');
  }

  ngOnDestroy(): void {
    this.alive = false;
    this.flash.clear();
  }

  /**
   * Carga inicial (con spinner) o refresco silencioso tras una acción. En el
   * refresco, lo nuevo o cambiado destella una vez. Lo que espera un borrado
   * diferido sigue oculto aunque el servidor aún lo tenga.
   */
  load(silent = false): void {
    if (!this.alive) return;
    if (!silent) {
      this.loading = true;
      this.loadError = null;
    }
    const id = this._id;
    this.api.companySales(id).subscribe({
      next: (raw) => {
        if (!this.alive || id !== this._id) return;
        const d: AccountSales = {
          ...raw,
          activities: raw.activities.filter((a) => !this.deletes.isPending('activity:' + a.id)),
          tasks: raw.tasks.filter((t) => !this.deletes.isPending('task:' + t.id)),
        };
        const prev = this.data;
        if (silent && prev && prev.account.company_id === d.account.company_id) {
          if (prev.account.sales_stage !== d.account.sales_stage) this.flash.mark('stage');
          this.flash.mark(
            ...changedIds(prev.activities, d.activities).map((x) => 'a:' + x),
            ...changedIds(prev.tasks, d.tasks).map((x) => 't:' + x),
            ...changedIds(prev.projects, d.projects).map((x) => 'p:' + x),
          );
        }
        this.data = d;
        this.loading = false;
        this.accountChange.emit(d.account);
        if (this.pendingFocus) this.applyFocus();
      },
      error: (e) => {
        if (silent) this.toast.error(`No se pudo actualizar el seguimiento: ${apiError(e)}`);
        else this.loadError = apiError(e);
        this.loading = false;
      },
    });
  }

  /** Espera al render del panel y enfoca el campo pedido (una sola vez por petición). */
  private applyFocus(): void {
    const target = this.pendingFocus;
    this.pendingFocus = null;
    setTimeout(() => {
      const id = target === 'paso' ? 'new-task' : 'quick-text';
      const el = this.host.nativeElement.querySelector<HTMLElement>('#' + id);
      if (!el) return;
      el.scrollIntoView({ block: 'center', behavior: 'smooth' });
      el.focus({ preventScroll: true });
    });
  }

  private fail(what: string, e: unknown): void {
    this.toast.error(`${what}: ${apiError(e)}`);
  }

  // --- etapa ---
  pickStage(key: string): void {
    if (!this.data || key === this.data.account.sales_stage) return;
    if (key === 'perdida') {
      this.lostOpen = true;
      return;
    }
    this.lostOpen = false;
    this.changeStage(key);
  }
  confirmLost(): void {
    if (this.lostReason.trim()) this.changeStage('perdida', this.lostReason.trim());
  }
  applySuggested(): void {
    if (this.suggestedStage) this.changeStage(this.suggestedStage);
  }
  private changeStage(stage: string, lostReason = ''): void {
    this.stageBusy = true;
    const wasContacted = !!this.data?.account.contacted_at;
    this.api.setCompanyStage(this._id, { stage, lost_reason: lostReason }).subscribe({
      next: (card) => {
        this.stageBusy = false;
        this.lostOpen = false;
        this.lostReason = '';
        this.suggestedStage = null;
        // Sin "Deshacer": volver atrás deja otro cambio de etapa en el historial y
        // reinicia los días en la etapa (y no quita la marca de contactada).
        this.toast.success(stageMovedMessage(stage, !wasContacted && !!card.contacted_at));
        this.live.refresh(true); // contactada = sale de Prioridades
        this.stageChange.emit(card);
        this.load(true); // trae el `cambio_etapa` recién registrado (y destella la etapa)
      },
      error: (e) => {
        this.stageBusy = false;
        this.fail(`No se pudo mover a ${stageLabel(stage)}`, e);
      },
    });
  }

  // --- actividad ---
  interpret(): void {
    this.interpreting = true;
    this.api.interpretActivity(this._id, this.quickText.trim()).subscribe({
      next: (r) => {
        this.interpreting = false;
        this.form = {
          type: r.type || 'nota',
          outcome: r.outcome ?? '',
          contact: r.contact_name ?? '',
          summary: r.summary || this.quickText.trim(),
          projectId: '',
          nextTitle: r.next_step?.title ?? '',
          nextDue: isoToLocalInput(r.next_step?.due_at),
        };
        this.draftSource = r.source;
        this.suggestedStage = r.suggested_stage;
        this.formOpen = true;
      },
      error: (e) => {
        this.interpreting = false;
        this.fail('No se pudo interpretar el texto', e);
      },
    });
  }
  openManual(): void {
    this.form = { ...this.emptyForm(), summary: this.quickText.trim() };
    this.draftSource = null;
    this.suggestedStage = null;
    this.formOpen = true;
  }
  cancelForm(): void {
    this.formOpen = false;
    this.draftSource = null;
    this.suggestedStage = null;
  }
  saveActivity(): void {
    const f = this.form;
    if (!f.summary.trim()) return;
    this.saving = true;
    this.api
      .createActivity(this._id, {
        type: f.type,
        summary: f.summary.trim(),
        outcome: f.outcome || null,
        contact_name: f.contact.trim() || null,
        project_id: f.projectId || null,
        next_step: f.nextTitle.trim()
          ? { title: f.nextTitle.trim(), due_at: localInputToIso(f.nextDue) }
          : null,
      })
      .subscribe({
        next: (r) => {
          this.saving = false;
          this.formOpen = false;
          this.draftSource = null;
          this.quickText = '';
          this.form = this.emptyForm();
          this.toast.success(r.task ? 'Actividad guardada · próximo paso creado' : 'Actividad guardada');
          if (r.task) this.live.refresh(true);
          this.load(true);
        },
        error: (e) => {
          this.saving = false;
          this.fail('No se pudo guardar la actividad', e);
        },
      });
  }
  /** Borrado con "Deshacer": desaparece ya y el DELETE sale al cerrarse el aviso. */
  removeActivity(a: SalesActivity): void {
    if (!this.data) return;
    const key = 'activity:' + a.id;
    this.data = { ...this.data, activities: this.data.activities.filter((x) => x.id !== a.id) };
    this.deletes.schedule({
      key,
      message: 'Actividad eliminada',
      path: `/sales/activities/${a.id}`,
      commit: () => this.api.deleteActivity(a.id),
      restore: () => this.load(true),
      done: () => this.load(true),
    });
  }

  // --- tareas ---
  addTask(): void {
    const title = this.newTask.trim();
    if (!title) return;
    this.addingTask = true;
    this.api.createTask(this._id, { title, due_at: localInputToIso(this.newTaskDue) }).subscribe({
      next: () => {
        this.addingTask = false;
        this.newTask = '';
        this.newTaskDue = '';
        this.toast.success('Paso añadido');
        this.live.refresh(true);
        this.load(true);
      },
      error: (e) => {
        this.addingTask = false;
        this.fail('No se pudo añadir el paso', e);
      },
    });
  }
  // Si el API falla, el control vuelve al valor guardado a mano: sus bindings no
  // cambian (el dato sigue igual), así que Angular no lo repintaría.
  toggleTask(t: SalesTask, el: HTMLInputElement): void {
    const status = t.status === 'hecha' ? 'pendiente' : 'hecha';
    this.api.updateTask(t.id, { status }).subscribe({
      next: () => {
        this.live.refresh(true);
        this.load(true);
        if (status === 'hecha') {
          // Volver a pendiente deja el paso exactamente como estaba (sin fecha de hecho).
          this.toast.success('Paso completado', {
            action: { label: 'Deshacer', run: () => this.revertTask(t.id, { status: 'pendiente' }, 'Paso vuelto a pendiente') },
          });
        } else {
          this.toast.success('Paso reabierto');
        }
      },
      error: (e) => {
        this.fail(status === 'hecha' ? 'No se pudo completar el paso' : 'No se pudo reabrir el paso', e);
        el.checked = t.status === 'hecha';
      },
    });
  }
  reschedule(t: SalesTask, el: HTMLInputElement): void {
    const before = t.due_at ?? null;
    const due = localInputToIso(el.value);
    this.api.updateTask(t.id, { due_at: due }).subscribe({
      next: () => {
        this.live.refresh(true);
        this.load(true);
        this.toast.success(due ? `Paso reprogramado para el ${fmtShort(due)}` : 'Paso sin fecha', {
          action: { label: 'Deshacer', run: () => this.revertTask(t.id, { due_at: before }, 'Fecha restaurada') },
        });
      },
      error: (e) => {
        this.fail('No se pudo reprogramar el paso', e);
        el.value = this.local(t.due_at);
      },
    });
  }
  /** "Deshacer" de completar/reprogramar: la inversa exacta en el API. */
  private revertTask(id: string, body: { status?: string; due_at?: string | null }, ok: string): void {
    this.api.updateTask(id, body).subscribe({
      next: () => {
        this.live.refresh(true);
        this.load(true);
        this.toast.info(ok);
      },
      error: (e) => this.fail('No se pudo deshacer', e),
    });
  }
  /** Borrado con "Deshacer": desaparece ya y el DELETE sale al cerrarse el aviso. */
  removeTask(t: SalesTask): void {
    if (!this.data) return;
    this.data = { ...this.data, tasks: this.data.tasks.filter((x) => x.id !== t.id) };
    this.deletes.schedule({
      key: 'task:' + t.id,
      message: 'Paso eliminado',
      path: `/sales/tasks/${t.id}`,
      commit: () => this.api.deleteTask(t.id),
      restore: () => this.load(true),
      done: () => {
        this.live.refresh(true);
        this.load(true);
      },
    });
  }

  // --- proyectos ---
  openProject(p: SalesProject | null): void {
    this.pEditId = p?.id ?? null;
    this.pForm = p
      ? { name: p.name, status: p.status, amount: p.amount, close: p.expected_close_date ?? '' }
      : this.emptyProject();
    this.projOpen = true;
  }
  saveProject(): void {
    const f = this.pForm;
    if (!f.name.trim()) return;
    const body = {
      name: f.name.trim(),
      status: f.status,
      amount: f.amount === null || (f.amount as unknown) === '' ? null : Number(f.amount),
      expected_close_date: f.close || null,
    };
    this.savingProject = true;
    const req = this.pEditId
      ? this.api.updateProject(this.pEditId, body)
      : this.api.createProject(this._id, body);
    const editing = !!this.pEditId;
    req.subscribe({
      next: () => {
        this.savingProject = false;
        this.projOpen = false;
        this.toast.success(editing ? 'Proyecto actualizado' : 'Proyecto creado');
        this.load(true);
      },
      error: (e) => {
        this.savingProject = false;
        this.fail(editing ? 'No se pudo guardar el proyecto' : 'No se pudo crear el proyecto', e);
      },
    });
  }
  setProjectStatus(p: SalesProject, el: HTMLSelectElement): void {
    const status = el.value;
    if (status === p.status) return;
    this.api.updateProject(p.id, { status }).subscribe({
      next: () => {
        // Sin "Deshacer": cerrar/reabrir un proyecto sella o borra su fecha de cierre.
        this.toast.success(`Proyecto en ${projectStatusLabel(status)}`);
        this.load(true);
      },
      error: (e) => {
        this.fail('No se pudo cambiar el estado del proyecto', e);
        el.value = p.status;
      },
    });
  }
}

/**
 * "Cuenta movida a Propuesta" (+ aviso si el cambio la marcó como contactada:
 * `nowContacted` = no lo estaba antes y la respuesta trae `contacted_at`).
 */
export function stageMovedMessage(stage: string, nowContacted: boolean, name = 'Cuenta'): string {
  const base = stage === 'perdida' ? `${name} marcada como perdida` : `${name} movida a ${stageLabel(stage)}`;
  return nowContacted ? `${base} · queda marcada como contactada` : base;
}
