import { Component, Input } from '@angular/core';

/**
 * Iconos de línea de la interfaz, con el mismo trazo que los del menú lateral
 * (24×24, trazo 1,75, puntas redondeadas, sin relleno, color = currentColor).
 * Decorativos por defecto (aria-hidden); con `label` se anuncian como imagen.
 * Uso: <app-icon name="phone" />  ·  <app-icon name="alert" [size]="14" label="Vencida" />
 */
@Component({
  selector: 'app-icon',
  host: { class: 'app-icon' },
  template: `
    <svg viewBox="0 0 24 24" [attr.width]="size" [attr.height]="size" [attr.aria-hidden]="label ? null : 'true'"
      [attr.role]="label ? 'img' : null" [attr.aria-label]="label || null" focusable="false">
      @switch (name) {
        @case ('search') { <circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /> }
        @case ('users') {
          <circle cx="9" cy="8" r="3.5" /><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6" />
          <path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14.3c2.1.8 3.5 2.7 3.5 5.7" />
        }
        @case ('user') { <circle cx="12" cy="8" r="4" /><path d="M4 21c0-4.1 3.6-7 8-7s8 2.9 8 7" /> }
        @case ('star') { <path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9L12 3Z" /> }
        @case ('building') {
          <rect x="4" y="3" width="11" height="18" rx="1.5" />
          <path d="M15 9h4a1 1 0 0 1 1 1v11h-5M8 7.5h3M8 11.5h3M8 15.5h3M2.5 21h19" />
        }
        @case ('mail') { <rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3.5 7.5 8.5 6 8.5-6" /> }
        @case ('kanban') {
          <rect x="3" y="4" width="4.5" height="16" rx="1.2" /><rect x="9.75" y="4" width="4.5" height="10" rx="1.2" />
          <rect x="16.5" y="4" width="4.5" height="13" rx="1.2" />
        }
        @case ('task') { <rect x="4" y="3.5" width="16" height="17" rx="2" /><path d="m8 12 2.5 2.5L16 9M8 17.5h5" /> }
        @case ('folder') { <path d="M3 8a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8Z" /> }
        @case ('chart') { <path d="M3 20.5h18M6.5 17v-6M12 17V5M17.5 17V9" /> }
        @case ('refresh') { <path d="M20 11a8 8 0 0 0-14.3-4.5L4 8.5M4 4v4.5h4.5M4 13a8 8 0 0 0 14.3 4.5l1.7-2M20 20v-4.5h-4.5" /> }
        @case ('upload') { <path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M4 15v3.5A1.5 1.5 0 0 0 5.5 20h13a1.5 1.5 0 0 0 1.5-1.5V15" /> }
        @case ('phone') {
          <path d="M5 4h3.5l1.5 4-2.2 1.4a11 11 0 0 0 6.8 6.8L16 14l4 1.5V19a1.5 1.5 0 0 1-1.6 1.5A16.5 16.5 0 0 1 3.5 5.6 1.5 1.5 0 0 1 5 4Z" />
        }
        @case ('message') { <path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v10a1.5 1.5 0 0 1-1.5 1.5H10l-4.5 3.5V17h0A1.5 1.5 0 0 1 4 15.5v-10Z" /><path d="M8 9h8M8 12.5h5" /> }
        @case ('linkedin') { <rect x="3.5" y="3.5" width="17" height="17" rx="2.5" /><path d="M8 10.5V16M8 7.6v.1M11.5 16v-5.5M11.5 13c0-1.6 1-2.6 2.4-2.6 1.4 0 2.1.9 2.1 2.6V16" /> }
        @case ('file') { <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" /><path d="M14 3v5h5M9 13h6M9 16.5h4" /> }
        @case ('note') { <path d="M4 6h16M4 10.5h16M4 15h10M4 19.5h7" /> }
        @case ('swap') { <path d="M4 8h14M14.5 4.5 18 8l-3.5 3.5M20 16H6M9.5 12.5 6 16l3.5 3.5" /> }
        @case ('calendar') { <rect x="3.5" y="5" width="17" height="15.5" rx="2" /><path d="M3.5 10h17M8 3v4M16 3v4" /> }
        @case ('clock') { <circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12l3 2" /> }
        @case ('alert') { <path d="M10.3 4.2 2.9 17.5A2 2 0 0 0 4.6 20.5h14.8a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0Z" /><path d="M12 9.5v4M12 17v.1" /> }
        @case ('check') { <path d="m5 12.5 4.5 4.5L19 7.5" /> }
        @case ('check-circle') { <circle cx="12" cy="12" r="8.5" /><path d="m8.3 12.3 2.6 2.6 5-5.4" /> }
        @case ('x') { <path d="M6 6l12 12M18 6 6 18" /> }
        @case ('plus') { <path d="M12 5v14M5 12h14" /> }
        @case ('trash') { <path d="M4.5 7h15M10 4h4M6.5 7l.8 12a1.5 1.5 0 0 0 1.5 1.4h6.4a1.5 1.5 0 0 0 1.5-1.4l.8-12M10 11v6M14 11v6" /> }
        @case ('edit') { <path d="M4 20h4L19 9a2.1 2.1 0 0 0-4-4L4 16v4Z" /><path d="m13.5 6.5 4 4" /> }
        @case ('money') { <circle cx="12" cy="12" r="8.5" /><path d="M14.8 9.2c-.5-.9-1.6-1.4-2.8-1.4-1.6 0-2.8.8-2.8 2.1 0 2.9 5.7 1.4 5.7 4.3 0 1.3-1.3 2.1-2.9 2.1-1.3 0-2.4-.6-2.9-1.5M12 6v1.8M12 16.3V18" /> }
        @case ('trophy') { <path d="M8 4h8v5a4 4 0 0 1-8 0V4ZM8 6H4.5v1.5A3.5 3.5 0 0 0 8 11M16 6h3.5v1.5A3.5 3.5 0 0 1 16 11M12 13v4M8.5 20.5h7M9.5 20.5 10 17h4l.5 3.5" /> }
        @case ('trend-up') { <path d="m3.5 16.5 6-6 4 4 7-7.5M15 7h5.5v5.5" /> }
        @case ('activity') { <path d="M3 12h4l2.5-6 5 12 2.5-6h4" /> }
        @case ('inbox') { <path d="M3.5 13.5 6 5.5A1.5 1.5 0 0 1 7.4 4.5h9.2A1.5 1.5 0 0 1 18 5.5l2.5 8M3.5 13.5V18a1.5 1.5 0 0 0 1.5 1.5h14a1.5 1.5 0 0 0 1.5-1.5v-4.5M3.5 13.5H8l1.5 2.5h5l1.5-2.5h4.5" /> }
        @case ('sparkles') { <path d="M12 3.5 13.6 8.4 18.5 10l-4.9 1.6L12 16.5l-1.6-4.9L5.5 10l4.9-1.6L12 3.5ZM18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8.8-2.2Z" /> }
        @case ('target') { <circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r=".6" /> }
        @case ('zap') { <path d="M13 3 5 13.5h6L10 21l8-10.5h-6L13 3Z" /> }
        @case ('map-pin') { <path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11Z" /><circle cx="12" cy="10" r="2.3" /> }
        @case ('external') { <path d="M14 4h6v6M20 4l-8.5 8.5M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10" /> }
        @case ('arrow-right') { <path d="M5 12h14M13.5 6.5 19 12l-5.5 5.5" /> }
        @case ('arrow-up') { <path d="M12 19V5M6.5 10.5 12 5l5.5 5.5" /> }
        @case ('settings') { <path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2" /><circle cx="9" cy="17" r="2" /> }
        @case ('flask') { <path d="M9.5 3h5M10 3v6.2L4.6 18.4A1.7 1.7 0 0 0 6.1 21h11.8a1.7 1.7 0 0 0 1.5-2.6L14 9.2V3M7.5 15h9" /> }
        @case ('book') { <path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5v-15ZM5 19.5A1.5 1.5 0 0 0 6.5 21H19M9 7.5h6M9 11h4" /> }
        @case ('globe') { <circle cx="12" cy="12" r="8.5" /><path d="M3.5 12h17M12 3.5c2.3 2.4 3.4 5.2 3.4 8.5s-1.1 6.1-3.4 8.5c-2.3-2.4-3.4-5.2-3.4-8.5s1.1-6.1 3.4-8.5Z" /> }
        @case ('send') { <path d="M21 3 10.5 13.5M21 3l-6.5 18-4-7.5L3 9.5 21 3Z" /> }
        @case ('lock') { <rect x="4.5" y="10.5" width="15" height="10" rx="2" /><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5M12 14.5v2.5" /> }
        @case ('chevron-down') { <path d="m6 9.5 6 6 6-6" /> }
        @case ('dot') { <circle cx="12" cy="12" r="3" /> }
        @default { <circle cx="12" cy="12" r="3" /> }
      }
    </svg>
  `,
  styles: [
    `
      :host { display: inline-flex; flex-shrink: 0; line-height: 0; vertical-align: -0.15em; }
      svg { fill: none; stroke: currentColor; stroke-width: 1.75; stroke-linecap: round; stroke-linejoin: round; }
    `,
  ],
})
export class Icon {
  /** Nombre del icono (ver los @case). Uno desconocido pinta un punto. */
  @Input({ required: true }) name = '';
  /** Lado en px (por defecto 16). */
  @Input() size = 16;
  /** Texto accesible; sin él, el icono es decorativo. */
  @Input() label = '';
}
