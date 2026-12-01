import { EcAppliedFilter, EcChatPatch, EcStateFilter, FilterOrigin } from './models';

/**
 * Lógica pura del módulo de descubrimiento (pantalla /buscar): etiquetas de
 * filtros, paginación, construcción del `patch` y formato de cifras. Sin
 * Angular ni red, para poder probarla sola.
 */

// --- País ------------------------------------------------------------------------

export type CountryChoice = 'EC' | 'PE' | 'ALL';

export const COUNTRY_CHOICES: { key: CountryChoice; label: string }[] = [
  { key: 'EC', label: 'Ecuador' },
  { key: 'PE', label: 'Perú' },
  { key: 'ALL', label: 'Ambos' },
];

/** Códigos de país que se envían en `context.countries`. */
export function countriesFor(choice: CountryChoice): string[] {
  return choice === 'ALL' ? ['EC', 'PE'] : [choice];
}

export function countryName(code: string | null | undefined): string {
  return code === 'PE' ? 'Perú' : code === 'EC' ? 'Ecuador' : '';
}

// --- Etiquetas de filtros --------------------------------------------------------

const FIELD_LABELS: Record<string, string> = {
  q: 'Texto',
  sector: 'Sector',
  country: 'País',
  province: 'Provincia',
  city: 'Ciudad',
  legal_status: 'Situación legal',
  has_phone: 'Con teléfono',
  min_revenue: 'Ventas desde',
  max_revenue: 'Ventas hasta',
  min_employees: 'Empleados desde',
  max_employees: 'Empleados hasta',
  product: 'Solución',
  min_tier: 'Afinidad mínima',
  order_by: 'Orden',
  exclude_defunct: 'Sin empresas en liquidación',
};

export const ORIGIN_LABEL: Record<FilterOrigin, string> = {
  user: 'Lo pediste tú',
  inherited: 'Heredado de la búsqueda anterior',
  default: 'Aplicado por defecto',
};

export function originLabel(origin: FilterOrigin | string | undefined): string {
  return ORIGIN_LABEL[(origin as FilterOrigin) ?? 'user'] ?? ORIGIN_LABEL.user;
}

/** Texto de una etiqueta eliminable: el del backend o, si falta, uno derivado del campo. */
export function filterLabel(f: Pick<EcStateFilter, 'field' | 'label' | 'value'>): string {
  const given = (f.label ?? '').trim();
  if (given) return given;
  const name = FIELD_LABELS[f.field] ?? f.field;
  if (typeof f.value === 'boolean') return f.value ? name : `${name}: no`;
  if (f.value === null || f.value === undefined || f.value === '') return name;
  return `${name}: ${f.value}`;
}

/** Los filtros que la tabla muestra como etiquetas (el orden es un criterio, no un filtro). */
export function visibleFilters(filters: EcStateFilter[] | null | undefined): EcStateFilter[] {
  return (filters ?? []).filter((f) => f.field !== 'order_by');
}

/** Etiquetas de solo lectura para un backend antiguo que no envía `state`. */
export function legacyChips(f: EcAppliedFilter | null | undefined): { key: string; label: string; hint?: string }[] {
  if (!f) return [];
  const chips: { key: string; label: string; hint?: string }[] = [];
  if (f.sector_label) chips.push({ key: 'sector', label: f.sector_label, hint: 'Filtrado por el código oficial de actividad (CIIU)' });
  if (f.q) chips.push({ key: 'q', label: f.q });
  if (f.province) chips.push({ key: 'province', label: `Provincia: ${f.province}` });
  if (f.city) chips.push({ key: 'city', label: `Ciudad: ${f.city}` });
  if (f.min_revenue) chips.push({ key: 'min_revenue', label: `Ventas desde ${money(f.min_revenue)}` });
  if (f.max_revenue) chips.push({ key: 'max_revenue', label: `Ventas hasta ${money(f.max_revenue)}` });
  if (f.min_employees) chips.push({ key: 'min_employees', label: `Desde ${f.min_employees} empleados` });
  if (f.max_employees) chips.push({ key: 'max_employees', label: `Hasta ${f.max_employees} empleados` });
  if (f.exclude_defunct) chips.push({ key: 'exclude_defunct', label: 'Sin empresas en liquidación' });
  if (f.legal_status) chips.push({ key: 'legal_status', label: `Solo ${f.legal_status.trim().toLowerCase()}` });
  if (f.has_phone) chips.push({ key: 'has_phone', label: 'Con teléfono' });
  return chips;
}

// --- Parches ---------------------------------------------------------------------

export type FormValues = Record<string, string | number | boolean | null | undefined>;

/** Campos del panel "Más filtros", con su tipo para validar y convertir. */
export const EDITABLE_FIELDS: { field: string; type: 'text' | 'upper' | 'number' | 'bool' | 'tier' | 'product' | 'country' }[] = [
  { field: 'country', type: 'country' },
  { field: 'province', type: 'upper' },
  { field: 'city', type: 'text' },
  { field: 'sector', type: 'text' },
  { field: 'product', type: 'product' },
  { field: 'min_tier', type: 'tier' },
  { field: 'min_revenue', type: 'number' },
  { field: 'max_revenue', type: 'number' },
  { field: 'min_employees', type: 'number' },
  { field: 'max_employees', type: 'number' },
  { field: 'has_phone', type: 'bool' },
  { field: 'legal_status', type: 'text' },
];

/** Valores actuales del formulario a partir de los filtros activos. */
export function formFromFilters(filters: EcStateFilter[] | null | undefined): FormValues {
  const out: FormValues = {};
  for (const f of filters ?? []) {
    if (EDITABLE_FIELDS.some((e) => e.field === f.field)) out[f.field] = f.value;
  }
  return out;
}

function normalise(type: string, raw: unknown): string | number | boolean | undefined {
  if (raw === null || raw === undefined) return undefined;
  if (type === 'bool') return raw === true ? true : undefined;
  if (type === 'number') {
    const text = String(raw).trim().replace(/\s/g, '');
    if (!text) return undefined;
    const n = Number(text);
    return Number.isFinite(n) && n >= 0 ? n : undefined;
  }
  const text = String(raw).trim();
  if (!text) return undefined;
  return type === 'upper' ? text.toUpperCase() : text;
}

/**
 * Diferencia entre los filtros activos y lo que dejó el formulario: lo nuevo o
 * cambiado va en `set`, lo vaciado (y que estaba activo) en `remove`.
 * Devuelve null si no cambió nada.
 */
export function buildFilterPatch(current: FormValues, form: FormValues): EcChatPatch | null {
  const set: Record<string, string | number | boolean> = {};
  const remove: string[] = [];
  for (const { field, type } of EDITABLE_FIELDS) {
    const next = normalise(type, form[field]);
    const prev = normalise(type, current[field]);
    if (next === undefined) {
      if (prev !== undefined) remove.push(field);
    } else if (next !== prev) {
      set[field] = next;
    }
  }
  if (!Object.keys(set).length && !remove.length) return null;
  const patch: EcChatPatch = { offset: 0 };
  if (Object.keys(set).length) patch.set = set;
  if (remove.length) patch.remove = remove;
  return patch;
}

/** Quitar una etiqueta vuelve a la primera página. */
export function removePatch(field: string): EcChatPatch {
  return { remove: [field], offset: 0 };
}

/** Ordenar por una columna; cambiar el orden vuelve a la primera página. */
export function sortPatch(orderBy: string): EcChatPatch {
  return { set: { order_by: orderBy }, offset: 0 };
}

/** Indicadores clicables: afinidad alta y con teléfono. */
export function indicatorPatch(kind: 'high' | 'phone'): EcChatPatch {
  return kind === 'high'
    ? { set: { min_tier: 'alta' }, offset: 0 }
    : { set: { has_phone: true }, offset: 0 };
}

// --- Paginación ------------------------------------------------------------------

export interface PageInfo {
  from: number;
  to: number;
  total: number;
  hasPrev: boolean;
  hasNext: boolean;
  prevOffset: number;
  nextOffset: number;
  label: string;
}

export function pageInfo(offset: number | null | undefined, limit: number | null | undefined, total: number, shown: number): PageInfo {
  const size = Math.max(1, limit || shown || 20);
  const start = Math.max(0, offset ?? 0);
  const none = total <= 0 || shown <= 0;
  const from = none ? 0 : start + 1;
  const to = none ? 0 : Math.min(start + shown, total);
  const hasNext = to < total;
  return {
    from,
    to,
    total,
    hasPrev: start > 0,
    hasNext,
    prevOffset: Math.max(0, start - size),
    nextOffset: start + size,
    label: none ? '0 resultados' : `${intEs(from)}–${intEs(to)} de ${intEs(total)}`,
  };
}

// --- Formato ---------------------------------------------------------------------

/** Entero con punto de millar ("1.240"), sin depender del locale del navegador. */
export function intEs(n: number): string {
  return Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

export const UNKNOWN = '—';

/** Importe corto. `null`/`undefined` es desconocido ("—"), nunca 0. */
export function moneyOrDash(value: number | null | undefined, currency: string | null | undefined = 'USD'): string {
  if (value === null || value === undefined) return UNKNOWN;
  return money(value, currency);
}

export function money(value: number, currency: string | null | undefined = 'USD'): string {
  const prefix = !currency || currency === 'USD' ? 'US$' : currency === 'PEN' ? 'S/' : currency;
  const abs = Math.abs(value);
  if (abs >= 1_000_000) return `${prefix} ${(value / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${prefix} ${(value / 1_000).toFixed(0)}K`;
  return `${prefix} ${value.toFixed(0)}`;
}

export function intOrDash(value: number | null | undefined): string {
  return value === null || value === undefined ? UNKNOWN : intEs(value);
}

export function tierLabel(tier: string | null | undefined): string {
  return tier === 'alta' ? 'Alta' : tier === 'media' ? 'Media' : tier === 'baja' ? 'Baja' : '—';
}

// --- Trazabilidad ----------------------------------------------------------------

/** Frases simples para las claves de agente que ve el vendedor. */
export const AGENT_PHRASES: Record<string, string> = {
  planificador: 'Interpretando búsqueda',
  catalogo: 'Consultando empresas',
  puntuacion: 'Evaluando oportunidades',
  sri: 'Validando información',
  redactor: 'Preparando resultados',
};

export function agentPhrase(key: string): string | null {
  return AGENT_PHRASES[key] ?? null;
}

// --- Columnas de la tabla --------------------------------------------------------

export type ColumnKey = 'location' | 'industry' | 'revenue' | 'employees' | 'product' | 'affinity' | 'contact';

export const COLUMNS: { key: ColumnKey; label: string }[] = [
  { key: 'location', label: 'País y ubicación' },
  { key: 'industry', label: 'Industria' },
  { key: 'revenue', label: 'Ventas' },
  { key: 'employees', label: 'Empleados' },
  { key: 'product', label: 'Producto recomendado' },
  { key: 'affinity', label: 'Afinidad' },
  { key: 'contact', label: 'Contacto' },
];

export const DEFAULT_COLUMNS: ColumnKey[] = ['location', 'revenue', 'employees', 'product', 'affinity', 'contact'];
export const COLUMNS_STORAGE_KEY = 'seteinfo.descubrimiento.columnas';

/** Lee las columnas guardadas; cualquier fallo (o dato raro) devuelve las de siempre. */
export function loadColumns(storage?: Pick<Storage, 'getItem'> | null): ColumnKey[] {
  try {
    const s = storage ?? localStorage;
    const raw = s.getItem(COLUMNS_STORAGE_KEY);
    if (!raw) return [...DEFAULT_COLUMNS];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [...DEFAULT_COLUMNS];
    const valid = COLUMNS.map((c) => c.key).filter((k) => parsed.includes(k));
    return valid;
  } catch {
    return [...DEFAULT_COLUMNS];
  }
}

export function saveColumns(cols: ColumnKey[], storage?: Pick<Storage, 'setItem'> | null): void {
  try {
    (storage ?? localStorage).setItem(COLUMNS_STORAGE_KEY, JSON.stringify(cols));
  } catch {
    /* sin almacenamiento: se usa solo en esta sesión */
  }
}

// --- Cobertura -------------------------------------------------------------------

/** La nota de cobertura indica que no hay catálogo cargado para ese país. */
export function sourceUnavailable(note: string | null | undefined): boolean {
  // Perú sin catálogo, o una base de datos sin catálogo alguno (instalación nueva).
  return !!note && /a[úu]n no hay cat[áa]logo|cat[áa]logo de empresas de .* est[áa] vac[íi]o/i.test(note);
}

// --- Filas de empresa ------------------------------------------------------------

/** Nombre a mostrar: comercial si existe, razón social si no. */
export function displayName(c: { name: string; commercial_name?: string | null }): string {
  return (c.commercial_name ?? '').trim() || c.name;
}

/** Ubicación "Ciudad, Provincia" con el país delante cuando se conoce. */
export function locationText(c: { city?: string | null; province?: string | null; country?: string | null }): string {
  const place = [c.city, c.province].filter((x, i, a) => !!x && a.indexOf(x) === i).join(', ');
  const country = countryName(c.country);
  return [country, place].filter(Boolean).join(' · ') || UNKNOWN;
}

// --- Formato de textos del registro ---------------------------------------------

/** Palabras que van en minúscula dentro de un nombre (salvo al inicio). */
const MINOR_WORDS = new Set(['de', 'del', 'la', 'las', 'los', 'el', 'y', 'e', 'o', 'u', 'en', 'para', 'por', 'a', 'al', 'con', 'sin']);

function isShouting(s: string): boolean {
  const letters = s.replace(/[^\p{L}]/gu, '');
  return letters.length > 0 && letters === letters.toUpperCase() && letters !== letters.toLowerCase();
}

/**
 * Los registros oficiales guardan nombres EN MAYÚSCULAS. Para leerlos en tabla se pasan
 * a formato título ("Corporacion CFC S.A.", "Pichincha"). Solo actúa si el texto viene
 * entero en mayúsculas: lo que ya trae minúsculas se respeta tal cual.
 * Se mantienen en mayúscula las siglas con puntos (S.A., C.A., CIA.) y las palabras
 * sin vocales (CFC, SRL), que casi siempre son siglas.
 */
export function titleCase(s: string | null | undefined): string {
  const text = (s ?? '').trim();
  if (!text || !isShouting(text)) return text;
  return text
    .split(/(\s+|-|\/|\()/)
    .map((tok, i) => {
      if (!/\p{L}/u.test(tok)) return tok;
      if (/\p{L}\.\p{L}?/u.test(tok) || /^\p{L}\.$/u.test(tok)) return tok; // S.A., C.A., CIA.LTDA.
      if (!/[AEIOUÁÉÍÓÚÜ]/i.test(tok)) return tok; // siglas sin vocales
      const low = tok.toLowerCase();
      if (i > 0 && MINOR_WORDS.has(low)) return low;
      return low.charAt(0).toUpperCase() + low.slice(1);
    })
    .join('');
}

/** Para textos largos (actividad CIIU): solo la primera letra en mayúscula. */
export function sentenceCase(s: string | null | undefined): string {
  const text = (s ?? '').trim();
  if (!text || !isShouting(text)) return text;
  const low = text.toLowerCase();
  return low.charAt(0).toUpperCase() + low.slice(1);
}

/** "Quito, Pichincha" sin país; para cuando el país ya se dice una sola vez arriba. */
export function placeText(c: { city?: string | null; province?: string | null }): string {
  const parts = [c.city, c.province].map((x) => titleCase(x)).filter((x, i, a) => !!x && a.indexOf(x) === i);
  return parts.join(', ') || UNKNOWN;
}

/**
 * Valor que comparten TODAS las filas (o null si alguno difiere o falta). Con menos
 * de `min` filas no se considera uniforme: con 1-2 resultados la columna sí aporta.
 */
export function uniformValue<T>(rows: T[], pick: (r: T) => string | null | undefined, min = 3): string | null {
  if (rows.length < min) return null;
  const first = pick(rows[0]);
  if (!first) return null;
  return rows.every((r) => pick(r) === first) ? first : null;
}

/** Texto del title de la afinidad: aclara que es una estimación, no un cierre. */
export function affinityTitle(productName: string, affinity: number, tier: string): string {
  return `Afinidad estimada con ${productName}: ${affinity} de 100 (${tierLabel(tier).toLowerCase()}). Se calcula con datos del registro; no es la probabilidad de cerrar la venta.`;
}

// --- Panel lateral ---------------------------------------------------------------

/** Oportunidades de mayor a menor prioridad (el backend ya las ordena; se asegura aquí). */
export function sortedOpportunities<T extends { priority: number }>(list: T[] | null | undefined): T[] {
  return [...(list ?? [])].sort((a, b) => b.priority - a.priority);
}

export function sourcesFor(country: string | null | undefined): { name: string; detail: string }[] {
  return country === 'PE'
    ? [
        { name: 'SUNARP', detail: 'Situación societaria' },
        { name: 'SUNAT', detail: 'Situación tributaria' },
      ]
    : [
        { name: 'Superintendencia de Compañías', detail: 'Situación societaria, directorio y balances' },
        { name: 'SRI', detail: 'Situación tributaria' },
      ];
}

// --- Indicadores -----------------------------------------------------------------

export interface Indicator {
  key: 'found' | 'high' | 'phone' | 'people';
  label: string;
  value: number;
  /** "de 1.240 coincidencias" */
  scope: string;
  /** Parche que aplica el indicador al hacer clic; null = no es accionable. */
  patch: EcChatPatch | null;
  /** El filtro que aplicaría ya está activo. */
  active: boolean;
}

interface InsightLike {
  total?: number;
  with_phone?: number;
  high_fit?: number;
  high_affinity?: number | null;
  with_people?: number | null;
}

/**
 * Los indicadores del panorama. Solo son accionables (`patch`) si el backend
 * sabe aplicar parches; "responsables identificados" no aparece mientras
 * `with_people` no sea un número (null = aún no disponible, nunca 0).
 */
export function buildIndicators(
  total: number,
  insight: InsightLike | null | undefined,
  opts: { canPatch: boolean; activeFields: string[] },
): Indicator[] {
  if (!insight) return [];
  const all = Math.max(total, insight.total ?? 0);
  const scope = `de ${intEs(all)} coincidencias`;
  const has = (f: string) => opts.activeFields.includes(f);
  const out: Indicator[] = [];
  const reset = ['min_tier', 'has_phone'].filter(has);
  out.push({
    key: 'found',
    label: 'Empresas encontradas',
    value: all,
    scope: has('min_tier') || has('has_phone') ? 'con los filtros actuales' : 'en el catálogo',
    patch: opts.canPatch && reset.length ? { remove: reset, offset: 0 } : null,
    active: false,
  });
  const high = insight.high_affinity ?? insight.high_fit;
  if (typeof high === 'number') {
    out.push({
      key: 'high',
      label: 'Con afinidad alta',
      value: high,
      scope,
      patch: opts.canPatch ? indicatorPatch('high') : null,
      active: has('min_tier'),
    });
  }
  if (typeof insight.with_phone === 'number') {
    out.push({
      key: 'phone',
      label: 'Con teléfono corporativo',
      value: insight.with_phone,
      scope,
      patch: opts.canPatch ? indicatorPatch('phone') : null,
      active: has('has_phone'),
    });
  }
  if (typeof insight.with_people === 'number') {
    out.push({ key: 'people', label: 'Con responsables identificados', value: insight.with_people, scope, patch: null, active: false });
  }
  return out;
}

// --- Accesos rápidos -------------------------------------------------------------

export interface QuickAction {
  key: string;
  label: string;
  phrase: string;
  hint: string;
}

export function quickActions(productName: string | null | undefined): QuickAction[] {
  const para = productName ? ` para ${productName}` : '';
  return [
    {
      key: 'buscar',
      label: 'Buscar empresas',
      phrase: productName ? `Buscar empresas que necesiten ${productName}` : 'Buscar empresas que necesiten un contact center',
      hint: 'Lista de empresas que encajan con lo que vendes',
    },
    {
      key: 'oportunidades',
      label: 'Descubrir oportunidades',
      phrase: `Descubrir las mejores oportunidades de venta${para} con afinidad alta`,
      hint: 'Las empresas con mayor afinidad, primero',
    },
    {
      key: 'contactos',
      label: 'Encontrar contactos',
      phrase: `Encontrar empresas${para} con teléfono corporativo`,
      hint: 'Por ahora: empresas con teléfono corporativo (aún no identificamos personas)',
    },
    {
      key: 'mercado',
      label: 'Analizar un mercado',
      phrase: `Analizar el mercado${para}: ¿en qué provincias y sectores se concentran las empresas?`,
      hint: 'Panorama de dónde están las empresas',
    },
  ];
}

/** Casos de uso de una solución en una sola línea ("Cobranzas · Ventas"). */
export function useCasesLine(p: { use_cases?: { name: string }[] } | null | undefined): string {
  return (p?.use_cases ?? []).map((u) => u.name).join(' · ');
}
