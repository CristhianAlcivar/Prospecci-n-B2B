import { fakeAsync, tick } from '@angular/core/testing';

import { TOAST_ERROR_MS, TOAST_LEAVE_MS, TOAST_MS, ToastService } from './toast.service';

describe('ToastService', () => {
  let svc: ToastService;
  beforeEach(() => (svc = new ToastService()));

  it('apila avisos con su tipo y mensaje', () => {
    svc.success('Guardado');
    svc.error('Falló');
    expect(svc.toasts().map((t) => [t.kind, t.message])).toEqual([
      ['success', 'Guardado'],
      ['error', 'Falló'],
    ]);
  });

  it('se cierra solo a los 4 s (info/éxito) y a los 7 s (error)', fakeAsync(() => {
    svc.info('a');
    svc.error('b');
    tick(TOAST_MS + TOAST_LEAVE_MS);
    expect(svc.toasts().map((t) => t.message)).toEqual(['b']);
    tick(TOAST_ERROR_MS - TOAST_MS);
    expect(svc.toasts().length).toBe(0);
  }));

  it('mantiene como máximo 3 visibles: el más antiguo sale', fakeAsync(() => {
    ['1', '2', '3', '4'].forEach((m) => svc.info(m));
    tick(TOAST_LEAVE_MS);
    expect(svc.toasts().map((t) => t.message)).toEqual(['2', '3', '4']);
    tick(TOAST_MS + TOAST_LEAVE_MS);
  }));

  it('el cierre manual marca "leaving" y retira tras la animación', fakeAsync(() => {
    const id = svc.info('x');
    svc.dismiss(id);
    expect(svc.toasts()[0].leaving).toBeTrue();
    tick(TOAST_LEAVE_MS);
    expect(svc.toasts().length).toBe(0);
  }));

  it('pause congela el auto-cierre y resume lo reanuda', fakeAsync(() => {
    const id = svc.info('x');
    tick(3000);
    svc.pause(id);
    tick(10_000);
    expect(svc.toasts().length).toBe(1);
    svc.resume(id);
    tick(1000 + TOAST_LEAVE_MS);
    expect(svc.toasts().length).toBe(0);
  }));

  it('la acción "Deshacer" ejecuta el callback y cierra el aviso', fakeAsync(() => {
    let undone = 0;
    const id = svc.success('Borrada', { action: { label: 'Deshacer', run: () => undone++ } });
    svc.runAction(id);
    tick(TOAST_LEAVE_MS);
    expect(undone).toBe(1);
    expect(svc.toasts().length).toBe(0);
  }));

  it('durationMs: 0 no cierra solo', fakeAsync(() => {
    svc.info('fijo', { durationMs: 0 });
    tick(60_000);
    expect(svc.toasts().length).toBe(1);
    svc.clear();
    tick(TOAST_LEAVE_MS);
  }));

  it('onClose se llama una sola vez y dice si fue por la acción', fakeAsync(() => {
    const seen: boolean[] = [];
    svc.success('a', { onClose: (b) => seen.push(b) }); // expira
    const x = svc.success('b', { onClose: (b) => seen.push(b) });
    svc.dismiss(x); // ×
    svc.dismiss(x); // repetido: no vuelve a llamar
    const y = svc.success('c', { action: { label: 'Deshacer', run: () => {} }, onClose: (b) => seen.push(b) });
    svc.runAction(y);
    svc.runAction(y); // la acción no se ejecuta dos veces
    tick(TOAST_MS + TOAST_LEAVE_MS);
    expect(seen).toEqual([false, true, false]);
  }));

  it('onClose también al ser desplazado por un 4.º aviso', fakeAsync(() => {
    let closed = 0;
    svc.info('1', { onClose: () => closed++ });
    ['2', '3', '4'].forEach((m) => svc.info(m));
    expect(closed).toBe(1);
    tick(TOAST_MS + TOAST_LEAVE_MS);
  }));
});
