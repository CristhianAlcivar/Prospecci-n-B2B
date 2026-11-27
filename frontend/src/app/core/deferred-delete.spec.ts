import { provideHttpClient } from '@angular/common/http';
import { TestBed, fakeAsync, tick } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Observable, of, throwError } from 'rxjs';

import { DeferredDelete, DeferredDeletes, UNDO_MS } from './deferred-delete';
import { TOAST_LEAVE_MS, ToastService } from './toast.service';

describe('DeferredDeletes (borrado con "Deshacer")', () => {
  let svc: DeferredDeletes;
  let toast: ToastService;
  let log: string[];

  const spec = (key: string, commit: () => Observable<unknown> = () => of(null)): DeferredDelete => ({
    key,
    message: `${key} eliminado`,
    path: `/x/${key}`,
    commit: () => {
      log.push(`commit:${key}`);
      return commit();
    },
    restore: () => log.push(`restore:${key}`),
    done: () => log.push(`done:${key}`),
  });

  beforeEach(() => {
    TestBed.configureTestingModule({ providers: [provideRouter([]), provideHttpClient()] });
    svc = TestBed.inject(DeferredDeletes);
    toast = TestBed.inject(ToastService);
    log = [];
  });

  it('no borra nada hasta que expira el aviso; luego borra una vez', fakeAsync(() => {
    svc.schedule(spec('a'));
    expect(svc.isPending('a')).toBeTrue();
    expect(toast.toasts()[0].message).toBe('a eliminado');
    expect(toast.toasts()[0].action?.label).toBe('Deshacer');
    tick(UNDO_MS - 1);
    expect(log).toEqual([]);
    tick(1 + TOAST_LEAVE_MS);
    expect(log).toEqual(['commit:a', 'done:a']);
    expect(svc.isPending('a')).toBeFalse();
  }));

  it('"Deshacer" cancela el borrado: el servidor nunca recibe la llamada', fakeAsync(() => {
    svc.schedule(spec('a'));
    toast.runAction(toast.toasts()[0].id);
    tick(UNDO_MS + TOAST_LEAVE_MS);
    expect(log).toEqual(['restore:a']);
    expect(svc.size).toBe(0);
  }));

  it('cerrar el aviso con la × confirma el borrado', fakeAsync(() => {
    svc.schedule(spec('a'));
    toast.dismiss(toast.toasts()[0].id);
    expect(log).toEqual(['commit:a', 'done:a']);
    tick(TOAST_LEAVE_MS);
  }));

  it('si el borrado falla, el elemento vuelve y se avisa del error', fakeAsync(() => {
    svc.schedule(spec('a', () => throwError(() => ({ error: { detail: 'Caído' } }))));
    tick(UNDO_MS);
    expect(log).toEqual(['commit:a', 'restore:a']);
    const err = toast.toasts().find((t) => t.kind === 'error');
    expect(err?.message).toBe('No se pudo borrar: Caído');
    tick(10_000);
  }));

  it('flushAll envía ya todo lo pendiente y retira sus avisos (salir de la página)', fakeAsync(() => {
    svc.schedule(spec('a'));
    svc.schedule(spec('b'));
    svc.flushAll();
    expect(log).toEqual(['commit:a', 'done:a', 'commit:b', 'done:b']);
    tick(TOAST_LEAVE_MS);
    expect(toast.toasts().length).toBe(0);
    tick(UNDO_MS);
    expect(log.length).toBe(4); // la expiración posterior no repite nada
  }));

  it('la misma clave dos veces se programa una sola vez', fakeAsync(() => {
    svc.schedule(spec('a'));
    svc.schedule(spec('a'));
    expect(toast.toasts().length).toBe(1);
    tick(UNDO_MS + TOAST_LEAVE_MS);
    expect(log).toEqual(['commit:a', 'done:a']);
  }));
});
