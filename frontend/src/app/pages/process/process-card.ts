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
    <div class="top">
      <button type="button" class="knm" (click)="$event.stopPropagation(); open.emit()"
        [attr.aria-label]="'Abrir seguimiento de ' + c.name" [title]="c.name">{{ c.name }}</button>
      @if (!mini && c.fit_score !== null && c.fit_score !== undefined) {
        <span class="score {{ scoreCls(c.fit_score) }}" [title]="'Encaje con la oferta: ' + c.fit_score + ' de 100'">{{ c.fit_score }}</span>
      }
    </div>
    @if (!mini) {
      <div class="sub truncate" [title]="c.industry || c.domain">{{ c.industry || c.domain }}</div>

      <div class="meta">
        @if (!closed) {
          <span class="chip {{ staleCls(stale) }}" [title]="staleTitle"><app-icon name="clock" [size]="12" />{{ c.days_in_stage }} d</span>
        }
        @if (c.open_projects > 0) {
          <span class="chip" title="Proyectos abiertos"><app-icon name="folder" [size]="12" />{{ c.open_projects }}</span>
        }
        @if (c.pipeline_amount > 0) {
          <span class="chip amt" title="Monto en pipeline">{{ money(c.pipeline_amount) }}</span>
        }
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
        <button type="button" class="no-next" (click)="$event.stopPropagation(); act.emit('paso')"
          [attr.aria-label]="'Sin próximo paso. Añadir uno a ' + c.name" title="Añadir próximo paso">
          <app-icon name="alert" [size]="12" /><span class="truncate">Sin próximo paso</span><span class="add">Añadir</span>
        </button>
      }
      @if (c.sales_stage === 'perdida' && c.lost_reason) {
        <div class="sub clamp-2 break" [title]="c.lost_reason">Motivo: {{ c.lost_reason }}</div>
      }

      <div class="foot">
        <span class="last truncate" [title]="c.last_activity_summary || ''">{{ ago(c.last_activity_at) }}</span>
        <button type="button" class="ib" (click)="$event.stopPropagation(); act.emit('actividad')"
          [attr.aria-label]="'Registrar actividad en ' + c.name" title="Registrar actividad"><app-icon name="activity" [size]="14" /></button>
        <button type="button" class="ib" (click)="$event.stopPropagation(); act.emit('paso')"
          [attr.aria-label]="'Añadir próximo paso a ' + c.name" title="Añadir próximo paso"><app-icon name="plus" [size]="14" /></button>
      </div>
    } @else {
      <div class="sub truncate">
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
      :host { display: flex; flex-direction: column; gap: 6px; padding: 10px 11px 10px 13px; min-width: 0; position: relative;
        background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
        box-shadow: inset 3px 0 0 var(--tone-solid, transparent), var(--shadow-xs); cursor: pointer;
        transition: border-color var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease), transform var(--dur-fast) var(--ease); }
      :host(:hover) { transform: translateY(-1px); border-color: var(--primary-border); box-shadow: inset 3px 0 0 var(--tone-solid, transparent), var(--shadow-md); }
      :host([draggable='true']) { cursor: grab; }
      :host(.dragging) { opacity: 0.45; }
      :host(.active) { border-color: var(--primary); box-shadow: inset 3px 0 0 var(--tone-solid, transparent), 0 0 0 2px var(--focus); }
      :host(.mini) { padding: 7px 8px 7px 11px; gap: 4px; }

      .top { display: flex; align-items: flex-start; gap: 8px; min-width: 0; }
      .knm { all: unset; flex: 1; min-width: 0; cursor: pointer; font-weight: 600; font-size: var(--fs-base); line-height: 1.3; color: var(--text);
        display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; overflow-wrap: anywhere; }
      :host(.mini) .knm { font-size: var(--fs-sm); -webkit-line-clamp: 1; display: block; white-space: nowrap; text-overflow: ellipsis; }
      .knm:hover { color: var(--primary); }
      .knm:focus-visible { box-shadow: 0 0 0 3px var(--focus); border-radius: 4px; }
      /* encaje: círculo pequeño con el número, tono según el valor */
      .score { flex-shrink: 0; min-width: 26px; height: 22px; padding: 0 6px; border-radius: var(--radius-pill); display: grid; place-items: center;
        font-family: var(--font-display); font-size: var(--fs-xs); font-weight: 600; font-variant-numeric: tabular-nums;
        background: var(--tone-bg, var(--surface-3)); color: var(--tone, var(--muted)); border: 1px solid var(--tone-border, var(--border)); }
      .sub { font-size: var(--fs-xs); color: var(--muted); margin-top: -3px; }

      .meta { display: flex; flex-wrap: wrap; gap: 4px; }
      .meta:empty { display: none; }
      .chip { display: inline-flex; align-items: center; gap: 4px; height: 20px; padding: 0 7px; border-radius: var(--radius-pill);
        font-size: var(--fs-xs); font-weight: 500; font-variant-numeric: tabular-nums; white-space: nowrap;
        background: var(--tone-bg, var(--surface-2)); color: var(--tone, var(--text-2)); border: 1px solid var(--tone-border, var(--border)); }
      /* el host lleva el tono de la etapa: sin tono propio, los chips y el encaje van en neutro */
      .chip:not([class*='tone-']), .score:not([class*='tone-']) { --tone: var(--text-2); --tone-bg: var(--surface-2); --tone-border: var(--border); }
      .chip.amt { --tone: var(--text); --tone-bg: var(--surface-3); --tone-border: var(--border); font-family: var(--font-display); font-weight: 600; }

      .nx { display: flex; gap: 7px; align-items: flex-start; padding: 7px 8px; border-radius: var(--radius-sm);
        background: var(--surface-2); border: 1px solid var(--border); font-size: var(--fs-xs); color: var(--text-2); }
      .nx.late { background: var(--neg-bg); border-color: var(--neg-border); }
      .nx.late .nd { color: var(--neg); font-weight: 500; }
      .nt { font-weight: 500; line-height: 1.3; }
      .nd { color: var(--muted); font-size: var(--fs-xs); margin-top: 1px; }
      .done-btn { flex-shrink: 0; width: 18px; height: 18px; margin-top: 1px; border-radius: 50%; display: grid; place-items: center;
        border: 1.5px solid var(--border-strong); background: var(--surface); color: transparent; cursor: pointer; font-size: 10px; padding: 0; }
      .done-btn:hover:not(:disabled), .done-btn:focus-visible { border-color: var(--pos); color: var(--pos); background: var(--pos-bg); }
      .done-btn:disabled { cursor: wait; }

      /* sin próximo paso: una sola línea, y es el atajo para crearlo */
      .no-next { all: unset; box-sizing: border-box; display: flex; align-items: center; gap: 6px; min-width: 0; cursor: pointer;
        padding: 5px 8px; border-radius: var(--radius-sm); background: var(--warn-bg); color: var(--warn);
        border: 1px solid var(--warn-border); font-size: var(--fs-xs); font-weight: 500; }
      .no-next .truncate { flex: 1; min-width: 0; }
      .no-next .add { flex-shrink: 0; font-weight: 600; opacity: 0; transition: opacity var(--dur-fast); }
      .no-next:hover .add, .no-next:focus-visible .add, :host(:hover) .no-next .add { opacity: 1; }
      .no-next:hover { border-color: var(--warn-solid); }
      .no-next:focus-visible { box-shadow: 0 0 0 3px var(--focus); }

      .foot { display: flex; align-items: center; gap: 2px; padding-top: 6px; border-top: 1px solid var(--border); }
      .last { flex: 1; min-width: 0; font-size: var(--fs-xs); color: var(--muted); }
      .ib { all: unset; box-sizing: border-box; width: 26px; height: 26px; border-radius: var(--radius-sm); display: grid; place-items: center;
        color: var(--muted); cursor: pointer; transition: background var(--dur-fast), color var(--dur-fast); }
      .ib:hover { background: var(--primary-soft); color: var(--primary); }
      .ib:focus-visible { box-shadow: 0 0 0 3px var(--focus); }

      .stage-sel { font-size: var(--fs-xs); min-height: 28px; padding-left: 8px; padding-right: 22px; background-position: right 6px center;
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
