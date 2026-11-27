import { Component, EventEmitter, Input, Output } from '@angular/core';

import { LeadSummary } from '../core/models';
import { avatarClass } from '../core/tones';
import { Icon } from './icon';
import { ScoreBadge } from './score-badge';
import { SentimentBadge } from './sentiment-badge';
import { StatusBadge } from './status-badge';

@Component({
  selector: 'app-lead-table',
  imports: [ScoreBadge, SentimentBadge, StatusBadge, Icon],
  styles: [
    `
      :host { display: block; }
      /* Siempre vive a sangre dentro de una card: sin borde propio y con las
         esquinas inferiores siguiendo las de la card. */
      .table-wrap.flush { border-radius: 0 0 var(--radius) var(--radius); }
    `,
  ],
  template: `
    <div class="table-wrap flush">
      <table class="tbl">
        <thead>
          <tr>
            <th>Lead</th>
            <th>Empresa</th>
            <th>Estado</th>
            <th>Relevante</th>
            <th>Sentimiento</th>
            <th>Score</th>
          </tr>
        </thead>
        <tbody>
          @for (lead of leads; track lead.id) {
            <tr (click)="rowClick.emit(lead)">
              <td>
                <div class="row sm nowrap">
                  <span class="avatar sm round {{ avatar(lead.full_name) }}" aria-hidden="true">{{ initial(lead.full_name) }}</span>
                  <div class="min-0">
                    <div class="cell-name">{{ lead.full_name }}</div>
                    <div class="cell-sub truncate maxw-sm">{{ lead.headline || '—' }}</div>
                  </div>
                </div>
              </td>
              <td>{{ lead.company || '—' }}</td>
              <td><app-status-badge [value]="lead.status" /></td>
              <td>
                @if (lead.relevant === true) {
                  <span class="badge tone-pos"><app-icon name="check" [size]="12" />Sí</span>
                } @else if (lead.relevant === false) {
                  <span class="badge tone-neutral">No</span>
                } @else {
                  <span class="muted small">—</span>
                }
              </td>
              <td><app-sentiment-badge [sentiment]="lead.sentiment" /></td>
              <td><app-score-badge [score]="lead.score" [band]="lead.score_band" /></td>
            </tr>
          }
        </tbody>
      </table>
    </div>
  `,
})
export class LeadTable {
  @Input() leads: LeadSummary[] = [];
  @Output() rowClick = new EventEmitter<LeadSummary>();

  avatar = avatarClass;
  initial(name: string | null): string {
    return (name || '?').trim().slice(0, 1).toUpperCase();
  }
}
