import { Component, Input } from '@angular/core';

const MAP: Record<string, { label: string; cls: string }> = {
  positive: { label: 'Positivo', cls: 'pos' },
  neutral: { label: 'Neutral', cls: 'neu' },
  negative: { label: 'Negativo', cls: 'neg' },
};

@Component({
  selector: 'app-sentiment-badge',
  template: `
    @if (sentiment) {
      <span class="badge {{ cls }}"><span class="dot"></span>{{ label }}</span>
    } @else {
      <span class="muted small">—</span>
    }
  `,
})
export class SentimentBadge {
  @Input() sentiment: string | null = null;
  get label(): string {
    return MAP[this.sentiment ?? '']?.label ?? this.sentiment ?? '';
  }
  get cls(): string {
    return MAP[this.sentiment ?? '']?.cls ?? 'gray';
  }
}
