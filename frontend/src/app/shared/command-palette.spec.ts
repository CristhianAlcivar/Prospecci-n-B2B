import { filterPages, normalize } from './command-palette';

const pages = [
  { path: '/investigacion', label: 'Panel de investigación', group: 'Inteligencia' },
  { path: '/seguimiento', label: 'Seguimiento', group: 'Proceso comercial' },
  { path: '/settings', label: 'Configuración', group: 'Análisis y sistema' },
];

describe('command palette helpers', () => {
  it('normalize quita acentos y mayúsculas', () => {
    expect(normalize('  InvestigaCIÓN ')).toBe('investigacion');
  });
  it('filterPages ignora acentos y exige todas las palabras', () => {
    expect(filterPages(pages, 'investigacion').map((p) => p.path)).toEqual(['/investigacion']);
    expect(filterPages(pages, 'proceso seg').map((p) => p.path)).toEqual(['/seguimiento']);
    expect(filterPages(pages, 'zzz')).toEqual([]);
    expect(filterPages(pages, '  ').length).toBe(3);
  });
});
