import { Injectable, signal } from '@angular/core';

/**
 * Avisos globales (toasts). Se muestran en `<app-toast-host>` (montado una vez en app.html).
 *
 * API pública (inyectar `ToastService`):
 *   success(message: string, opts?: ToastOptions): number
 *   error(message: string, opts?: ToastOptions): number   // se anuncia "assertive", dura ~7 s
 *   info(message: string, opts?: ToastOptions): number
 *   show(kind: ToastKind, message: string, opts?: ToastOptions): number
 *   dismiss(id: number): void        // cierre manual (con animación de salida)
 *   clear(): void
 * ToastOptions: { action?: { label: string; run: () => void }; durationMs?: number;
 *                 onClose?: (byAction: boolean) => void }
 *   onClose se llama UNA vez al cerrarse el aviso por cualquier motivo (tiempo, ×, desplazado
 *   por otro, clear); byAction = true si se cerró porque se pulsó su acción.
 *   p. ej. toast.success('Tarea eliminada', { action: { label: 'Deshacer', run: () => restaurar() } })
 * Todos devuelven el id del aviso. Máximo 3 visibles (al llegar un 4.º se cierra el más antiguo).
 * El auto-cierre se pausa con ratón/foco encima. durationMs: 0 = no se cierra solo.
 */
export type ToastKind = 'success' | 'error' | 'info';

export interface ToastAction {
  label: string;
  run: () => void;
}

export interface ToastOptions {
  action?: ToastAction;
  durationMs?: number;
  /** Se llama una sola vez al cerrarse; `byAction` = se pulsó su acción. */
  onClose?: (byAction: boolean) => void;
}

export interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
  action?: ToastAction;
  /** true durante la animación de salida (150 ms). */
  leaving: boolean;
}

export const TOAST_MAX = 3;
export const TOAST_MS = 4000;
export const TOAST_ERROR_MS = 7000;
export const TOAST_LEAVE_MS = 150;

interface Timer {
  handle: ReturnType<typeof setTimeout> | null;
  remaining: number;
  startedAt: number;
}

@Injectable({ providedIn: 'root' })
export class ToastService {
  private _toasts = signal<Toast[]>([]);
  readonly toasts = this._toasts.asReadonly();

  private nextId = 1;
  private timers = new Map<number, Timer>();
  private closers = new Map<number, (byAction: boolean) => void>();

  success(message: string, opts?: ToastOptions): number {
    return this.show('success', message, opts);
  }
  error(message: string, opts?: ToastOptions): number {
    return this.show('error', message, opts);
  }
  info(message: string, opts?: ToastOptions): number {
    return this.show('info', message, opts);
  }

  show(kind: ToastKind, message: string, opts: ToastOptions = {}): number {
    const id = this.nextId++;
    const toast: Toast = { id, kind, message, action: opts.action, leaving: false };
    if (opts.onClose) this.closers.set(id, opts.onClose);
    // Tope de 3: los visibles más antiguos salen para dejar sitio.
    const live = this._toasts().filter((t) => !t.leaving);
    const overflow = live.length + 1 - TOAST_MAX;
    this._toasts.update((list) => [...list, toast]);
    for (const old of live.slice(0, Math.max(0, overflow))) this.dismiss(old.id);
    const ms = opts.durationMs ?? (kind === 'error' ? TOAST_ERROR_MS : TOAST_MS);
    if (ms > 0) this.arm(id, ms);
    return id;
  }

  dismiss(id: number): void {
    this.close(id, false);
  }

  clear(): void {
    for (const t of this._toasts()) this.dismiss(t.id);
  }

  /** Ratón o foco encima: congela la cuenta atrás. */
  pause(id: number): void {
    const t = this.timers.get(id);
    if (!t || t.handle === null) return;
    clearTimeout(t.handle);
    t.handle = null;
    t.remaining = Math.max(0, t.remaining - (Date.now() - t.startedAt));
  }

  /** Reanuda con el tiempo que quedaba (mínimo 1 s para que se pueda leer). */
  resume(id: number): void {
    const t = this.timers.get(id);
    if (!t || t.handle !== null) return;
    this.start(id, t, Math.max(1000, t.remaining));
  }

  /** Ejecuta la acción ("Deshacer") y cierra el aviso. */
  runAction(id: number): void {
    const t = this._toasts().find((x) => x.id === id);
    if (!t || t.leaving) return;
    t.action?.run();
    this.close(id, true);
  }

  private close(id: number, byAction: boolean): void {
    const t = this._toasts().find((x) => x.id === id);
    if (!t || t.leaving) return;
    this.disarm(id);
    const onClose = this.closers.get(id);
    this.closers.delete(id);
    this._toasts.update((list) => list.map((x) => (x.id === id ? { ...x, leaving: true } : x)));
    setTimeout(() => this._toasts.update((list) => list.filter((x) => x.id !== id)), TOAST_LEAVE_MS);
    onClose?.(byAction);
  }

  private arm(id: number, ms: number): void {
    const t: Timer = { handle: null, remaining: ms, startedAt: 0 };
    this.timers.set(id, t);
    this.start(id, t, ms);
  }

  private start(id: number, t: Timer, ms: number): void {
    t.remaining = ms;
    t.startedAt = Date.now();
    t.handle = setTimeout(() => this.dismiss(id), ms);
  }

  private disarm(id: number): void {
    const t = this.timers.get(id);
    if (t?.handle != null) clearTimeout(t.handle);
    this.timers.delete(id);
  }
}
