import { TestBed } from '@angular/core/testing';

import { ProgressStep } from '../core/models';
import { AgentTrace } from './agent-trace';

describe('AgentTrace', () => {
  const steps: ProgressStep[] = [
    { agent: 'orquestador', text: 'Recibe la consulta', at: 0 },
    { agent: 'sri', text: 'Busca el RUC en la web', detail: ['Búsqueda web: "Acme" RUC Ecuador'], at: 1 },
    { agent: 'sri', text: 'Confirmada: ACME S.A.', done: true, at: 11 },
    { agent: 'investigacion', text: 'Lee el sitio', detail: ['Leyó: https://acme.ec/nosotros'], at: 12 },
  ];

  function render(live: boolean) {
    const fixture = TestBed.createComponent(AgentTrace);
    fixture.componentRef.setInput('steps', steps);
    fixture.componentRef.setInput('live', live);
    fixture.detectChanges();
    return fixture;
  }

  it('draws one lane per agent with its span on the timeline', () => {
    const fixture = render(false);
    const c = fixture.componentInstance;
    expect(c.lanes.map((l) => l.key)).toEqual(['orquestador', 'sri', 'investigacion']);
    const sri = c.lanes[1];
    expect([sri.start, sri.end, sri.running]).toEqual([1, 11, false]);
    expect(fixture.nativeElement.querySelectorAll('.ap-lane').length).toBe(3);
    expect(fixture.nativeElement.querySelectorAll('.ap-node').length).toBe(3);
  });

  it('shows what the chosen agent consulted', () => {
    const fixture = render(false);
    fixture.componentInstance.toggle('sri');
    fixture.detectChanges();
    const detail: HTMLElement = fixture.nativeElement.querySelector('.ap-detail');
    expect(detail.querySelector('code')?.textContent).toBe('"Acme" RUC Ecuador');
    expect(detail.textContent).toContain('Resultado: Confirmada: ACME S.A.');
  });

  it('while live, agents without a result are still working', () => {
    const fixture = render(true);
    const c = fixture.componentInstance;
    expect(c.lanes.find((l) => l.key === 'sri')?.running).toBe(false);
    expect(c.lanes.find((l) => l.key === 'investigacion')?.running).toBe(true);
    expect(c.open).toBe('investigacion');
    fixture.destroy();
  });
});
