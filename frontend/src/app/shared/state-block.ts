import { Component, EventEmitter, Input, Output } from '@angular/core';
import { RouterLink } from '@angular/router';

import { Tone } from '../core/tones';

/** Ilustraciones de línea disponibles para el estado vacío. */
export type StateArt = 'inbox' | 'search' | 'done' | 'folder' | 'calendar' | 'chart' | 'people';

/**
 * Wraps content with loading / error / empty states.
 * Usage: <app-state-block [loading] [error] [empty]>...content...</app-state-block>
 *
 * Opcionales (las entradas de siempre siguen igual):
 *  - emptyArt: ilustración de línea (inbox, search, done, folder, calendar, chart, people).
 *  - emptyTone: color de la ilustración (primary por defecto; "pos" para "todo al día").
 *  - ctaLabel + ctaLink: botón que navega; ctaLabel sin ctaLink emite (cta).
 *  - skeleton: nº de filas de esqueleto en lugar del spinner mientras carga.
 */
@Component({
  selector: 'app-state-block',
  imports: [RouterLink],
  template: `
    @if (loading) {
      @if (skeleton > 0) {
        <div class="skel-rows" role="status" aria-label="Cargando…">
          @for (r of rows; track $index) { <div class="skeleton"></div> }
        </div>
      } @else {
        <div class="state" role="status"><span class="spinner"></span><div class="muted loading-text">Cargando…</div></div>
      }
    } @else if (error) {
      <div class="state tone-neg" role="alert">
        <svg class="art" viewBox="0 0 72 72" aria-hidden="true">
          <circle cx="36" cy="36" r="30" fill="var(--neg-bg)" />
          <path d="M33.4 20.5 19.6 45a3 3 0 0 0 2.6 4.5h27.6a3 3 0 0 0 2.6-4.5L38.6 20.5a3 3 0 0 0-5.2 0Z"
            fill="none" stroke="var(--neg)" stroke-width="2.2" stroke-linejoin="round" />
          <path d="M36 30v8M36 43.5v.2" stroke="var(--neg)" stroke-width="2.6" stroke-linecap="round" />
        </svg>
        <h4>Algo salió mal</h4><div class="err-text">{{ error }}</div>
      </div>
    } @else if (empty) {
      <div class="state tone-{{ emptyTone || 'primary' }}">
        <svg class="art" viewBox="0 0 72 72" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2"
          stroke-linecap="round" stroke-linejoin="round">
          <circle cx="36" cy="36" r="30" fill="var(--signal-soft)" stroke="none" />
          @switch (emptyArt) {
            @case ('search') {
              <circle cx="32" cy="32" r="11" fill="var(--surface)" /><path d="m40.5 40.5 9 9" stroke-width="3" />
              <path d="M27 32h10" />
            }
            @case ('done') {
              <rect x="22" y="18" width="28" height="36" rx="4" fill="var(--surface)" />
              <path d="m29 36 5 5 9-10" stroke-width="2.6" /><path d="M29 47h9" />
            }
            @case ('folder') {
              <path d="M18 28a3 3 0 0 1 3-3h9l3.5 4H51a3 3 0 0 1 3 3v16a3 3 0 0 1-3 3H21a3 3 0 0 1-3-3V28Z" fill="var(--surface)" />
              <path d="M30 40h12M36 34v12" />
            }
            @case ('calendar') {
              <rect x="19" y="21" width="34" height="31" rx="4" fill="var(--surface)" /><path d="M19 30h34M27 17v8M45 17v8" />
              <path d="M28 38h4M36 38h4M44 38h1M28 45h4M36 45h4" />
            }
            @case ('chart') {
              <path d="M18 52h36" /><rect x="22" y="36" width="7" height="14" rx="1.5" fill="var(--surface)" />
              <rect x="32.5" y="24" width="7" height="26" rx="1.5" fill="var(--surface)" />
              <rect x="43" y="31" width="7" height="19" rx="1.5" fill="var(--surface)" />
            }
            @case ('people') {
              <circle cx="31" cy="29" r="6.5" fill="var(--surface)" /><path d="M19 50c0-6.6 5.4-11 12-11s12 4.4 12 11" />
              <path d="M42 23.5a6.5 6.5 0 0 1 0 12M46 40c3.6 1.5 6 4.9 6 10" />
            }
            @default {
              <path d="M17 39 22 23a3 3 0 0 1 2.8-2h22.4a3 3 0 0 1 2.8 2l5 16v10a3 3 0 0 1-3 3H20a3 3 0 0 1-3-3V39Z" fill="var(--surface)" />
              <path d="M17 39h10l3 5h12l3-5h10" />
            }
          }
          <!-- acento lima: relleno con tinta oscura encima, nunca línea sobre blanco -->
          <circle cx="54" cy="18" r="6" fill="var(--signal)" stroke="var(--signal-ink)" stroke-width="1.5" />
        </svg>
        <h4>{{ emptyTitle }}</h4>
        <div>{{ emptyText }}</div>
        @if (ctaLabel) {
          @if (ctaLink) {
            <a class="btn primary sm" [routerLink]="ctaLink" [queryParams]="ctaQueryParams">{{ ctaLabel }}</a>
          } @else {
            <button type="button" class="btn primary sm" (click)="cta.emit()">{{ ctaLabel }}</button>
          }
        }
      </div>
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
  /** Opcional: ilustración del estado vacío. */
  @Input() emptyArt: StateArt = 'inbox';
  /** Opcional: tono de la ilustración. */
  @Input() emptyTone: Tone | '' = '';
  /** Opcional: acción del estado vacío. */
  @Input() ctaLabel = '';
  @Input() ctaLink: string | unknown[] | null = null;
  @Input() ctaQueryParams: Record<string, unknown> | null = null;
  @Output() cta = new EventEmitter<void>();
  /** Opcional: filas de esqueleto mientras carga (0 = spinner). */
  @Input() skeleton = 0;

  get rows(): number[] {
    return Array.from({ length: this.skeleton });
  }
}
