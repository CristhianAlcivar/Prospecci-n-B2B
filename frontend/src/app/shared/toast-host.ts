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
      gap: 10px;
      padding: 11px 8px 11px 16px;
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      box-shadow: var(--shadow-lg);
      font-size: var(--fs-base);
      line-height: 1.35;
      animation: toast-in 200ms var(--ease) both;
    }
    .toast.leaving {
      animation: toast-out 150ms ease-in forwards;
    }
    .toast-bar {
      position: absolute;
      left: 0;
      top: 8px;
      bottom: 8px;
      width: 3px;
      border-radius: 0 3px 3px 0;
      background: var(--info, #2563eb);
    }
    .toast[data-kind='success'] .toast-bar {
      background: var(--pos, #15803d);
    }
    .toast[data-kind='error'] .toast-bar {
      background: var(--neg, #dc2626);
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
      color: var(--primary);
      font-weight: 650;
      cursor: pointer;
    }
    .toast-action:hover {
      background: var(--primary-soft);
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
