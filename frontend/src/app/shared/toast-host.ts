import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';

import { ToastService } from '../core/toast.service';

/**
 * Pila de avisos globales. Dos regiones siempre presentes (las regiones live
 * deben existir antes de recibir contenido): "polite" para éxito/info y
 * "assertive" para errores. Nunca roba el foco; ratón o foco encima pausan el cierre.
 */
@Component({
  selector: 'app-toast-host',
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="toast-stack">
      <div class="toast-region" role="status" aria-live="polite" aria-relevant="additions text">
        @for (t of polite(); track t.id) {
          <div
            class="toast"
            [class.leaving]="t.leaving"
            [attr.data-kind]="t.kind"
            (mouseenter)="svc.pause(t.id)"
            (mouseleave)="svc.resume(t.id)"
            (focusin)="svc.pause(t.id)"
            (focusout)="svc.resume(t.id)"
          >
            <span class="toast-bar" aria-hidden="true"></span>
            <span class="toast-msg">{{ t.message }}</span>
            @if (t.action; as a) {
              <button type="button" class="toast-action" (click)="svc.runAction(t.id)">{{ a.label }}</button>
            }
            <button type="button" class="toast-close" aria-label="Cerrar aviso" (click)="svc.dismiss(t.id)">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
            </button>
          </div>
        }
      </div>
      <div class="toast-region" role="alert" aria-live="assertive" aria-atomic="false">
        @for (t of assertive(); track t.id) {
          <div
            class="toast"
            [class.leaving]="t.leaving"
            data-kind="error"
            (mouseenter)="svc.pause(t.id)"
            (mouseleave)="svc.resume(t.id)"
            (focusin)="svc.pause(t.id)"
            (focusout)="svc.resume(t.id)"
          >
            <span class="toast-bar" aria-hidden="true"></span>
            <span class="toast-msg">{{ t.message }}</span>
            @if (t.action; as a) {
              <button type="button" class="toast-action" (click)="svc.runAction(t.id)">{{ a.label }}</button>
            }
            <button type="button" class="toast-close" aria-label="Cerrar aviso" (click)="svc.dismiss(t.id)">
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
            </button>
          </div>
        }
      </div>
    </div>
  `,
  styles: `
    .toast-stack {
      position: fixed;
      right: 20px;
      bottom: 20px;
      z-index: 80;
      display: flex;
      flex-direction: column;
      gap: 8px;
      width: min(380px, calc(100vw - 32px));
      pointer-events: none;
    }
    .toast-region {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .toast {
      pointer-events: auto;
      position: relative;
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 10px 8px 10px 12px;
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 12px;
      box-shadow: var(--shadow-lg);
      font-size: var(--fs-base);
      line-height: 1.4;
      animation: toast-in 200ms var(--ease-out) both;
    }
    .toast.leaving {
      animation: toast-out 150ms ease-in forwards;
    }
    /* chip de icono con el tono del aviso (el glifo va por CSS: info / ✓ / !) */
    .toast-bar {
      flex-shrink: 0;
      width: 28px;
      height: 28px;
      display: grid;
      place-items: center;
      border-radius: var(--radius-md);
      font: 700 var(--fs-sm) / 1 var(--font-display);
      color: var(--info);
      background: var(--info-bg);
      box-shadow: inset 0 0 0 1px var(--info-border);
    }
    .toast-bar::before {
      content: 'i';
    }
    .toast[data-kind='success'] .toast-bar {
      color: var(--pos);
      background: var(--pos-bg);
      box-shadow: inset 0 0 0 1px var(--pos-border);
    }
    .toast[data-kind='success'] .toast-bar::before {
      content: '✓';
    }
    .toast[data-kind='error'] .toast-bar {
      color: var(--neg);
      background: var(--neg-bg);
      box-shadow: inset 0 0 0 1px var(--neg-border);
    }
    .toast[data-kind='error'] .toast-bar::before {
      content: '!';
    }
    .toast-msg {
      flex: 1;
      min-width: 0;
      overflow-wrap: anywhere;
    }
    .toast-action {
      flex-shrink: 0;
      background: transparent;
      border: 0;
      padding: 4px 8px;
      border-radius: var(--radius-sm);
      color: var(--ai-ink);
      font-weight: 600;
      cursor: pointer;
    }
    .toast-action:hover {
      background: var(--ai-soft);
    }
    .toast-close {
      flex-shrink: 0;
      width: 28px;
      height: 28px;
      display: grid;
      place-items: center;
      background: transparent;
      border: 0;
      border-radius: var(--radius-sm);
      color: var(--muted);
      cursor: pointer;
    }
    .toast-close:hover {
      background: var(--surface-3);
      color: var(--text);
    }
    .toast-close svg {
      width: 14px;
      height: 14px;
      fill: none;
      stroke: currentColor;
      stroke-width: 2;
      stroke-linecap: round;
    }
    .toast-action,
    .toast-close {
      transition: background var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease);
    }
    .toast-action:focus-visible,
    .toast-close:focus-visible {
      outline: none;
      box-shadow: 0 0 0 3px var(--focus);
    }
    @keyframes toast-in {
      from {
        opacity: 0;
        transform: translateY(8px);
      }
      to {
        opacity: 1;
        transform: none;
      }
    }
    @keyframes toast-out {
      from {
        opacity: 1;
        transform: none;
      }
      to {
        opacity: 0;
        transform: translateY(4px);
      }
    }
    @media (max-width: 640px) {
      .toast-stack {
        right: 16px;
        left: 16px;
        bottom: 16px;
        width: auto;
      }
    }
    @media (prefers-reduced-motion: reduce) {
      .toast,
      .toast.leaving {
        animation: none;
      }
      .toast.leaving {
        opacity: 0;
      }
    }
  `,
})
export class ToastHost {
  protected svc = inject(ToastService);
  protected polite = computed(() => this.svc.toasts().filter((t) => t.kind !== 'error'));
  protected assertive = computed(() => this.svc.toasts().filter((t) => t.kind === 'error'));
}
