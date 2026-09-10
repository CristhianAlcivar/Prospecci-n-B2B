import { Component, EventEmitter, Input, Output } from '@angular/core';

import { LeadSummary } from '../core/models';
import { ScoreBadge } from './score-badge';
import { SentimentBadge } from './sentiment-badge';
import { StatusBadge } from './status-badge';

@Component({
  selector: 'app-lead-table',
  imports: [ScoreBadge, SentimentBadge, StatusBadge],
  template: `
    <div class="table-wrap">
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
                <div class="cell-name">{{ lead.full_name }}</div>
                <div class="cell-sub truncate" style="max-width: 260px">{{ lead.headline || '—' }}</div>
              </td>
              <td>{{ lead.company || '—' }}</td>
              <td><app-status-badge [value]="lead.status" /></td>
              <td>
                @if (lead.relevant === true) {
                  <span class="badge green">Sí</span>
                } @else if (lead.relevant === false) {
                  <span class="badge gray">No</span>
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
}
