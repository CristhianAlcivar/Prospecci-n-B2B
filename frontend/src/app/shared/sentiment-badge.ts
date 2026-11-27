import { Component, Input } from '@angular/core';

import { sentimentClass } from '../core/tones';

/** Etiquetas del sentimiento. El color sale de core/tones.ts: negativo no es un error (pizarra). */
const LABEL: Record<string, string> = {
  positive: 'Positivo',
  neutral: 'Neutral',
  negative: 'Negativo',
};

@Component({
  selector: 'app-sentiment-badge',
  template: `
    @if (sentiment) {
      <span class="badge {{ cls }}"><span class="dot" aria-hidden="true"></span>{{ label }}</span>
    } @else {
      <span class="muted small">—</span>
    }
  `,
})
export class SentimentBadge {
  @Input() sentiment: string | null = null;
  get label(): string {
    return LABEL[this.sentiment ?? ''] ?? this.sentiment ?? '';
  }
  get cls(): string {
    return sentimentClass(this.sentiment);
  }
}
