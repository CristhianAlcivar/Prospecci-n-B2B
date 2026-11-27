import { Component, Input } from '@angular/core';

import { STAGE_KEYS, stageClass } from '../core/tones';
import { stageLabel } from '../core/sales';

// Unified label/color map for lead status, pipeline stage, run status
// and draft status (values do not collide across these sets).
// Color con intención: verde = logrado, ámbar = requiere acción, azul info = en curso,
// rojo SOLO para fallo; descartado/perdido/rechazado van en pizarra.
const MAP: Record<string, { label: string; cls: string }> = {
  // lead status
  new: { label: 'Nuevo', cls: 'tone-info' },
  qualified: { label: 'Cualificado', cls: 'tone-pos' },
  disqualified: { label: 'Descartado', cls: 'tone-neutral' },
  contacted: { label: 'Contactado', cls: 'stage-contacto' },
  replied: { label: 'Respondió', cls: 'stage-reunion' },
  won: { label: 'Ganado', cls: 'stage-ganada' },
  lost: { label: 'Perdido', cls: 'stage-perdida' },
  // pipeline stage (prospección)
  discovery: { label: 'Descubrimiento', cls: 'stage-descubrimiento' },
  qualification: { label: 'Cualificación', cls: 'stage-calificacion' },
  outreach: { label: 'Contacto', cls: 'stage-contacto' },
  conversation: { label: 'Conversación', cls: 'stage-reunion' },
  opportunity: { label: 'Oportunidad', cls: 'stage-propuesta' },
  closed: { label: 'Cerrado', cls: 'tone-neutral' },
  // run status
  pending: { label: 'Pendiente', cls: 'tone-neutral' },
  running: { label: 'En curso', cls: 'tone-info' },
  completed: { label: 'Completado', cls: 'tone-pos' },
  failed: { label: 'Fallido', cls: 'tone-neg' },
  // draft status
  suggested: { label: 'Sugerido', cls: 'tone-warn' },
  approved: { label: 'Aprobado', cls: 'tone-pos' },
  rejected: { label: 'Rechazado', cls: 'tone-neutral' },
  sent: { label: 'Enviado', cls: 'tone-info' },
};
// etapas del proceso comercial (claves en español del API)
for (const k of STAGE_KEYS) MAP[k] = { label: stageLabel(k), cls: stageClass(k) };

@Component({
  selector: 'app-status-badge',
  template: `<span class="badge {{ cls }}"><span class="dot" aria-hidden="true"></span>{{ label }}</span>`,
})
export class StatusBadge {
  @Input() value: string | null = null;
  get label(): string {
    return MAP[this.value ?? '']?.label ?? this.value ?? '—';
  }
  get cls(): string {
    return MAP[this.value ?? '']?.cls ?? 'gray';
  }
}
