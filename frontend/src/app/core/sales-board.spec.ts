import { AccountCard } from './models';
import {
  STAGE_STALE_DAYS,
  filterAccounts,
  funnel,
  isUntouched,
  matchesQuick,
  sortAccounts,
  staleLevel,
  suggestStart,
  urgencyRank,
} from './sales-board';

const NOW = new Date(2026, 10, 17, 12, 0).getTime(); // 17/11/2026 12:00 local
const at = (days: number, hour = 12) => {
  const d = new Date(NOW);
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + days, hour, 0).toISOString();
};

function card(p: Partial<AccountCard> & { name: string }): AccountCard {
  return {
    company_id: p.name,
    domain: `${p.name.toLowerCase()}.ec`,
    industry: null,
    sales_stage: 'descubrimiento',
    stage_changed_at: null,
    days_in_stage: 0,
    lost_reason: '',
    fit_score: null,
    contacted_at: null,
    last_activity_at: null,
    last_activity_summary: null,
    next_task: null,
    pending_tasks: 0,
    overdue_tasks: 0,
    open_projects: 0,
    pipeline_amount: 0,
    ...p,
  };
}
const task = (days: number, overdue = false) => ({ id: 't', title: 'Paso', due_at: at(days), overdue });
const names = (l: AccountCard[]) => l.map((a) => a.name);

describe('staleLevel (umbral por etapa)', () => {
  it('avisa al llegar al umbral y marca crítico al doble', () => {
    const lim = STAGE_STALE_DAYS['contacto'];
    expect(staleLevel({ sales_stage: 'contacto', days_in_stage: lim - 1 })).toBe('ok');
    expect(staleLevel({ sales_stage: 'contacto', days_in_stage: lim })).toBe('warn');
    expect(staleLevel({ sales_stage: 'contacto', days_in_stage: lim * 2 })).toBe('late');
  });
  it('las etapas cerradas no envejecen', () => {
    expect(staleLevel({ sales_stage: 'ganada', days_in_stage: 400 })).toBe('ok');
    expect(staleLevel({ sales_stage: 'perdida', days_in_stage: 400 })).toBe('ok');
  });
  it('todas las etapas abiertas tienen umbral', () => {
    for (const k of ['descubrimiento', 'calificacion', 'contacto', 'reunion', 'propuesta', 'negociacion']) {
      expect(STAGE_STALE_DAYS[k]).toBeGreaterThan(0);
    }
  });
});

describe('filtros rápidos', () => {
  const late = card({ name: 'Late', next_task: task(-1, true), overdue_tasks: 1, last_activity_at: at(-1) });
  const none = card({ name: 'None', last_activity_at: at(-20) });
  const wonNone = card({ name: 'Won', sales_stage: 'ganada' });
  const proj = card({ name: 'Proj', open_projects: 2, next_task: task(3), last_activity_at: at(-2) });

  it('vencidos / sin paso / inactiva / proyectos', () => {
    expect(matchesQuick(late, 'vencidos', NOW)).toBeTrue();
    expect(matchesQuick(none, 'vencidos', NOW)).toBeFalse();
    expect(matchesQuick(none, 'sin_paso', NOW)).toBeTrue();
    expect(matchesQuick(wonNone, 'sin_paso', NOW)).withContext('cerrada no pide paso').toBeFalse();
    expect(matchesQuick(none, 'inactiva', NOW)).toBeTrue();
    expect(matchesQuick(card({ name: 'Nunca' }), 'inactiva', NOW)).withContext('sin actividad nunca').toBeTrue();
    expect(matchesQuick(late, 'inactiva', NOW)).toBeFalse();
    expect(matchesQuick(wonNone, 'inactiva', NOW)).toBeFalse();
    expect(matchesQuick(proj, 'proyectos', NOW)).toBeTrue();
    expect(matchesQuick(late, 'proyectos', NOW)).toBeFalse();
  });

  it('se combinan con Y entre sí, con la etapa y con la búsqueda (sin tildes)', () => {
    const all = [late, none, wonNone, proj, card({ name: 'Señal Bánco', industry: 'Banca', open_projects: 1 })];
    expect(names(filterAccounts(all, { quick: ['sin_paso', 'inactiva'] }, NOW))).toEqual(['None', 'Señal Bánco']);
    expect(names(filterAccounts(all, { quick: ['proyectos'], search: 'banco' }, NOW))).toEqual(['Señal Bánco']);
    expect(names(filterAccounts(all, { stage: 'ganada' }, NOW))).toEqual(['Won']);
    expect(filterAccounts(all, {}, NOW).length).toBe(5);
  });
});

describe('sortAccounts', () => {
  const a = card({ name: 'A', next_task: task(5), days_in_stage: 3, pipeline_amount: 100, last_activity_at: at(-3) });
  const b = card({ name: 'B', next_task: task(-2, true), overdue_tasks: 1, days_in_stage: 1, last_activity_at: at(-10) });
  const c = card({ name: 'C', days_in_stage: 30, pipeline_amount: 5000 });
  const d = card({ name: 'D', next_task: task(0, false), days_in_stage: 2, last_activity_at: at(0, 9) });
  const w = card({ name: 'W', sales_stage: 'ganada', pipeline_amount: 9000, days_in_stage: 90 });
  const list = [a, b, c, d, w];

  it('urgencia: vencida, hoy, sin paso, futura, cerrada', () => {
    expect(urgencyRank(b, NOW)).toBe(0);
    expect(urgencyRank(d, NOW)).toBe(1);
    expect(urgencyRank(c, NOW)).toBe(2);
    expect(urgencyRank(a, NOW)).toBe(3);
    expect(urgencyRank(w, NOW)).toBe(4);
    expect(names(sortAccounts(list, 'urgencia', NOW))).toEqual(['B', 'D', 'C', 'A', 'W']);
  });
  it('última actividad (sin actividad al final), monto y días en etapa', () => {
    expect(names(sortAccounts(list, 'actividad', NOW))).toEqual(['D', 'A', 'B', 'C', 'W']);
    expect(names(sortAccounts(list, 'monto', NOW))).toEqual(['W', 'C', 'A', 'B', 'D']);
    expect(names(sortAccounts(list, 'dias', NOW))).toEqual(['W', 'C', 'A', 'D', 'B']);
  });
  it('no muta la entrada', () => {
    const copy = [...list];
    sortAccounts(list, 'monto', NOW);
    expect(list).toEqual(copy);
  });
});

describe('embudo y estado vacío', () => {
  it('cuenta, suma y escala respecto a la etapa con más cuentas', () => {
    const f = funnel([
      card({ name: 'a', pipeline_amount: 10 }),
      card({ name: 'b', pipeline_amount: 5 }),
      card({ name: 'c', sales_stage: 'propuesta', pipeline_amount: 7 }),
    ]);
    expect(f.length).toBe(8);
    expect(f[0]).toEqual(jasmine.objectContaining({ key: 'descubrimiento', count: 2, amount: 15, pct: 100 }));
    expect(f.find((s) => s.key === 'propuesta')).toEqual(jasmine.objectContaining({ count: 1, pct: 50 }));
    expect(f.find((s) => s.key === 'ganada')).toEqual(jasmine.objectContaining({ count: 0, pct: 0, closed: true }));
    expect(funnel([]).every((s) => s.pct === 0)).toBeTrue();
  });
  it('isUntouched y cuenta sugerida para empezar', () => {
    const x = card({ name: 'X', fit_score: 40 });
    const y = card({ name: 'Y', fit_score: 90 });
    const z = card({ name: 'Z', sales_stage: 'ganada', fit_score: 99 });
    expect(isUntouched([x, y])).toBeTrue();
    expect(isUntouched([])).toBeFalse();
    expect(isUntouched([x, { ...y, last_activity_at: at(-1) }])).toBeFalse();
    expect(suggestStart([x, y, z])?.name).toBe('Y');
    expect(suggestStart([z])).toBeNull();
  });
});
