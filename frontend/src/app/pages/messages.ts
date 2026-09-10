import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { forkJoin } from 'rxjs';

import { ApiService } from '../core/api.service';
import { Draft } from '../core/models';
import { apiError, fmtDate } from '../core/util';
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

@Component({
  selector: 'app-messages',
  imports: [FormsModule, StateBlock, StatusBadge],
  template: `
    <div class="topbar">
      <div>
        <h1>Mensajes sugeridos</h1>
        <div class="sub">El agente sugiere · un humano aprueba antes de enviar</div>
      </div>
    </div>
    <div class="page">
      <div class="toolbar">
        <input class="input" style="min-width:280px"
          placeholder="Buscar por lead, canal, texto o motivo…" [(ngModel)]="query" />
        <select class="select" [(ngModel)]="status" (change)="load()">
          <option value="">Todos</option>
          <option value="suggested">Sugeridos</option>
          <option value="approved">Aprobados</option>
          <option value="rejected">Rechazados</option>
          <option value="sent">Enviados</option>
        </select>
        <div class="spacer"></div>
        <span class="muted small">{{ filtered.length }} de {{ drafts.length }}</span>
      </div>

      <app-state-block [loading]="loading" [error]="error" [empty]="!filtered.length"
        [emptyTitle]="emptyTitle" [emptyText]="emptyText">
        <div class="grid cols-2">
          @for (d of filtered; track d.id) {
            <div class="card">
              <div class="hd">
                <div>
                  <h3>{{ leadName(d.lead_id) }}</h3>
                  <div class="muted small">{{ d.channel }} · {{ date(d.created_at) }}</div>
                </div>
                <span class="spacer"></span>
                <app-status-badge [value]="d.status" />
              </div>
              <div class="bd">
                <div class="bubble">{{ d.content }}</div>
                <div class="muted small" style="margin-top:8px">{{ d.rationale }}</div>
                @if (d.status === 'suggested') {
                  <div class="flex" style="margin-top:12px">
                    <button class="btn primary sm" (click)="approve(d)">Aprobar</button>
                    <button class="btn danger sm" (click)="reject(d)">Rechazar</button>
                  </div>
                }
              </div>
            </div>
          }
        </div>
      </app-state-block>
    </div>
  `,
})
export class MessagesPage implements OnInit {
  private api = inject(ApiService);

  drafts: Draft[] = [];
  names: Record<string, string> = {};
  loading = true;
  error: string | null = null;
  status = '';
  /** Free-text filter on top of the server-side `status` select, applied client-side. */
  query = '';
  date = fmtDate;

  ngOnInit(): void {
    this.load();
  }

  /**
   * Search what the card shows: the lead's name (resolved via `names`, since the
   * draft itself only carries `lead_id`), the channel, the message body and the
   * agent's rationale.
   */
  get filtered(): Draft[] {
    const q = norm(this.query.trim());
    if (!q) return this.drafts;
    return this.drafts.filter((d) =>
      [this.leadName(d.lead_id), d.channel, d.content, d.rationale]
        .filter(Boolean)
        .some((v) => norm(v).includes(q)),
    );
  }

  load(): void {
    this.loading = true;
    this.error = null;
    forkJoin({
      drafts: this.api.listDrafts(this.status || undefined),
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
      },
    });
  }

  /**
   * Distinguish "no drafts at all" from "your search hid them": the status
   * select already narrows the set server-side, so the count refers to the
   * current view, not the whole history.
   */
  get emptyTitle(): string {
    const q = this.query.trim();
    return q ? `Nada coincide con «${q}»` : 'Sin mensajes';
  }

  get emptyText(): string {
    if (this.query.trim()) {
      return `Ninguno de los ${this.drafts.length} mensajes de esta vista coincide. Prueba con otro lead, canal o palabra del mensaje.`;
    }
    return 'Genera mensajes desde el detalle de un lead.';
  }

  leadName(id: string): string {
    return this.names[id] || 'Lead';
  }

  approve(d: Draft): void {
    this.api.approveDraft(d.id).subscribe({ next: () => this.load() });
  }

  reject(d: Draft): void {
    this.api.rejectDraft(d.id).subscribe({ next: () => this.load() });
  }
}
