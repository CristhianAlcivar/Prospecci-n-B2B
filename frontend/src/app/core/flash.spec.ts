import { fakeAsync, tick } from '@angular/core/testing';

import { FLASH_MS, Flash, changedIds } from './flash';

describe('Flash', () => {
  it('marca una vez y se apaga sola', fakeAsync(() => {
    const f = new Flash();
    f.mark('a', null, undefined);
    expect(f.has('a')).toBeTrue();
    expect(f.has(null)).toBeFalse();
    tick(FLASH_MS);
    expect(f.has('a')).toBeFalse();
  }));

  it('volver a marcar alarga el destello', fakeAsync(() => {
    const f = new Flash();
    f.mark('a');
    tick(FLASH_MS - 100);
    f.mark('a');
    tick(200);
    expect(f.has('a')).toBeTrue();
    tick(FLASH_MS);
    expect(f.has('a')).toBeFalse();
  }));
});

describe('changedIds', () => {
  it('devuelve los nuevos y los cambiados, no los iguales ni los quitados', () => {
    const prev = [{ id: '1', v: 1 }, { id: '2', v: 2 }, { id: '3', v: 3 }];
    const next = [{ id: '1', v: 1 }, { id: '2', v: 9 }, { id: '4', v: 4 }];
    expect(changedIds(prev, next)).toEqual(['2', '4']);
  });
});
