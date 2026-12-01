import {
  COLUMNS_STORAGE_KEY,
  DEFAULT_COLUMNS,
  buildFilterPatch,
  buildIndicators,
  countriesFor,
  filterLabel,
  intEs,
  legacyChips,
  loadColumns,
  locationText,
  moneyOrDash,
  originLabel,
  pageInfo,
  quickActions,
  removePatch,
  saveColumns,
  sortPatch,
  sortedOpportunities,
  sourceUnavailable,
  visibleFilters,
  agentPhrase,
  titleCase,
  sentenceCase,
  placeText,
  uniformValue,
} from './discovery';
import { EcStateFilter } from './models';

describe('discovery: filtros', () => {
  const f = (field: string, label: string, value: EcStateFilter['value'], origin: EcStateFilter['origin'] = 'user'): EcStateFilter => ({
    field,
    label,
    value,
    origin,
    removable: true,
  });

  it('usa la etiqueta del backend y, si falta, deriva una del campo', () => {
    expect(filterLabel(f('province', 'Provincia: PICHINCHA', 'PICHINCHA'))).toBe('Provincia: PICHINCHA');
    expect(filterLabel(f('city', '', 'Quito'))).toBe('Ciudad: Quito');
    expect(filterLabel(f('has_phone', '', true))).toBe('Con teléfono');
  });

  it('describe el origen con frases simples', () => {
    expect(originLabel('user')).toContain('pediste');
    expect(originLabel('inherited')).toContain('anterior');
    expect(originLabel('default')).toContain('defecto');
  });

  it('no muestra el orden como etiqueta', () => {
    const list = [f('province', 'x', 'A'), f('order_by', 'Orden', 'priority')];
    expect(visibleFilters(list).map((x) => x.field)).toEqual(['province']);
    expect(visibleFilters(null)).toEqual([]);
  });

  it('reconstruye etiquetas de solo lectura para un backend antiguo', () => {
    const chips = legacyChips({
      q: 'bpo', province: 'GUAYAS', min_revenue: 1_000_000, max_revenue: null, min_employees: 50, max_employees: null,
      order_by: 'revenue', has_phone: true, legal_status: 'ACTIVA',
    });
    expect(chips.map((c) => c.label)).toEqual([
      'bpo', 'Provincia: GUAYAS', 'Ventas desde US$ 1.0M', 'Desde 50 empleados', 'Solo activa', 'Con teléfono',
    ]);
    expect(legacyChips(null)).toEqual([]);
  });
});

describe('discovery: parches', () => {
  it('envía solo lo que cambió y marca como quitado lo que se vació', () => {
    const current = { province: 'GUAYAS', min_revenue: 100000, has_phone: true };
    const form = { province: 'pichincha', min_revenue: null, has_phone: true, min_tier: 'alta', city: '  ' };
    expect(buildFilterPatch(current, form)).toEqual({
      set: { province: 'PICHINCHA', min_tier: 'alta' },
      remove: ['min_revenue'],
      offset: 0,
    });
  });

  it('devuelve null si no hay cambios y descarta números inválidos', () => {
    expect(buildFilterPatch({ province: 'GUAYAS' }, { province: 'guayas' })).toBeNull();
    expect(buildFilterPatch({}, { min_employees: 'abc', max_employees: -3 })).toBeNull();
  });

  it('convierte números escritos como texto y el teléfono desmarcado se quita', () => {
    expect(buildFilterPatch({ has_phone: true }, { has_phone: false, min_employees: '50' })).toEqual({
      set: { min_employees: 50 },
      remove: ['has_phone'],
      offset: 0,
    });
  });

  it('quitar o reordenar vuelve a la primera página', () => {
    expect(removePatch('city')).toEqual({ remove: ['city'], offset: 0 });
    expect(sortPatch('revenue')).toEqual({ set: { order_by: 'revenue' }, offset: 0 });
  });

  it('traduce el país elegido a códigos', () => {
    expect(countriesFor('EC')).toEqual(['EC']);
    expect(countriesFor('PE')).toEqual(['PE']);
    expect(countriesFor('ALL')).toEqual(['EC', 'PE']);
  });
});

describe('discovery: paginación y formato', () => {
  it('calcula el rango "21–40 de 1.240" y los desplazamientos', () => {
    const p = pageInfo(20, 20, 1240, 20);
    expect(p.label).toBe('21–40 de 1.240');
    expect([p.hasPrev, p.hasNext, p.prevOffset, p.nextOffset]).toEqual([true, true, 0, 40]);
  });

  it('la última página es parcial y no tiene siguiente', () => {
    const p = pageInfo(40, 20, 45, 5);
    expect(p.label).toBe('41–45 de 45');
    expect(p.hasNext).toBe(false);
  });

  it('sin resultados no inventa un rango', () => {
    const p = pageInfo(0, 20, 0, 0);
    expect(p.label).toBe('0 resultados');
    expect([p.hasPrev, p.hasNext]).toEqual([false, false]);
  });

  it('no baja de 0 al retroceder', () => {
    expect(pageInfo(10, 20, 100, 20).prevOffset).toBe(0);
  });

  it('separa miles con punto', () => {
    expect(intEs(1240)).toBe('1.240');
    expect(intEs(999)).toBe('999');
    expect(intEs(1234567)).toBe('1.234.567');
  });

  it('una cifra financiera ausente es desconocida, nunca 0', () => {
    expect(moneyOrDash(null)).toBe('—');
    expect(moneyOrDash(undefined)).toBe('—');
    expect(moneyOrDash(0)).toBe('US$ 0');
    expect(moneyOrDash(2_500_000)).toBe('US$ 2.5M');
    expect(moneyOrDash(1500, 'PEN')).toBe('S/ 2K');
  });

  it('arma la ubicación con país y sin repetir ciudad y provincia', () => {
    expect(locationText({ country: 'EC', city: 'Quito', province: 'PICHINCHA' })).toBe('Ecuador · Quito, PICHINCHA');
    expect(locationText({ city: 'LIMA', province: 'LIMA' })).toBe('LIMA');
    expect(locationText({})).toBe('—');
  });
});

describe('discovery: indicadores', () => {
  const insight = { total: 1240, with_phone: 800, high_affinity: 312, with_people: null };

  it('muestra encontradas, afinidad alta y teléfono, con su alcance', () => {
    const list = buildIndicators(1240, insight, { canPatch: true, activeFields: [] });
    expect(list.map((i) => i.key)).toEqual(['found', 'high', 'phone']);
    expect(list[1].scope).toBe('de 1.240 coincidencias');
    expect(list[1].patch).toEqual({ set: { min_tier: 'alta' }, offset: 0 });
    expect(list[2].patch).toEqual({ set: { has_phone: true }, offset: 0 });
  });

  it('no muestra responsables mientras with_people sea null', () => {
    expect(buildIndicators(10, { ...insight, with_people: null }, { canPatch: true, activeFields: [] }).some((i) => i.key === 'people')).toBe(false);
    const withPeople = buildIndicators(10, { ...insight, with_people: 0 }, { canPatch: true, activeFields: [] });
    expect(withPeople.find((i) => i.key === 'people')?.value).toBe(0);
  });

  it('sin parches en el backend los indicadores no son accionables', () => {
    const list = buildIndicators(1240, { total: 1240, with_phone: 5, high_fit: 7 }, { canPatch: false, activeFields: [] });
    expect(list.every((i) => i.patch === null)).toBe(true);
    expect(list.find((i) => i.key === 'high')?.value).toBe(7);
  });

  it('marca activo el filtro ya aplicado y permite quitarlo desde "encontradas"', () => {
    const list = buildIndicators(312, insight, { canPatch: true, activeFields: ['min_tier'] });
    expect(list.find((i) => i.key === 'high')?.active).toBe(true);
    expect(list[0].patch).toEqual({ remove: ['min_tier'], offset: 0 });
  });
});

describe('discovery: varios', () => {
  it('los accesos rápidos no incluyen "empresas similares" y aclaran los contactos', () => {
    const q = quickActions(null);
    expect(q.map((a) => a.label)).toEqual(['Buscar empresas', 'Descubrir oportunidades', 'Encontrar contactos', 'Analizar un mercado']);
    expect(q[2].hint).toContain('teléfono corporativo');
    expect(quickActions('Agentes de IA')[0].phrase).toContain('Agentes de IA');
  });

  it('traduce las claves de agente a frases simples', () => {
    expect(agentPhrase('planificador')).toBe('Interpretando búsqueda');
    expect(agentPhrase('catalogo')).toBe('Consultando empresas');
    expect(agentPhrase('puntuacion')).toBe('Evaluando oportunidades');
    expect(agentPhrase('sri')).toBe('Validando información');
    expect(agentPhrase('redactor')).toBe('Preparando resultados');
    expect(agentPhrase('otro')).toBeNull();
  });

  it('detecta la fuente no disponible por la nota de cobertura', () => {
    expect(sourceUnavailable('Aún no hay catálogo de empresas de Perú cargado.')).toBe(true);
    expect(sourceUnavailable('SuperCías no registra este sector')).toBe(false);
    expect(sourceUnavailable(null)).toBe(false);
  });

  it('ordena las oportunidades por prioridad descendente', () => {
    expect(sortedOpportunities([{ priority: 40 }, { priority: 90 }, { priority: 60 }]).map((o) => o.priority)).toEqual([90, 60, 40]);
    expect(sortedOpportunities(undefined)).toEqual([]);
  });

  it('guarda y lee las columnas, y tolera un almacenamiento roto', () => {
    const data: Record<string, string> = {};
    const store = { getItem: (k: string) => data[k] ?? null, setItem: (k: string, v: string) => void (data[k] = v) };
    expect(loadColumns(store)).toEqual(DEFAULT_COLUMNS);
    saveColumns(['revenue', 'contact'], store);
    expect(loadColumns(store)).toEqual(['revenue', 'contact']);
    data[COLUMNS_STORAGE_KEY] = '{no es json';
    expect(loadColumns(store)).toEqual(DEFAULT_COLUMNS);
    const broken = { getItem: () => { throw new Error('bloqueado'); }, setItem: () => { throw new Error('bloqueado'); } };
    expect(loadColumns(broken)).toEqual(DEFAULT_COLUMNS);
    expect(() => saveColumns(['revenue'], broken)).not.toThrow();
  });
});

describe('discovery: formato de textos del registro', () => {
  it('pasa nombres en mayúsculas a formato título y respeta siglas', () => {
    expect(titleCase('CORPORACION CFC S.A.')).toBe('Corporacion CFC S.A.');
    expect(titleCase('PROTRAMITES TRAMITES PROFESIONALES S.A.')).toBe('Protramites Tramites Profesionales S.A.');
    expect(titleCase('EQUIFAX ECUADOR C.A. BURO DE INFORMACION CREDITICIA')).toBe('Equifax Ecuador C.A. Buro de Informacion Crediticia');
    expect(titleCase('DATAEXPERTO - BURÓ DE INFORMACIÓN')).toBe('Dataexperto - Buró de Información');
    expect(titleCase('PICHINCHA')).toBe('Pichincha');
  });

  it('no toca textos que ya traen minúsculas', () => {
    expect(titleCase('Banco del Pacífico')).toBe('Banco del Pacífico');
    expect(titleCase('')).toBe('');
    expect(titleCase(null)).toBe('');
  });

  it('pone la actividad en formato oración', () => {
    expect(sentenceCase('ACTIVIDADES DE COBRO DE CANTIDADES ADEUDADAS')).toBe('Actividades de cobro de cantidades adeudadas');
    expect(sentenceCase('Ya formateado')).toBe('Ya formateado');
  });

  it('arma la ubicación sin país y sin repetir', () => {
    expect(placeText({ city: 'QUITO', province: 'PICHINCHA' })).toBe('Quito, Pichincha');
    expect(placeText({ city: 'LIMA', province: 'LIMA' })).toBe('Lima');
    expect(placeText({})).toBe('—');
  });

  it('detecta valores comunes a todas las filas desde 3 filas', () => {
    const rows = [{ p: 'A' }, { p: 'A' }, { p: 'A' }];
    expect(uniformValue(rows, (r) => r.p)).toBe('A');
    expect(uniformValue(rows.slice(0, 2), (r) => r.p)).toBeNull();
    expect(uniformValue([...rows, { p: 'B' }], (r) => r.p)).toBeNull();
    expect(uniformValue([{ p: null }, { p: null }, { p: null }], (r) => r.p)).toBeNull();
  });
});
