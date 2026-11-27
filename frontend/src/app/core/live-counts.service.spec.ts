import { changedBadgeKeys, computeNavBadges } from './live-counts.service';

describe('computeNavBadges', () => {
  it('sin datos no hay píldoras', () => {
    expect(computeNavBadges({})).toEqual({});
    expect(
      computeNavBadges({
        summary: { tasks_overdue: 0, tasks_today: 0 },
        stats: { pending_drafts: 0 },
        digest: { totals: { 'A+': 0 } },
        runs: [{ status: 'succeeded' }],
      }),
    ).toEqual({});
  });

  it('Seguimiento suma vencidas + hoy, en peligro si hay vencidas', () => {
    const b = computeNavBadges({ summary: { tasks_overdue: 1, tasks_today: 2 } })['/seguimiento'];
    expect(b.count).toBe(3);
    expect(b.tone).toBe('danger');
    expect(b.label).toBe('3 pasos pendientes, 1 vencido');
  });

  it('Seguimiento es neutro si solo hay de hoy y singulariza', () => {
    const b = computeNavBadges({ summary: { tasks_overdue: 0, tasks_today: 1 } })['/seguimiento'];
    expect(b.tone).toBe('neutral');
    expect(b.label).toBe('1 paso pendiente');
  });

  it('Mensajes, Prioridades (A+) y Ejecuciones (running/pending)', () => {
    const b = computeNavBadges({
      stats: { pending_drafts: 4 },
      digest: { totals: { 'A+': 2, A: 9 } },
      runs: [{ status: 'running' }, { status: 'pending' }, { status: 'succeeded' }, { status: 'failed' }],
    });
    expect(b['/messages'].count).toBe(4);
    expect(b['/messages'].label).toBe('4 mensajes pendientes de aprobar');
    expect(b['/prioridades'].count).toBe(2);
    expect(b['/prioridades'].label).toBe('2 cuentas A+ para trabajar esta semana');
    expect(b['/agent-runs'].count).toBe(2);
    expect(b['/agent-runs'].dot).toBeTrue();
  });

  it('changedBadgeKeys detecta altas, bajas y cambios de valor', () => {
    const a = computeNavBadges({ summary: { tasks_overdue: 1, tasks_today: 0 }, stats: { pending_drafts: 2 } });
    const c = computeNavBadges({ summary: { tasks_overdue: 0, tasks_today: 0 }, stats: { pending_drafts: 2 } });
    expect(changedBadgeKeys(a, c)).toEqual(['/seguimiento']);
    expect(changedBadgeKeys(a, a)).toEqual([]);
  });
});
