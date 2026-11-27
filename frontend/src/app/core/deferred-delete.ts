import { DOCUMENT } from '@angular/common';
import { Injectable, inject } from '@angular/core';
import { NavigationStart, Router } from '@angular/router';
import { Observable, filter } from 'rxjs';

import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';
import { ToastService } from './toast.service';
import { apiError } from './util';

/** Tiempo para pulsar "Deshacer" antes de que el borrado llegue al servidor. */
export const UNDO_MS = 6000;

export interface DeferredDelete {
  /** Clave única del elemento, p. ej. `task:<id>` (las vistas la usan para ocultarlo mientras espera). */
  key: string;
  /** Texto del aviso, p. ej. "Paso eliminado". */
  message: string;
  /** Ruta del API SIN la base (p. ej. `/sales/tasks/<id>`), para el envío de emergencia al cerrar la pestaña. */
  path: string;
  /** La llamada de borrado real (se ejecuta al expirar el aviso, nunca antes). */
  commit: () => Observable<unknown>;
  /** "Deshacer" o fallo del borrado: devuelve el elemento a la vista. */
  restore: () => void;
  /** Tras confirmarse el borrado en el servidor. */
  done?: () => void;
}

/**
 * Borrado con "Deshacer" sin perder datos: la vista oculta el elemento al
 * instante, pero la llamada DELETE no sale hasta que el aviso se cierra (al
 * expirar, con la ×, o desplazado por otro aviso). "Deshacer" la cancela: el
 * servidor nunca llegó a borrar nada. Si el usuario cambia de página antes, se
 * envía en ese momento; si cierra o recarga la pestaña, se envía con
 * `fetch(..., { keepalive: true })`, que el navegador termina aunque la página muera.
 * Si el borrado falla, el elemento vuelve y se avisa del error.
 */
@Injectable({ providedIn: 'root' })
export class DeferredDeletes {
  private toast = inject(ToastService);
  private auth = inject(AuthService);
  private router = inject(Router);
  private doc = inject(DOCUMENT);

  private pending = new Map<string, { spec: DeferredDelete; toastId: number }>();

  constructor() {
    // Cambiar de pantalla (no solo de query params, p. ej. cerrar un panel lateral) envía lo pendiente.
    this.router.events
      .pipe(filter((e): e is NavigationStart => e instanceof NavigationStart))
      .subscribe((e) => {
        if (pathOf(e.url) !== pathOf(this.router.url)) this.flushAll();
      });
    this.doc.defaultView?.addEventListener('pagehide', () => this.flushOnUnload());
  }

  /** Oculta ya (lo hace quien llama) y borra al cerrarse el aviso, salvo "Deshacer". */
  schedule(spec: DeferredDelete): void {
    if (this.pending.has(spec.key)) return;
    const entry = { spec, toastId: 0 };
    this.pending.set(spec.key, entry);
    entry.toastId = this.toast.success(spec.message, {
      durationMs: UNDO_MS,
      action: { label: 'Deshacer', run: () => this.undo(spec.key) },
      onClose: (byAction) => {
        if (!byAction) this.commit(spec.key);
      },
    });
  }

  /** true mientras el borrado espera: las recargas de la vista deben seguir ocultándolo. */
  isPending(key: string): boolean {
    return this.pending.has(key);
  }

  get size(): number {
    return this.pending.size;
  }

  undo(key: string): void {
    const e = this.pending.get(key);
    if (!e) return;
    this.pending.delete(key);
    e.spec.restore();
  }

  /** Envía ya todos los borrados pendientes (y retira sus avisos). */
  flushAll(): void {
    for (const [key, e] of [...this.pending]) {
      this.commit(key);
      this.toast.dismiss(e.toastId);
    }
  }

  private commit(key: string): void {
    const e = this.pending.get(key);
    if (!e) return;
    this.pending.delete(key);
    e.spec.commit().subscribe({
      next: () => e.spec.done?.(),
      error: (err) => {
        e.spec.restore();
        this.toast.error(`No se pudo borrar: ${apiError(err)}`);
      },
    });
  }

  /** La pestaña se cierra o recarga: fetch keepalive sobrevive a la página (XHR no). */
  private flushOnUnload(): void {
    if (!this.pending.size) return;
    const token = this.auth.token;
    for (const { spec } of this.pending.values()) {
      try {
        void fetch(`${environment.apiUrl}${spec.path}`, {
          method: 'DELETE',
          keepalive: true,
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        }).catch(() => {});
      } catch {
        /* sin fetch: el elemento seguirá ahí al volver (no se pierde nada) */
      }
    }
    this.pending.clear();
  }
}

function pathOf(url: string): string {
  return url.split(/[?#]/)[0];
}
