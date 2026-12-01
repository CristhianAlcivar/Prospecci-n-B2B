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
  lastText: string;
}

/** Color de cada agente (ver src/styles/_agent-pipeline.scss). */
const TONES: Record<string, string> = {
  orquestador: 'indigo',
  planificador: 'sky',
  catalogo: 'teal',
  sri: 'orange',
  identidad: 'sky',
  tecnologia: 'violet',
  plantilla: 'teal',
  investigacion: 'violet',
  contactos: 'green',
  senales: 'amber',
  enfoque: 'orange',
  puntuacion: 'violet',
  redactor: 'amber',
};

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
  // Estilos en src/styles/_agent-pipeline.scss (superan el presupuesto de estilos por componente).
  template: `
    @if (lanes.length) {
      <div class="ap" [class.live]="live">
        <div class="ap-head">
          <div class="ap-title">
            @if (live) { <span class="ap-live-dot" aria-hidden="true"></span> }
            <b>{{ live ? 'Agentes trabajando' : 'Cómo se resolvió esta consulta' }}</b>
          </div>
          <span class="ap-clock">{{ doneCount }}/{{ lanes.length }} agentes · {{ total | number: '1.0-1' }} s</span>
        </div>
        <div class="ap-progress" role="progressbar" aria-label="Avance de los agentes"
             [attr.aria-valuenow]="progress" aria-valuemin="0" aria-valuemax="100">
          <span [style.width.%]="progress"></span>
        </div>

        <ol class="ap-flow" aria-label="Etapas de la consulta">
          @for (a of lanes; track a.key; let last = $last; let i = $index) {
            <li class="ap-stage" [attr.data-tone]="tone(a.key)" [class.running]="a.running" [class.done]="!a.running" [class.open]="open === a.key">
              <button type="button" class="ap-node" (click)="toggle(a.key)" [title]="a.role" [attr.aria-expanded]="open === a.key"
                      [attr.aria-label]="a.label + (a.running ? ', trabajando' : ', terminó')">
                <span class="ap-orb"><app-icon [name]="a.icon" [size]="18" /></span>
                <span class="ap-badge" aria-hidden="true">
                  @if (a.running) { <span class="ap-dots"><i></i><i></i><i></i></span> } @else { <app-icon name="check" [size]="11" /> }
                </span>
              </button>
              <span class="ap-label">{{ a.label }}</span>
              <span class="ap-sub">@if (a.running) { trabajando… } @else { {{ a.end - a.start | number: '1.0-1' }} s }</span>
              @if (!last) { <span class="ap-link" [class.flowing]="live && (a.running || lanes[i + 1].running)" aria-hidden="true"></span> }
            </li>
          }
        </ol>

        @if (live && current; as c) {
          <div class="ap-ticker" [attr.data-tone]="tone(c.key)" aria-live="polite">
            <span class="ap-ticker-agent"><app-icon [name]="c.icon" [size]="13" /> {{ c.label }}</span>
            @for (t of [c.lastText]; track t) { <span class="ap-ticker-text">{{ t }}</span> }
            <span class="ap-dots" aria-hidden="true"><i></i><i></i><i></i></span>
          </div>
        }

        <div class="ap-lanes">
          @for (a of lanes; track a.key) {
            <div class="ap-lane" [attr.data-tone]="tone(a.key)" [class.open]="open === a.key" (click)="toggle(a.key)">
              <span class="ap-lane-name"><app-icon [name]="a.icon" [size]="13" /> {{ a.label }}</span>
              <span class="ap-track">
                <span class="ap-bar" [class.running]="a.running" [style.left.%]="pct(a.start)" [style.width.%]="pct(a.end - a.start)"></span>
              </span>
              <span class="ap-dur">{{ a.end - a.start | number: '1.0-1' }} s</span>
            </div>
            @if (open === a.key) {
              <div class="ap-detail" [attr.data-tone]="tone(a.key)">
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
      </div>
    }
  `,
})
export class AgentTrace implements OnChanges, OnDestroy {
  @Input() steps: ProgressStep[] = [];
  @Input() live = false;

  lanes: AgentLane[] = [];
  total = 0;
  doneCount = 0;
  /** 0-100: agentes que ya dieron resultado (100 al terminar la consulta). */
  progress = 0;
  /** Agente que trabaja ahora (el último que entró), para la línea de actividad. */
  current: AgentLane | null = null;
  // Agente con el detalle abierto (null = ninguno). En vivo sigue al que trabaja.
  open: string | null = null;
  private pinned = false;
  private startedAt = 0;
  private timer: ReturnType<typeof setInterval> | null = null;

  ngOnChanges(): void {
    if (this.live && !this.timer) {
      this.startedAt = Date.now();
      this.timer = setInterval(() => this.build(), 250);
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

  tone(key: string): string {
    return TONES[key] ?? 'indigo';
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
        lane = { key, ...meta, label: agentPhrase(key) ?? meta.label, start: s.at, end: s.at, running: this.live, result: '', steps: [], lastText: '' };
        byKey.set(key, lane);
      }
      lane.steps.push(s);
      if (s.text) lane.lastText = s.text;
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
    this.doneCount = this.lanes.filter((l) => !l.running).length;
    this.progress = this.live ? Math.round((this.doneCount / Math.max(this.lanes.length + 1, 1)) * 100) : 100;
    this.current = this.live ? ([...this.lanes].reverse().find((l) => l.running && l.key !== 'orquestador') ?? this.lanes.find((l) => l.running) ?? null) : null;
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
