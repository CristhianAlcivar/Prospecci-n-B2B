import { Component, EventEmitter, Input, Output } from '@angular/core';

import { Flash } from '../../core/flash';
import { AccountCard } from '../../core/models';
import { SALES_STAGES, ago, fmtMoney, fmtShort } from '../../core/sales';
import { isClosedStage, staleLevel } from '../../core/sales-board';
import { scoreClass, stageClass, staleClass } from '../../core/tones';
import { CardAction } from './process-card';

/** Vista de lista del proceso comercial: misma información que el tablero, en filas. */
@Component({
  selector: 'app-process-list',
  template: `
    <div class="card clip">
      <div class="table-wrap flush">
        <table class="tbl compact">
          <thead>
            <tr>
              <th>Cuenta</th>
              <th class="hide-sm">Etapa</th>
              <th class="num hide-md">Días en etapa</th>
              <th class="hide-md">Última actividad</th>
              <th>Próximo paso</th>
              <th class="num hide-sm">Monto</th>
              <th class="actions hide-sm"><span class="sr-only">Acciones</span></th>
            </tr>
          </thead>
          <tbody>
            @for (c of rows; track c.company_id) {
              <tr (click)="open.emit(c)" [class.selected]="c.company_id === activeId" [class.flash]="flash?.has(c.company_id)">
                <td class="wrap acc">
                  <button type="button" class="linklike cell-name break" (click)="$event.stopPropagation(); open.emit(c)">{{ c.name }}</button>
                  <div class="cell-sub truncate">{{ c.industry || c.domain }}</div>
                  <div class="chips mt-1">
                    @if (c.fit_score !== null && c.fit_score !== undefined) { <span class="badge {{ scoreCls(c.fit_score) }}">Encaje {{ c.fit_score }}</span> }
                    @if (c.open_projects > 0) { <span class="badge gray">{{ c.open_projects }} proy.</span> }
                    <span class="badge {{ staleBadge(c) }} show-md">{{ c.days_in_stage }} d</span>
                  </div>
                  <select class="select sm show-sm mt-2 toned {{ stageCls(c.sales_stage) }}" [attr.aria-label]="'Cambiar etapa de ' + c.name"
                    (click)="$event.stopPropagation()" (change)="stagePick.emit({ ev: $event, c })">
                    @for (o of stages; track o.key) { <option [value]="o.key" [selected]="o.key === c.sales_stage">{{ o.label }}</option> }
                  </select>
                </td>
                <td class="hide-sm" (click)="$event.stopPropagation()">
                  <select class="select sm toned {{ stageCls(c.sales_stage) }}" [attr.aria-label]="'Cambiar etapa de ' + c.name" (change)="stagePick.emit({ ev: $event, c })">
                    @for (o of stages; track o.key) { <option [value]="o.key" [selected]="o.key === c.sales_stage">{{ o.label }}</option> }
                  </select>
                </td>
                <td class="num hide-md"><span class="badge {{ staleBadge(c) }}">{{ c.days_in_stage }} d</span></td>
                <td class="hide-md wrap last">
                  <div class="nowrap">{{ ago(c.last_activity_at) }}</div>
                  @if (c.last_activity_summary) { <div class="cell-sub clamp-2 break" [title]="c.last_activity_summary">{{ c.last_activity_summary }}</div> }
                </td>
                <td class="wrap nxt">
                  @if (c.next_task; as t) {
                    <div class="nxrow">
                      <button type="button" class="done-btn" [disabled]="busyId === c.company_id"
                        (click)="$event.stopPropagation(); complete.emit(c)" [attr.aria-label]="'Marcar como hecho: ' + t.title" title="Marcar como hecho">
                        @if (busyId === c.company_id) { <span class="spinner xs"></span> } @else { <span aria-hidden="true">✓</span> }
                      </button>
                      <div class="min-0">
                        <div class="clamp-2 break">{{ t.title }}</div>
                        <div class="cell-sub" [class.text-neg]="t.overdue">{{ t.overdue ? 'Vencido · ' : '' }}{{ short(t.due_at) }}</div>
                      </div>
                    </div>
                  } @else if (!closed(c)) {
                    <span class="badge tone-warn">Sin próximo paso</span>
                  } @else {
                    <span class="muted">—</span>
                  }
                </td>
                <td class="num hide-sm">{{ c.pipeline_amount > 0 ? money(c.pipeline_amount) : '—' }}</td>
                <td class="actions hide-sm" (click)="$event.stopPropagation()">
                  <button type="button" class="btn sm ghost" (click)="act.emit({ c, a: 'actividad' })" [attr.aria-label]="'Registrar actividad en ' + c.name">+ Actividad</button>
                  <button type="button" class="btn sm ghost" (click)="act.emit({ c, a: 'paso' })" [attr.aria-label]="'Añadir próximo paso a ' + c.name">+ Paso</button>
                </td>
              </tr>
            } @empty {
              <tr class="static"><td colspan="7"><div class="empty-hint">Ninguna cuenta coincide con estos filtros.</div></td></tr>
            }
          </tbody>
        </table>
      </div>
    </div>
  `,
  styles: [
    `
      .acc { min-width: 170px; max-width: 250px; }
      .nxt { min-width: 170px; max-width: 250px; }
      .last { max-width: 170px; }
      td.actions .btn { display: flex; width: 100%; padding: 2px 8px; min-height: 24px; }
      td.actions > * + * { margin-left: 0 !important; margin-top: 4px; }
      .acc .linklike { color: var(--text); text-align: left; font-weight: 500; }
      .acc .linklike:hover { color: var(--primary); }
      td .select { width: auto; min-width: 140px; }
      .show-md, .show-sm { display: none; }
      .num, td.num { font-family: var(--font-display); font-variant-numeric: tabular-nums; }
      .nxrow { display: flex; gap: 8px; align-items: flex-start; }
      .done-btn { flex-shrink: 0; width: 20px; height: 20px; margin-top: 1px; border-radius: 50%; display: grid; place-items: center;
        border: 1.5px solid var(--border-strong); background: var(--surface); color: transparent; cursor: pointer; font-size: var(--fs-xs); padding: 0; }
      .done-btn:hover:not(:disabled), .done-btn:focus-visible { border-color: var(--pos); color: var(--pos); background: var(--pos-bg); }
      @media (max-width: 1100px) {
        .hide-md { display: none; }
        .show-md { display: inline-flex; }
      }
      @media (max-width: 640px) {
        select.show-sm { display: block; width: auto; max-width: 100%; padding-right: 26px; background-position: right 7px center; }
        td .select { min-width: 0; }
        .acc { min-width: 0; }
        .nxt { min-width: 140px; }
      }
    `,
  ],
})
export class ProcessList {
  @Input({ required: true }) rows: AccountCard[] = [];
  @Input() busyId: string | null = null;
  @Input() activeId: string | null = null;
  /** Destello de la fila recién cambiada (lo gestiona el tablero). */
  @Input() flash: Flash | null = null;

  @Output() open = new EventEmitter<AccountCard>();
  @Output() act = new EventEmitter<{ c: AccountCard; a: CardAction }>();
  @Output() complete = new EventEmitter<AccountCard>();
  @Output() stagePick = new EventEmitter<{ ev: Event; c: AccountCard }>();

  stages = SALES_STAGES;
  money = (n: number) => fmtMoney(n);
  short = fmtShort;
  ago = ago;
  closed = (c: AccountCard) => isClosedStage(c.sales_stage);
  scoreCls = scoreClass;
  stageCls = stageClass;
  staleBadge(c: AccountCard): string {
    return staleClass(staleLevel(c));
  }
}
