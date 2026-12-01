import { Component, Input } from '@angular/core';

import { InteractionTimeline, TimelineEvent, TimelineParticipant } from '../core/models';
import { timelineKindClass, timelineKindIcon } from '../core/tones';
import { Icon } from './icon';

const ROLE_LABEL: Record<string, string> = {
  agent: 'Agente IA',
  human: 'Humano',
  contact: 'Contacto',
  system: 'Sistema',
};

interface Marker {
  ev: TimelineEvent;
  who: string;
  left: number;
  width: number | null;
  icon: string;
  cls: string;
  hint: string;
}

interface Lane {
  key: string;
  name: string;
  roleLabel: string;
  count: number;
  markers: Marker[];
}

/**
 * Interaction timeline: one lane per participant over a shared time axis, the
 * way a Genesys interaction detail lays out customer / queue / agent.
 *
 * The chronological list next to it answers "what was said"; this answers "who
 * acted, and how long the hand-offs took" — a draft suggested on Monday and
 * approved on Thursday is a three-day segment, not two unrelated rows.
 */
@Component({
  selector: 'app-interaction-timeline',
  imports: [Icon],
  template: `
    @if (lanes.length) {
      <div class="itl">
        <div class="ihd">
          <b>{{ lanes.length }}</b><span class="muted">participantes</span>
          <span class="muted">·</span>
          <b>{{ timeline?.event_count }}</b><span class="muted">eventos</span>
          <span class="spacer"></span>
          <span class="muted">{{ span }}</span>
        </div>

        @for (lane of lanes; track lane.key) {
          <div class="lane">
            <div class="who">
              <div class="nm" [title]="lane.name">{{ lane.name }}</div>
              <div class="rl">{{ lane.roleLabel }} · {{ lane.count }}</div>
            </div>
            <div class="track">
              @for (m of lane.markers; track $index) {
                @if (m.width !== null) {
                  <span class="seg {{ m.cls }}" [style.left.%]="m.left" [style.width.%]="m.width"></span>
                }
                <button type="button" class="mk {{ m.cls }}" [class.on]="selected === m.ev"
                  [style.left.%]="m.left"
                  [title]="m.hint" [attr.aria-label]="m.hint" (click)="pick(m)"><app-icon [name]="m.icon" [size]="11" /></button>
              }
            </div>
          </div>
        }

        <div class="axis">
          <span></span>
          <span class="ax">
            <span>{{ startLabel }}</span>
            @if (endLabel) { <span>{{ endLabel }}</span> }
          </span>
        </div>
      </div>

      @if (selected; as ev) {
        <div class="bubble mt-2">
          <div class="row sm top nowrap">
            <div class="grow">
              <b class="break">{{ ev.label }}</b>
              <div class="muted small">{{ selectedWho }} · {{ stamp(ev.at) }} · {{ offset(ev.at) }}</div>
            </div>
            <button type="button" class="close-x" title="Cerrar" aria-label="Cerrar" (click)="selected = null"><app-icon name="x" [size]="14" /></button>
          </div>
          @if (ev.duration_seconds !== null) {
            <div class="small mt-2">
              Esperó <b>{{ dur(ev.duration_seconds) }}</b> hasta que un humano decidió.
            </div>
          } @else if (ev.status === 'suggested') {
            <div class="small mt-2">Sigue esperando decisión humana.</div>
          }
          @if (ev.detail) { <div class="small mt-2 break">{{ ev.detail }}</div> }
        </div>
      }
    } @else {
      <div class="empty-hint">Sin actividad registrada todavía. Aquí aparecerán el descubrimiento, los mensajes y las decisiones sobre este lead.</div>
    }
  `,
  styles: [
    `
      /* carriles por participante sobre un eje de tiempo compartido (cabe en un drawer de 460px) */
      .itl { border: 1px solid var(--border); border-radius: var(--radius); background: var(--surface); overflow: hidden; }
      .ihd { display: flex; align-items: center; gap: var(--sp-1); flex-wrap: wrap; padding: var(--sp-2) var(--sp-3);
        font-size: var(--fs-xs); background: var(--surface-2); border-bottom: 1px solid var(--border); }
      .lane { display: grid; grid-template-columns: 104px minmax(0, 1fr); gap: var(--sp-3); align-items: center;
        padding: 6px var(--sp-3); border-bottom: 1px dashed var(--border); }
      .who { min-width: 0; }
      .who .nm { font-size: var(--fs-xs); font-weight: 600; white-space: nowrap; overflow: hidden;
        text-overflow: ellipsis; }
      .who .rl { font-size: var(--fs-xs); color: var(--muted); }
      /* margen lateral: los marcadores en 0% y 100% no se cortan contra el borde */
      .track { position: relative; height: 24px; margin: 0 var(--sp-2); }
      .track::before { content: ''; position: absolute; left: 0; right: 0; top: 50%;
        height: 1px; background: var(--border-strong); }
      .seg { position: absolute; top: 50%; transform: translateY(-50%); height: 6px;
        min-width: 4px; border-radius: var(--radius-pill); opacity: 0.3; background: var(--tone-solid, var(--muted)); }
      .mk { position: absolute; top: 50%; transform: translate(-50%, -50%); width: 18px; height: 18px;
        border-radius: 50%; border: 2px solid var(--surface); display: grid; place-items: center;
        background: var(--tone-solid, var(--muted)); color: var(--surface); padding: 0; cursor: pointer;
        transition: transform var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease); }
      .mk:hover, .mk.on { transform: translate(-50%, -50%) scale(1.25); z-index: 3; }
      .mk:hover { box-shadow: 0 0 0 2px var(--primary-soft); }
      .mk.on, .mk:focus-visible { box-shadow: 0 0 0 2px var(--primary); outline: none; }
      .axis { display: grid; grid-template-columns: 104px minmax(0, 1fr); gap: var(--sp-3);
        padding: var(--sp-1) var(--sp-3) var(--sp-2); }
      .axis .ax { display: flex; justify-content: space-between; margin: 0 var(--sp-2);
        font-size: var(--fs-xs); color: var(--muted-2); font-family: var(--font-mono); font-variant-numeric: tabular-nums; }
    `,
  ],
})
export class InteractionTimelineView {
  @Input({ required: true }) set timeline(value: InteractionTimeline | null) {
    this._timeline = value;
    this.selected = null;
    this.build();
  }
  get timeline(): InteractionTimeline | null {
    return this._timeline;
  }

  lanes: Lane[] = [];
  span = '';
  startLabel = '';
  endLabel = '';
  selected: TimelineEvent | null = null;
  selectedWho = '';

  private _timeline: InteractionTimeline | null = null;
  private start = 0;
  private range = 0;

  pick(m: Marker): void {
    this.selected = this.selected === m.ev ? null : m.ev;
    this.selectedWho = m.who;
  }

  /** Absolute stamp, short enough for a 460px drawer. */
  stamp(iso: string): string {
    const d = new Date(iso);
    return isNaN(d.getTime())
      ? '—'
      : d.toLocaleString('es-ES', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
  }

  /** How far into the interaction the event happened. */
  offset(iso: string): string {
    const delta = (new Date(iso).getTime() - this.start) / 1000;
    return delta <= 0 ? 'inicio' : `+${this.dur(delta)}`;
  }

  dur(seconds: number): string {
    if (seconds < 60) return `${Math.round(seconds)} s`;
    const m = Math.floor(seconds / 60);
    if (m < 60) return `${m} min`;
    const h = Math.floor(m / 60);
    if (h < 24) return m % 60 ? `${h} h ${m % 60} min` : `${h} h`;
    const d = Math.floor(h / 24);
    return h % 24 ? `${d} d ${h % 24} h` : `${d} d`;
  }

  private build(): void {
    const t = this._timeline;
    this.lanes = [];
    this.span = this.startLabel = this.endLabel = '';
    if (!t || !t.participants.length || !t.started_at) return;

    this.start = new Date(t.started_at).getTime();
    const end = t.ended_at ? new Date(t.ended_at).getTime() : this.start;
    this.range = Math.max(0, end - this.start);

    this.lanes = t.participants.map((p) => this.lane(p));
    this.span = this.range > 0 ? `abarca ${this.dur(this.range / 1000)}` : 'todo en un instante';
    this.startLabel = this.stamp(t.started_at);
    // A single instant needs no second label: both ends would read the same.
    this.endLabel = this.range > 0 && t.ended_at ? this.stamp(t.ended_at) : '';
  }

  private lane(p: TimelineParticipant): Lane {
    return {
      key: p.key,
      name: p.name,
      roleLabel: ROLE_LABEL[p.role] ?? p.role,
      count: p.events.length,
      markers: p.events.map((ev) => this.marker(ev, p.name)),
    };
  }

  private marker(ev: TimelineEvent, who: string): Marker {
    const left = this.pos(ev.at);
    const wait = ev.duration_seconds !== null ? ` · esperó ${this.dur(ev.duration_seconds)}` : '';
    return {
      ev,
      who,
      left,
      // Segments only make sense while the axis covers real time.
      width: ev.ends_at && this.range > 0 ? Math.max(0.8, this.pos(ev.ends_at) - left) : null,
      icon: timelineKindIcon(ev.kind),
      cls: timelineKindClass(ev.kind),
      hint: `${who} · ${ev.label} · ${this.stamp(ev.at)}${wait}`,
    };
  }

  /** Percentage along the shared axis; a zero-length axis centres everything. */
  private pos(iso: string): number {
    if (this.range <= 0) return 50;
    const at = new Date(iso).getTime() - this.start;
    return Math.min(100, Math.max(0, (at / this.range) * 100));
  }
}
