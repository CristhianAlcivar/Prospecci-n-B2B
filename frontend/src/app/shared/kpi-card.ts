import { Component, Input, NgZone, OnChanges, OnDestroy, SimpleChanges, inject } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { RouterLink } from '@angular/router';

import { Tone } from '../core/tones';
import { Icon } from './icon';

/** Duración del conteo de 0 al valor (ms). */
const COUNT_MS = 500;

/**
 * Tarjeta de cifra. Todas las entradas nuevas son opcionales: `label`, `value`
 * y `hint` siguen funcionando igual que antes.
 *  - tone: franja izquierda + chip de icono en ese color (primary/pos/warn/neg/info/signal/neutral).
 *  - icon: nombre de `app-icon` para el chip.
 *  - link (+ queryParams): la tarjeta entera navega ahí.
 *  - trend: línea corta de tendencia ("+3 esta semana"), en el color de `trendTone`.
 * Las cifras cuentan de 0 al valor al cargar (500 ms); con `prefers-reduced-motion`
 * se muestran directamente. El texto final es siempre exactamente `value`.
 */
@Component({
  selector: 'app-kpi-card',
  imports: [RouterLink, NgTemplateOutlet, Icon],
  host: { style: 'display: block; min-width: 0' },
  template: `
    <ng-template #body>
      <div class="kpi-head">
        @if (icon) { <span class="kpi-ico" aria-hidden="true"><app-icon [name]="icon" /></span> }
        <span class="label">{{ label }}</span>
      </div>
      <div class="value"><span aria-hidden="true">{{ shown }}</span><span class="sr-only">{{ value }}</span></div>
      @if (trend) {
        <div class="delta"><span class="trend {{ trendTone ? 'tone-' + trendTone : '' }}">{{ trend }}</span>
          @if (hint) { · {{ hint }} }</div>
      } @else if (hint) {
        <div class="delta muted">{{ hint }}</div>
      }
      @if (link) { <span class="go" aria-hidden="true"><app-icon name="arrow-right" [size]="14" /></span> }
    </ng-template>
    @if (link) {
      <a class="kpi {{ toneCls }}" [routerLink]="link" [queryParams]="queryParams">
        <ng-container [ngTemplateOutlet]="body" />
      </a>
    } @else {
      <div class="kpi {{ toneCls }}"><ng-container [ngTemplateOutlet]="body" /></div>
    }
  `,
})
export class KpiCard implements OnChanges, OnDestroy {
  private zone = inject(NgZone);

  @Input() label = '';
  @Input() value: string | number = '';
  @Input() hint = '';
  /** Opcional: color con significado de la cifra. */
  @Input() tone: Tone | '' | null = '';
  /** Opcional: icono del chip (ver shared/icon.ts). */
  @Input() icon = '';
  /** Opcional: destino al hacer clic (routerLink). */
  @Input() link: string | unknown[] | null = null;
  @Input() queryParams: Record<string, unknown> | null = null;
  /** Opcional: tendencia corta y su tono. */
  @Input() trend = '';
  @Input() trendTone: Tone | '' = '';

  /** Texto que se ve ahora (durante el conteo es un valor intermedio). */
  shown = '';
  private raf = 0;
  private from = 0;

  get toneCls(): string {
    return this.tone ? `tone-${this.tone}` : '';
  }

  ngOnChanges(ch: SimpleChanges): void {
    if (!ch['value']) return;
    const target = parseCount(this.value);
    const start = ch['value'].firstChange ? 0 : this.from;
    this.cancel();
    if (!target || target.n === start || reducedMotion()) {
      this.shown = String(this.value ?? '');
      if (target) this.from = target.n;
      return;
    }
    const t0 = performance.now();
    const step = (now: number) => {
      // el sello de rAF es el inicio del fotograma y puede ser anterior a t0: acotar a [0, 1]
      const k = Math.max(0, Math.min(1, (now - t0) / COUNT_MS));
      const eased = 1 - Math.pow(1 - k, 3);
      if (k >= 1) {
        this.zone.run(() => (this.shown = String(this.value)));
        this.raf = 0;
        return;
      }
      const n = Math.round(start + (target.n - start) * eased);
      this.zone.run(() => (this.shown = target.format(n)));
      this.raf = requestAnimationFrame(step);
    };
    this.shown = target.format(start);
    this.from = target.n;
    this.zone.runOutsideAngular(() => (this.raf = requestAnimationFrame(step)));
  }

  ngOnDestroy(): void {
    this.cancel();
  }

  private cancel(): void {
    if (this.raf) cancelAnimationFrame(this.raf);
    this.raf = 0;
  }
}

function reducedMotion(): boolean {
  try {
    return typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return false;
  }
}

/**
 * Entero (con prefijo/sufijo y separador de miles opcionales, p. ej. "$1.250" o "7")
 * que se puede animar. Decimales o texto libre → null (se muestra tal cual).
 */
export function parseCount(v: string | number | null | undefined): { n: number; format: (n: number) => string } | null {
  if (typeof v === 'number') {
    return Number.isInteger(v) && Math.abs(v) < 1e12 ? { n: v, format: (n) => String(n) } : null;
  }
  const m = /^(\D*?)(\d{1,3}(?:([.,])\d{3})+|\d+)(\D*)$/.exec(v ?? '');
  if (!m) return null;
  const [, pre, digits, sep, post] = m;
  const n = Number(digits.replace(/[.,]/g, ''));
  if (!Number.isFinite(n)) return null;
  const group = (x: number) => (sep ? String(x).replace(/\B(?=(\d{3})+(?!\d))/g, sep) : String(x));
  return { n, format: (x) => `${pre}${group(x)}${post}` };
}
