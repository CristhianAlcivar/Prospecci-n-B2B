import { Component, EventEmitter, Input, Output } from '@angular/core';

import { AccountCard } from '../../core/models';
import { SALES_STAGES, ago, fmtMoney, fmtShort } from '../../core/sales';
import { STAGE_STALE_DAYS, isClosedStage, staleLevel } from '../../core/sales-board';
import { scoreClass, stageClass, staleClass } from '../../core/tones';
import { Icon } from '../../shared/icon';

export type CardAction = 'actividad' | 'paso';

/**
 * Tarjeta de una cuenta en el tablero. Solo pinta y emite: el padre decide
 * (abrir el panel, completar el paso, mover de etapa). El arrastre lo gestiona
 * el padre sobre el elemento host.
 */
@Component({
  selector: 'app-process-card',
  imports: [Icon],
  host: { class: 'pcard', '[class]': 'stageCls', '[class.mini]': 'mini', '(click)': 'open.emit()' },
  template: `
    <button type="button" class="knm" (click)="$event.stopPropagation(); open.emit()"
      [attr.aria-label]="'Abrir seguimiento de ' + c.name" [title]="c.name">{{ c.name }}</button>
    @if (!mini) {
      <div class="muted small truncate" [title]="c.industry || c.domain">{{ c.industry || c.domain }}</div>

      <div class="sig">
        @if (!closed) {
          <span class="badge {{ staleCls(stale) }}" [title]="staleTitle">
            @if (stale === 'late') { <app-icon name="clock" [size]="11" /> }{{ c.days_in_stage }} d</span>
        }
        @if (c.fit_score !== null && c.fit_score !== undefined) {
          <span class="badge {{ scoreCls(c.fit_score) }}" title="Encaje con la oferta (0-100)">Encaje {{ c.fit_score }}</span>
        }
        @if (c.open_projects > 0) {
          <span class="badge gray" title="Proyectos abiertos"><app-icon name="folder" [size]="11" />{{ c.open_projects }} proy.</span>
        }
        @if (c.pipeline_amount > 0) { <span class="badge tone-info" title="Monto en pipeline">{{ money(c.pipeline_amount) }}</span> }
      </div>

      @if (c.next_task; as t) {
        <div class="nx" [class.late]="t.overdue">
          <button type="button" class="done-btn" [disabled]="busy" (click)="$event.stopPropagation(); complete.emit()"
            [attr.aria-label]="'Marcar como hecho: ' + t.title" title="Marcar como hecho">
            @if (busy) { <span class="spinner xs"></span> } @else { <span aria-hidden="true">✓</span> }
          </button>
          <div class="min-0">
            <div class="nt clamp-2 break" [title]="t.title">{{ t.title }}</div>
            <div class="nd">{{ t.overdue ? 'Vencido · ' : '' }}{{ short(t.due_at) }}
              @if (c.pending_tasks > 1) { · +{{ c.pending_tasks - 1 }} }</div>
          </div>
        </div>
      } @else if (!closed) {
        <div class="warn-line"><app-icon name="alert" [size]="12" /> Sin próximo paso</div>
      }
      @if (c.sales_stage === 'perdida' && c.lost_reason) {
        <div class="muted small clamp-2 break mt-1" [title]="c.lost_reason">Motivo: {{ c.lost_reason }}</div>
      }
      <div class="muted small mt-1 truncate" [title]="c.last_activity_summary || ''">Última: {{ ago(c.last_activity_at) }}</div>

      <div class="acts">
        <button type="button" class="btn sm" (click)="$event.stopPropagation(); act.emit('actividad')"
          [attr.aria-label]="'Registrar actividad en ' + c.name" title="Registrar actividad">+ Actividad</button>
        <button type="button" class="btn sm" (click)="$event.stopPropagation(); act.emit('paso')"
          [attr.aria-label]="'Añadir próximo paso a ' + c.name" title="Añadir próximo paso">+ Paso</button>
      </div>
    } @else {
      <div class="muted small truncate">
        @if (c.pipeline_amount > 0) { {{ money(c.pipeline_amount) }} · }{{ c.lost_reason || c.industry || c.domain }}
      </div>
    }
    <select class="select sm stage-sel toned {{ stageCls }}" [attr.aria-label]="'Cambiar etapa de ' + c.name"
      (change)="stagePick.emit($event)" (click)="$event.stopPropagation()">
      @for (o of stages; track o.key) { <option [value]="o.key" [selected]="o.key === c.sales_stage">{{ o.label }}</option> }
    </select>
  `,
  styles: [
    `
      /* franja izquierda del color de la etapa (clase stage-* en el host, desde core/tones.ts) */
      :host { display: flex; flex-direction: column; gap: 4px; padding: 9px 10px 9px 12px; min-width: 0; position: relative;
        background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md);
        box-shadow: inset 3px 0 0 var(--tone-solid, transparent), var(--shadow-xs); cursor: pointer;
        transition: border-color var(--dur-fast), box-shadow var(--dur-fast); }
      :host(:hover) { border-color: var(--primary-border); box-shadow: inset 3px 0 0 var(--tone-solid, transparent), var(--shadow-md); }
      :host([draggable='true']) { cursor: grab; }
      :host(.dragging) { opacity: 0.45; }
      :host(.active) { border-color: var(--primary); box-shadow: 0 0 0 2px var(--focus); }
      :host(.mini) { padding: 7px 8px 7px 11px; gap: 3px; }
      .knm { all: unset; cursor: pointer; font-weight: 650; font-size: 13px; line-height: 1.3; color: var(--text);
        display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
      :host(.mini) .knm { font-size: 12.5px; -webkit-line-clamp: 1; display: block; white-space: nowrap; text-overflow: ellipsis; }
      .knm:hover { color: var(--primary); }
      .knm:focus-visible { box-shadow: 0 0 0 3px var(--focus); border-radius: 4px; }
      .sig { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 2px; }
      .sig .badge { padding: 0 7px; font-size: 11px; }
      .nx { display: flex; gap: 6px; align-items: flex-start; margin-top: 4px; padding: 6px 7px; border-radius: var(--radius-sm);
        background: var(--surface-2); border: 1px solid var(--border); font-size: 12px; color: var(--text-2); }
      .nx.late { background: var(--surface); border-color: var(--neg-border); box-shadow: inset 2px 0 0 var(--neg-solid); }
      .nx.late .nd { color: var(--neg); font-weight: 600; }
      .nt { font-weight: 550; line-height: 1.3; }
      .nd { color: var(--muted); font-size: 11.5px; }
      .done-btn { flex-shrink: 0; width: 20px; height: 20px; margin-top: 1px; border-radius: 50%; display: grid; place-items: center;
        border: 1.5px solid var(--border-strong); background: var(--surface); color: transparent; cursor: pointer; font-size: 11px; padding: 0; }
      .done-btn:hover:not(:disabled), .done-btn:focus-visible { border-color: var(--pos); color: var(--pos); background: var(--pos-bg); }
      .done-btn:disabled { cursor: wait; }
      .warn-line { display: flex; align-items: center; gap: 5px; margin-top: 4px; font-size: 12px; font-weight: 600; color: var(--warn); background: var(--warn-bg);
        border: 1px dashed var(--warm-border); border-radius: var(--radius-sm); padding: 4px 7px; }
      .acts { display: flex; gap: 4px; flex-wrap: nowrap; margin-top: 4px; }
      .acts .btn { flex: 1 1 auto; min-width: 0; padding: 3px 4px; font-size: 11px; letter-spacing: -0.01em; min-height: 26px; gap: 2px; }
      .stage-sel { margin-top: 2px; font-size: 12px; padding-left: 8px; padding-right: 22px; background-position: right 6px center;
        text-overflow: ellipsis; }
    `,
  ],
})
export class ProcessCard {
  @Input({ required: true }) c!: AccountCard;
  /** Completando el próximo paso. */
  @Input() busy = false;
  /** Versión compacta (carril de cerradas). */
  @Input() mini = false;

  @Output() open = new EventEmitter<void>();
  @Output() act = new EventEmitter<CardAction>();
  @Output() complete = new EventEmitter<void>();
  @Output() stagePick = new EventEmitter<Event>();

  stages = SALES_STAGES;
  money = (n: number) => fmtMoney(n);
  short = fmtShort;
  ago = ago;
  scoreCls = scoreClass;
  staleCls = staleClass;

  get stageCls(): string {
    return 'pcard ' + stageClass(this.c?.sales_stage);
  }
  get closed(): boolean {
    return isClosedStage(this.c.sales_stage);
  }
  get stale() {
    return staleLevel(this.c);
  }
  get staleTitle(): string {
    const lim = STAGE_STALE_DAYS[this.c.sales_stage];
    const base = `${this.c.days_in_stage} días en esta etapa`;
    return lim ? `${base} (lo razonable: menos de ${lim})` : base;
  }
}
