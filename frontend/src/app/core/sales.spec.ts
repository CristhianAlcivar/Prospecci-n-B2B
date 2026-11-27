import { taskBucket } from './sales';

/** Fecha local (hora 10:00) a `days` días de hoy, en ISO. */
function inDays(days: number): string {
  const d = new Date();
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + days, 10, 0).toISOString();
}

describe('taskBucket', () => {
  it('"Esta semana" son los próximos 7 días con hoy incluido, como tasks_week del API', () => {
    expect(taskBucket(inDays(0), false)).toBe('hoy');
    expect(taskBucket(inDays(1), false)).toBe('semana');
    expect(taskBucket(inDays(6), false)).toBe('semana');
    expect(taskBucket(inDays(7), false)).toBe('despues');
  });

  it('vencidas y sin fecha', () => {
    expect(taskBucket(inDays(-1), false)).toBe('vencidas');
    expect(taskBucket(inDays(0), true)).toBe('vencidas');
    expect(taskBucket(null, false)).toBe('sin_fecha');
  });
});
