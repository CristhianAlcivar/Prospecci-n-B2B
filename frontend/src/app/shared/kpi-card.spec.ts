import { parseCount } from './kpi-card';

describe('KpiCard: parseCount', () => {
  it('anima enteros y conserva prefijo, sufijo y separador', () => {
    const p = parseCount('$12.500')!;
    expect(p.n).toBe(12500);
    expect(p.format(1234)).toBe('$1.234');
    expect(p.format(0)).toBe('$0');
    expect(parseCount(7)!.format(3)).toBe('3');
    expect(parseCount('$0')!.n).toBe(0);
  });
  it('deja tal cual lo que no es un entero simple', () => {
    expect(parseCount('3,5 %')).toBeNull();
    expect(parseCount(2.5)).toBeNull();
    expect(parseCount('—')).toBeNull();
    expect(parseCount('')).toBeNull();
  });
});
