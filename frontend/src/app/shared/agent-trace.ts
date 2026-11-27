import { DecimalPipe } from '@angular/common';
import { Component, Input, OnChanges, OnDestroy } from '@angular/core';

import { agentPhrase } from '../core/discovery';
import { ProgressStep } from '../core/models';
import { Icon } from './icon';

// Quién es cada agente: rótulo, icono (nombre de `app-icon`) y en una frase para qué está.
const AGENTS: Record<string, { label: string; icon: string; role: string }> = {
  orquestador: { label: 'Orquestador', icon: 'zap', role: 'Recibe la consulta y coordina a los demás agentes' },
  planificador: { label: 'Planificador', icon: 'task', role: 'Divide la consulta en tareas' },
  catalogo: { label: 'Agente de catálogo', icon: 'folder', role: 'Consulta la base de empresas del Ecuador' },
  sri: { label: 'Agente de registro (SRI)', icon: 'building', role: 'Busca el RUC y lo verifica en el registro tributario' },
  identidad: { label: 'Agente de identidad', icon: 'globe', role: 'Confirma el sitio web oficial de la empresa' },
  tecnologia: { label: 'Agente de tecnología', icon: 'settings', role: 'Detecta qué plataforma de contact center usa el sitio' },
  plantilla: { label: 'Agente de plantilla', icon: 'users', role: 'Reúne los datos de la empresa y sus empleados' },
  investigacion: { label: 'Agente de investigación', icon: 'search', role: 'Lee el sitio y busca en la web por tema de venta' },
  contactos: { label: 'Agente de contactos', icon: 'user', role: 'Encuentra directivos y empleados con nombre y cargo' },
  senales: { label: 'Agente de señales de compra', icon: 'trend-up', role: 'Detecta motivos para llamar ahora' },
  enfoque: { label: 'Agente de enfoque', icon: 'target', role: 'Arma la ficha de venta' },
  puntuacion: { label: 'Agente de puntuación', icon: 'target', role: 'Evalúa la afinidad de cada empresa con las soluciones' },
  redactor: { label: 'Redactor', icon: 'edit', role: 'Escribe la respuesta final' },
};

interface AgentLane {
  key: string;
  label: string;
  icon: string;
  role: string;
  start: number;
  end: number;
  running: boolean;
  result: string;
  steps: ProgressStep[];
}

/**
 * Paso a paso gráfico de una consulta: qué agente intervino, cuándo y durante
 * cuánto (una barra por agente sobre la línea de tiempo de la petición), qué
 * hizo y qué consultó exactamente (búsquedas, páginas, filtros).
 *
 * `live` = la petición sigue en curso: los agentes sin resultado aparecen
 * trabajando y su barra crece con el reloj. Es solo presentación; quien la usa
 * consulta el progreso y le pasa los pasos.
 */
@Component({
  selector: 'app-agent-trace',
  imports: [DecimalPipe, Icon],
  styles: [
    `
      :host { display: block; }
      .trace { border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); padding: var(--sp-3); font-size: 12.5px; color: var(--text-2); }
      .trace-head { display: flex; justify-content: space-between; align-items: baseline; gap: var(--sp-3); margin-bottom: var(--sp-2); }
      .trace-head b { color: var(--text); font-size: 13px; }
      .clock { font-variant-numeric: tabular-nums; color: var(--muted); }

      /* Flujo: un nodo por agente, en el orden en que entraron. */
      .flow { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; margin-bottom: var(--sp-3); }
      .node {
        display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px 4px 6px;
        border: 1px solid var(--border); border-radius: var(--radius-pill); background: var(--surface-2);
        cursor: pointer; font: inherit; color: var(--text-2);
      }
      .node .ico { width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; background: var(--primary-soft); color: var(--primary); }
      .node .state { display: inline-flex; align-items: center; }
      .node.done { border-color: var(--pos-border); background: var(--pos-bg); }
      .node.done .ico { background: var(--surface); color: var(--pos); }
      .node.done .state { color: var(--pos); }
      .node.running { border-color: var(--primary); background: var(--primary-soft); color: var(--text); font-weight: 600; }
      .node.running .ico { animation: pulse 1.2s ease-in-out infinite; }
      .node.open { box-shadow: 0 0 0 2px var(--primary-border); }
      .arrow { color: var(--muted-2); }

      /* Línea de tiempo: una barra por agente, del segundo en que empezó al que terminó. */
      .lane { display: grid; grid-template-columns: minmax(150px, 210px) minmax(0, 1fr) 52px; gap: var(--sp-2); align-items: center; padding: 3px 4px; border-radius: var(--radius-sm); cursor: pointer; }
      .lane:hover, .lane.open { background: var(--surface-2); }
      .lane-name { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--text); }
      .track { position: relative; height: 12px; border-radius: var(--radius-pill); background: var(--surface-3); overflow: hidden; }
      .bar { position: absolute; top: 0; bottom: 0; min-width: 4px; border-radius: var(--radius-pill); background: var(--pos); }
      .bar.running {
        background: repeating-linear-gradient(-45deg, var(--primary), var(--primary) 6px, var(--primary-600) 6px, var(--primary-600) 12px);
        background-size: 34px 100%; animation: slide 1s linear infinite;
      }
      .dur { text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }

      /* Detalle del agente elegido: qué hizo y qué consultó. */
      .detail { margin: var(--sp-1) 0 var(--sp-2) 4px; padding: var(--sp-2) var(--sp-3); border-left: 3px solid var(--primary-border); background: var(--surface-2); border-radius: 0 var(--radius-sm) var(--radius-sm) 0; }
      .detail .role { color: var(--muted); margin-bottom: var(--sp-1); }
      .act { color: var(--text); font-weight: 600; margin-top: var(--sp-1); }
      .act .at { color: var(--muted-2); font-weight: 400; font-variant-numeric: tabular-nums; margin-left: 6px; }
      .act.result { color: var(--pos); }
      .consulted { list-style: none; margin: 2px 0 0; padding: 0; }
      .consulted li { padding: 1px 0 1px 14px; position: relative; overflow-wrap: anywhere; line-height: 1.45; }
      .consulted li::before { content: ''; position: absolute; left: 3px; top: 0.72em; width: 4px; height: 4px; border-radius: 50%; background: var(--muted-2); }
      .consulted .k { color: var(--muted); }
      .consulted code { font-family: var(--font-mono); font-size: 12px; color: var(--text); }

      @keyframes pulse { 50% { transform: scale(1.18); } }
      @keyframes slide { to { background-position: 34px 0; } }
      @media (prefers-reduced-motion: reduce) { .bar.running, .node.running .ico { animation: none; } }
      @media (max-width: 720px) { .lane { grid-template-columns: minmax(0, 1fr) 52px; } .lane .track { grid-column: 1 / -1; order: 3; } }
    `,
  ],
  template: `
    @if (lanes.length) {
      <div class="trace">
        <div class="trace-head">
          <b>{{ live ? 'Agentes trabajando' : 'Cómo se resolvió esta consulta' }}</b>
          <span class="clock">{{ lanes.length }} agente(s) · {{ total | number: '1.0-0' }} s</span>
        </div>

        <div class="flow">
          @for (a of lanes; track a.key; let first = $first) {
            @if (!first) { <span class="arrow" aria-hidden="true"><app-icon name="arrow-right" [size]="12" /></span> }
            <button type="button" class="node" [class.running]="a.running" [class.done]="!a.running"
                    [class.open]="open === a.key" (click)="toggle(a.key)" [title]="a.role">
              <span class="ico"><app-icon [name]="a.icon" [size]="13" /></span>{{ a.label }}
              <span class="state">@if (a.running) { <span class="spinner xs" aria-label="Trabajando"></span> } @else { <app-icon name="check" [size]="13" label="Terminó" /> }</span>
            </button>
          }
        </div>

        @for (a of lanes; track a.key) {
          <div class="lane" [class.open]="open === a.key" (click)="toggle(a.key)">
            <span class="lane-name"><app-icon [name]="a.icon" [size]="13" /> {{ a.label }}</span>
            <span class="track">
              <span class="bar" [class.running]="a.running"
                    [style.left.%]="pct(a.start)" [style.width.%]="pct(a.end - a.start)"></span>
            </span>
            <span class="dur">{{ a.end - a.start | number: '1.0-0' }} s</span>
          </div>
          @if (open === a.key) {
            <div class="detail">
              <div class="role">{{ a.role }}.</div>
              @for (s of a.steps; track $index) {
                @if (s.text) {
                  <div class="act" [class.result]="s.done">
                    {{ s.done ? 'Resultado: ' : '' }}{{ s.text }}<span class="at">seg. {{ s.at | number: '1.0-0' }}</span>
                  </div>
                }
                @if ((s.detail ?? []).length) {
                  <ul class="consulted">
                    @for (d of s.detail ?? []; track $index) {
                      <li>
                        @if (split(d); as p) {
                          @if (p.key) { <span class="k">{{ p.key }}: </span> }
                          @if (p.url) { <a [href]="p.value" target="_blank" rel="noopener">{{ p.value }}</a> }
                          @else if (p.query) { <code>{{ p.value }}</code> }
                          @else { {{ p.value }} }
                        }
                      </li>
                    }
                  </ul>
                }
              }
            </div>
          }
        }
      </div>
    }
  `,
})
export class AgentTrace implements OnChanges, OnDestroy {
  @Input() steps: ProgressStep[] = [];
  @Input() live = false;

  lanes: AgentLane[] = [];
  total = 0;
  // Agente con el detalle abierto (null = ninguno). En vivo sigue al que trabaja.
  open: string | null = null;
  private pinned = false;
  private startedAt = 0;
  private timer: ReturnType<typeof setInterval> | null = null;

  ngOnChanges(): void {
    if (this.live && !this.timer) {
      this.startedAt = Date.now();
      this.timer = setInterval(() => this.build(), 1000);
    }
    if (!this.live) this.stopClock();
    this.build();
  }

  ngOnDestroy(): void {
    this.stopClock();
  }

  toggle(key: string): void {
    this.pinned = true;
    this.open = this.open === key ? null : key;
  }

  pct(seconds: number): number {
    return this.total > 0 ? Math.max(0, Math.min(100, (seconds / this.total) * 100)) : 0;
  }

  /** "Búsqueda web (tema): texto" → rótulo + valor, para pintar enlaces y consultas. */
  split(detail: string): { key: string; value: string; url: boolean; query: boolean } {
    const i = detail.indexOf(': ');
    const key = i > 0 && i < 40 ? detail.slice(0, i) : '';
    const value = key ? detail.slice(i + 2) : detail;
    return { key, value, url: /^https?:\/\//.test(value), query: /^b[úu]squeda/i.test(key) };
  }

  private build(): void {
    const steps = this.steps ?? [];
    const last = steps.reduce((m, s) => Math.max(m, s.at), 0);
    const now = this.live ? Math.max(last, (Date.now() - this.startedAt) / 1000) : last;
    const byKey = new Map<string, AgentLane>();
    for (const s of steps) {
      const key = s.agent || 'orquestador';
      let lane = byKey.get(key);
      if (!lane) {
        const meta = AGENTS[key] ?? { label: key, icon: 'sparkles', role: 'Agente' };
        lane = { key, ...meta, label: agentPhrase(key) ?? meta.label, start: s.at, end: s.at, running: this.live, result: '', steps: [] };
        byKey.set(key, lane);
      }
      lane.steps.push(s);
      lane.end = s.at;
      // Un agente puede volver a trabajar después de dar un resultado.
      lane.running = this.live && !s.done;
      if (s.done) lane.result = s.text;
    }
    this.lanes = [...byKey.values()];
    for (const lane of this.lanes) {
      // El orquestador coordina hasta el final; los demás, hasta su resultado.
      if (lane.key === 'orquestador') lane.running = this.live;
      if (lane.running || lane.key === 'orquestador') lane.end = now;
    }
    this.total = Math.max(now, 1);
    if (this.live && !this.pinned) {
      const working = [...this.lanes].reverse().find((l) => l.running && l.key !== 'orquestador');
      this.open = working?.key ?? this.open;
    }
  }

  private stopClock(): void {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }
}
