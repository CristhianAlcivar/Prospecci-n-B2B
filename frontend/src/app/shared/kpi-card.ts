import { Component, Input } from '@angular/core';

@Component({
  selector: 'app-kpi-card',
  template: `
    <div class="kpi">
      <div class="label">{{ label }}</div>
      <div class="value">{{ value }}</div>
      @if (hint) {
        <div class="delta muted">{{ hint }}</div>
      }
    </div>
  `,
})
export class KpiCard {
  @Input() label = '';
  @Input() value: string | number = '';
  @Input() hint = '';
}
