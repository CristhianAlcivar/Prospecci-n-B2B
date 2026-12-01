import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { forkJoin } from 'rxjs';

import { ApiService } from '../core/api.service';
import { Draft } from '../core/models';
import { LiveCountsService } from '../core/live-counts.service';
import { activityClass, activityIcon, avatarClass, draftTone } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError, fmtDate } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';
import { StatusBadge } from '../shared/status-badge';

/**
 * Ecuadorian names and copy carry accents ("Muñoz", "gestión") that nobody types
 * into a search box. NFD splits each accented letter into base + combining mark,
 * so dropping the marks (\p{M}) leaves an accent-free form both sides share.
 */
function norm(v: string): string {
  return v.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

const CHANNEL_LABEL: Record<string, string> = { linkedin: 'LinkedIn', email: 'Correo', whatsapp: 'WhatsApp' };

@Component({
  selector: 'app-messages',
  imports: [FormsModule, Icon, KpiCard, StateBlock, StatusBadge],
  template: `
    <div class="topbar">
      <div>
        <h1>Mensajes sugeridos</h1>
        <div class="sub">El agente redacta y tú decides: nada se envía sin tu aprobación.</div>
      </div>
    </div>
    <div class="page">
      @if (!loading && !error && drafts.length) {
        <div class="kpi-grid">
          <app-kpi-card label="Por aprobar" [value]="count('suggested')" [tone]="count('suggested') ? 'warn' : 'neutral'" icon="clock"
            [hint]="count('suggested') ? 'esperan tu decisión' : 'todo al día'" />
          <app-kpi-card label="Aprobados" [value]="count('approved')" tone="pos" icon="check-circle" />
          <app-kpi-card label="Enviados" [value]="count('sent')" tone="info" icon="send" />
          <app-kpi-card label="Rechazados" [value]="count('rejected')" tone="neutral" icon="x" />
        </div>
      }

      <div class="toolbar">
        <input class="input search" aria-label="Buscar mensajes"
          placeholder="Buscar por lead, canal, texto o motivo…" [(ngModel)]="query" />
        <div class="chips" role="group" aria-label="Estado">
          @for (o of statusOptions; track o.value) {
            <button type="button" class="chip" [class.on]="status === o.value" (click)="status = o.value">
              {{ o.label }} <b>{{ o.value ? count(o.value) : drafts.length }}</b>
            </button>
          }
        </div>
        <span class="count">{{ filtered.length }} de {{ drafts.length }}</span>
      </div>

      <app-state-block [loading]="loading" [error]="error" [empty]="!loading && !error && !filtered.length" [skeleton]="4"
        emptyArt="inbox" [emptyTitle]="emptyTitle" [emptyText]="emptyText"
        [ctaLabel]="drafts.length ? 'Limpiar filtros' : 'Ir a Leads'" [ctaLink]="drafts.length ? null : '/leads'" (cta)="clear()">
        <div class="grid cols-2">
          @for (d of filtered; track d.id) {
            <div class="card draft tone-stripe tone-{{ tone(d.status) }}" [class.flash]="flashId === d.id">
              <div class="hd">
                <span class="avatar sm round {{ avatar(leadName(d.lead_id)) }}" aria-hidden="true">{{ leadName(d.lead_id).slice(0, 1) }}</span>
                <div class="grow">
                  <h3>{{ leadName(d.lead_id) }}</h3>
                  <div class="muted small row xs">
                    <span class="tone-chip sm {{ chanCls(d.channel) }}" aria-hidden="true"><app-icon [name]="chanIcon(d.channel)" /></span>
                    {{ channelLabel(d.channel) }} · {{ date(d.created_at) }}
                  </div>
                </div>
                <span class="badge ai">IA</span>
                <app-status-badge [value]="d.status" />
              </div>
              <div class="bd">
                <div class="bubble box ai pre-line break">{{ d.content }}</div>
                @if (d.rationale) { <div class="muted small mt-2"><b>Por qué:</b> {{ d.rationale }}</div> }
              </div>
              @if (d.status === 'suggested') {
                <div class="ft">
                  <button class="btn primary sm" (click)="approve(d)" [disabled]="busy === d.id">
                    <app-icon name="check" [size]="13" /> Aprobar
                  </button>
                  <button class="btn sm" (click)="reject(d)" [disabled]="busy === d.id">
                    <app-icon name="x" [size]="13" /> Rechazar
                  </button>
                </div>
              }
            </div>
          }
        </div>
      </app-state-block>
    </div>
  `,
  styles: [
    `
      /* cards de igual altura por fila: el pie con las acciones queda siempre abajo */
      .draft { display: flex; flex-direction: column; }
      .draft .bd { flex: 1; }
    `,
  ],
})
export class MessagesPage implements OnInit {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);

  drafts: Draft[] = [];
  names: Record<string, string> = {};
  loading = true;
  error: string | null = null;
  /** Filtro de estado (en el cliente: se cargan todos para poder contar cada estado). */
  status = '';
  statusOptions = [
    { value: '', label: 'Todos' },
    { value: 'suggested', label: 'Por aprobar' },
    { value: 'approved', label: 'Aprobados' },
    { value: 'sent', label: 'Enviados' },
    { value: 'rejected', label: 'Rechazados' },
  ];
  /** Free-text filter on top of the status chips, applied client-side. */
  query = '';
  date = fmtDate;
  avatar = avatarClass;
  chanIcon = activityIcon;
  chanCls = activityClass;
  tone = draftTone;
  /** Borrador que acaba de cambiar (destello) y el que se está guardando. */
  flashId: string | null = null;
  busy: string | null = null;

  ngOnInit(): void {
    this.load();
  }

  count(status: string): number {
    return this.drafts.filter((d) => d.status === status).length;
  }

  channelLabel(c: string): string {
    return CHANNEL_LABEL[c] ?? c;
  }

  /**
   * Search what the card shows: the lead's name (resolved via `names`, since the
   * draft itself only carries `lead_id`), the channel, the message body and the
   * agent's rationale.
   */
  get filtered(): Draft[] {
    const q = norm(this.query.trim());
    const byStatus = this.status ? this.drafts.filter((d) => d.status === this.status) : this.drafts;
    if (!q) return byStatus;
    return byStatus.filter((d) =>
      [this.leadName(d.lead_id), d.channel, d.content, d.rationale]
        .filter(Boolean)
        .some((v) => norm(v).includes(q)),
    );
  }

  /** `quiet`: recarga sin esqueleto (tras aprobar/rechazar la tarjeta no debe desaparecer). */
  load(quiet = false): void {
    if (!quiet) this.loading = true;
    this.error = null;
    forkJoin({
      drafts: this.api.listDrafts(),
      leads: this.api.listLeads({}),
    }).subscribe({
      next: ({ drafts, leads }) => {
        this.drafts = drafts;
        this.names = Object.fromEntries(leads.map((l) => [l.id, l.full_name]));
        this.loading = false;
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
        this.toast.error(this.error);
      },
    });
  }

  /** Quita búsqueda y estado. */
  clear(): void {
    this.query = '';
    this.status = '';
  }

  /**
   * Distinguish "no drafts at all" from "your filters hid them": the first
   * sends the user to Leads (where drafts are generated), the second to clear them.
   */
  get emptyTitle(): string {
    const q = this.query.trim();
    if (q) return `Nada coincide con «${q}»`;
    return this.drafts.length ? 'Nada en este estado' : 'Aún no hay mensajes';
  }

  get emptyText(): string {
    if (this.query.trim()) {
      return `Ninguno de los ${this.drafts.length} mensajes coincide. Prueba con otro lead, canal o palabra del mensaje.`;
    }
    if (this.drafts.length) return 'No hay mensajes con este estado. Cambia el filtro para ver el resto.';
    return 'Los mensajes se generan desde el detalle de un lead: abre uno y pulsa «Generar mensaje».';
  }

  leadName(id: string): string {
    return this.names[id] || 'Lead';
  }

  approve(d: Draft): void {
    this.decide(d, true);
  }

  reject(d: Draft): void {
    this.decide(d, false);
  }

  private decide(d: Draft, approve: boolean): void {
    if (this.busy) return;
    this.busy = d.id;
    const req = approve ? this.api.approveDraft(d.id) : this.api.rejectDraft(d.id);
    req.subscribe({
      next: () => {
        this.busy = null;
        const who = this.leadName(d.lead_id);
        if (approve) this.toast.success(`Mensaje para ${who} aprobado.`);
        else this.toast.info(`Mensaje para ${who} rechazado.`);
        this.flashId = d.id;
        this.live.refresh(true);
        this.load(true);
      },
      error: (e) => {
        this.busy = null;
        this.toast.error(apiError(e));
      },
    });
  }
}
