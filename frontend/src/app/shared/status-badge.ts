import { Component, Input } from '@angular/core';

// Unified label/color map for lead status, pipeline stage, run status
// and draft status (values do not collide across these sets).
const MAP: Record<string, { label: string; cls: string }> = {
  // lead status
  new: { label: 'Nuevo', cls: 'blue' },
  qualified: { label: 'Cualificado', cls: 'green' },
  disqualified: { label: 'Descartado', cls: 'gray' },
  contacted: { label: 'Contactado', cls: 'amber' },
  replied: { label: 'Respondió', cls: 'blue' },
  won: { label: 'Ganado', cls: 'green' },
  lost: { label: 'Perdido', cls: 'red' },
  // pipeline stage
  discovery: { label: 'Descubrimiento', cls: 'gray' },
  qualification: { label: 'Cualificación', cls: 'blue' },
  outreach: { label: 'Contacto', cls: 'amber' },
  conversation: { label: 'Conversación', cls: 'blue' },
  opportunity: { label: 'Oportunidad', cls: 'green' },
  closed: { label: 'Cerrado', cls: 'gray' },
  // run status
  pending: { label: 'Pendiente', cls: 'gray' },
  running: { label: 'En curso', cls: 'blue' },
  completed: { label: 'Completado', cls: 'green' },
  failed: { label: 'Fallido', cls: 'red' },
  // draft status
  suggested: { label: 'Sugerido', cls: 'amber' },
  approved: { label: 'Aprobado', cls: 'green' },
  rejected: { label: 'Rechazado', cls: 'red' },
  sent: { label: 'Enviado', cls: 'blue' },
};

@Component({
  selector: 'app-status-badge',
  template: `<span class="badge {{ cls }}">{{ label }}</span>`,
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
