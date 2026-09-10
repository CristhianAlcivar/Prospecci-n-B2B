import { Component, Input } from '@angular/core';

import { AgentRun } from '../core/models';
import { StatusBadge } from './status-badge';

@Component({
  selector: 'app-workflow-status',
  imports: [StatusBadge],
  template: `
    @if (run) {
      <div class="flex" style="gap: 8px; flex-wrap: wrap">
        <app-status-badge [value]="run.status" />
        <span class="muted small">{{ completed }}/{{ run.nodes.length }} nodos</span>
        <span class="flex" style="gap: 4px">
          @for (n of run.nodes; track n.name) {
            <span
              class="dot-node"
              [title]="n.name + ' · ' + n.status"
              [style.background]="dotColor(n.status)"
            ></span>
          }
        </span>
      </div>
    }
  `,
  styles: [`.dot-node { width: 9px; height: 9px; border-radius: 50%; display: inline-block; }`],
})
export class WorkflowStatus {
  @Input() run: AgentRun | null = null;

  get completed(): number {
    return this.run?.nodes.filter((n) => n.status === 'completed').length ?? 0;
  }

  dotColor(status: string): string {
    return status === 'completed'
      ? 'var(--pos)'
      : status === 'running'
        ? 'var(--cold)'
        : status === 'failed'
          ? 'var(--neg)'
          : 'var(--border-strong)';
  }
}
