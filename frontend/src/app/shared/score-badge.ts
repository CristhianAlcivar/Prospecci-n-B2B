import { Component, Input } from '@angular/core';

@Component({
  selector: 'app-score-badge',
  template: `
    @if (score === null || score === undefined) {
      <span class="muted small">—</span>
    } @else {
      <span class="score" [title]="band || ''">
        <span class="num">{{ score }}</span>
        <span class="bar"><i [style.width.%]="score" [style.background]="color"></i></span>
      </span>
    }
  `,
})
export class ScoreBadge {
  @Input() score: number | null = null;
  @Input() band: string | null = null;

  get effectiveBand(): string {
    if (this.band) return this.band;
    const s = this.score ?? 0;
    return s >= 70 ? 'hot' : s >= 40 ? 'warm' : 'cold';
  }
  get color(): string {
    return this.effectiveBand === 'hot'
      ? 'var(--hot)'
      : this.effectiveBand === 'warm'
        ? 'var(--warm)'
        : 'var(--cold)';
  }
}
