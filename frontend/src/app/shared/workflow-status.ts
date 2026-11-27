import { Component, Input } from '@angular/core';

import { AgentRun } from '../core/models';
import { runTone } from '../core/tones';
import { StatusBadge } from './status-badge';

@Component({
  selector: 'app-workflow-status',
  imports: [StatusBadge],
  template: `
    @if (run) {
      <div class="row sm">
        <app-status-badge [value]="run.status" />
        <span class="muted small">{{ completed }}/{{ run.nodes.length }} nodos</span>
        <span class="row xs nowrap">
          @for (n of run.nodes; track n.name) {
            <span
              class="dot-node {{ dotClass(n.status) }}"
              [title]="n.name + ' · ' + n.status"
            ></span>
          }
        </span>
      </div>
    }
  `,
})
export class WorkflowStatus {
  @Input() run: AgentRun | null = null;

  get completed(): number {
    return this.run?.nodes.filter((n) => n.status === 'completed').length ?? 0;
  }

  /** Color con significado del paso: completado = éxito, en curso = info, fallido = rojo, pendiente = gris. */
  dotClass(status: string): string {
    return status === 'pending' || !status ? '' : `tone-${runTone(status)}`;
  }
}
