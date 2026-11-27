import {
  STAGE_KEYS,
  activityClass,
  activityIcon,
  avatarClass,
  bandClass,
  bandKey,
  bucketTone,
  outcomeClass,
  projectClass,
  scoreClass,
  scoreTone,
  stageClass,
  tierClass,
  tierTone,
} from './tones';
import { SALES_STAGES, outcomeBadge, projectBadge, stageBadge } from './sales';

describe('tones: etapas', () => {
  it('cada etapa del proceso tiene su clase stage-*', () => {
    for (const s of SALES_STAGES) expect(stageClass(s.key)).toBe(`stage-${s.key}`);
    expect(SALES_STAGES.map((s) => s.key)).toEqual([...STAGE_KEYS]);
  });
  it('una etapa desconocida o vacía queda neutra', () => {
    expect(stageClass('otra')).toBe('gray');
    expect(stageClass(null)).toBe('gray');
  });
  it('stageBadge de sales.ts usa la misma fuente', () => {
    expect(stageBadge('ganada')).toBe('stage-ganada');
    expect(stageBadge('perdida')).toBe('stage-perdida');
  });
});

describe('tones: bandas', () => {
  it('A+ lima, A cobalto, B ámbar, C pizarra; sin banda neutra', () => {
    expect(bandClass('A+')).toBe('band-aplus');
    expect(bandClass('A')).toBe('band-a');
    expect(bandClass('b')).toBe('band-b');
    expect(bandClass(' C ')).toBe('band-c');
    expect(bandClass(null)).toBe('gray');
    expect(bandClass('')).toBe('gray');
    expect(bandKey('Z')).toBeNull();
  });
});

describe('tones: puntuaciones', () => {
  it('umbrales 70 / 40', () => {
    expect(scoreTone(100)).toBe('pos');
    expect(scoreTone(70)).toBe('pos');
    expect(scoreTone(69)).toBe('warn');
    expect(scoreTone(40)).toBe('warn');
    expect(scoreTone(39)).toBe('neutral');
    expect(scoreTone(0)).toBe('neutral');
    expect(scoreTone(null)).toBeNull();
    expect(scoreClass(undefined)).toBe('gray');
  });
  it('nunca pinta en rojo una puntuación ni un nivel "alto"', () => {
    for (let s = 0; s <= 100; s++) expect(scoreTone(s)).not.toBe('neg');
    for (const t of ['alto', 'medio', 'bajo', 'hot', 'warm', 'cold', '', null]) {
      expect(tierTone(t)).not.toBe('neg');
    }
    expect(tierClass('alto')).toBe('tone-pos');
    expect(tierClass('medio')).toBe('tone-warn');
    expect(tierClass('bajo')).toBe('tone-neutral');
  });
});

describe('tones: avatares', () => {
  it('es estable y siempre da uno de los 8 tonos', () => {
    expect(avatarClass('Banco Pichincha')).toBe(avatarClass('banco pichincha '));
    const valid = STAGE_KEYS.map((k) => `av-${k}`);
    for (const n of ['', 'A', 'Produbanco', 'Corporación Favorita', null]) {
      expect(valid).toContain(avatarClass(n));
    }
  });
  it('reparte nombres distintos entre varios tonos', () => {
    const names = ['Ana', 'Luis', 'Banco Austro', 'Favorita', 'Pronaca', 'Holcim', 'Tia', 'Kfc', 'Dinners', 'Claro'];
    expect(new Set(names.map(avatarClass)).size).toBeGreaterThan(3);
  });
});

describe('tones: proceso comercial', () => {
  it('solo lo vencido es rojo en la agenda', () => {
    expect(bucketTone('vencidas')).toBe('neg');
    for (const b of ['hoy', 'semana', 'despues', 'sin_fecha']) expect(bucketTone(b)).not.toBe('neg');
  });
  it('tipos de actividad con icono y tono', () => {
    expect(activityIcon('llamada')).toBe('phone');
    expect(activityClass('reunion')).toBe('stage-reunion');
    expect(activityIcon('desconocido')).toBe('dot');
  });
  it('un resultado negativo o un proyecto perdido no son rojo', () => {
    expect(outcomeClass('negativo')).toBe('tone-neutral');
    expect(outcomeBadge('positivo')).toBe('tone-pos');
    expect(projectClass('perdido')).toBe('stage-perdida');
    expect(projectBadge('ganado')).toBe('stage-ganada');
  });
});
