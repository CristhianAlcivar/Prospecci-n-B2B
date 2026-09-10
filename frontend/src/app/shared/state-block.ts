import { Component, Input } from '@angular/core';

/**
 * Wraps content with loading / error / empty states.
 * Usage: <app-state-block [loading] [error] [empty]>...content...</app-state-block>
 */
@Component({
  selector: 'app-state-block',
  template: `
    @if (loading) {
      <div class="state"><span class="spinner"></span><div class="muted" style="margin-top:10px">Cargando…</div></div>
    } @else if (error) {
      <div class="state"><div class="ico">⚠️</div><h4>Algo salió mal</h4><div class="err-text">{{ error }}</div></div>
    } @else if (empty) {
      <div class="state"><div class="ico">📭</div><h4>{{ emptyTitle }}</h4><div>{{ emptyText }}</div></div>
    } @else {
      <ng-content></ng-content>
    }
  `,
})
export class StateBlock {
  @Input() loading = false;
  @Input() error: string | null = null;
  @Input() empty = false;
  @Input() emptyTitle = 'Sin datos';
  @Input() emptyText = 'No hay nada que mostrar todavía.';
}
