import { Component, Input } from '@angular/core';

import { scoreTone, tierTone } from '../core/tones';

/**
 * Puntuación 0-100 con barra. Lo alto es BUENO: ≥70 verde, 40-69 ámbar, <40 pizarra
 * (core/tones.ts). Nunca rojo. `band` (hot/warm/cold o alto/medio/bajo) manda si viene.
 */
@Component({
  selector: 'app-score-badge',
  template: `
    @if (score === null || score === undefined) {
      <span class="muted small" aria-label="Sin puntuación">—</span>
    } @else {
      <span class="score tone-{{ tone }}" [title]="title">
        <span class="num">{{ score }}</span>
        <span class="bar" aria-hidden="true"><i [style.width.%]="score"></i></span>
      </span>
    }
  `,
})
export class ScoreBadge {
  @Input() score: number | null = null;
  @Input() band: string | null = null;

  get tone(): string {
    return this.band ? tierTone(this.band) : (scoreTone(this.score) ?? 'neutral');
  }
  get title(): string {
    const t = this.tone;
    const lvl = t === 'pos' ? 'alto' : t === 'warn' ? 'medio' : 'bajo';
    return `Puntuación ${this.score}/100 · nivel ${lvl}`;
  }
}
