import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import {
  EcAppliedFilter,
  EcChatConversationSummary,
  EcChatInsight,
  EcChatResponse,
  EcChatTaskResult,
  EcCompany,
} from '../core/models';
import { apiError } from '../core/util';

interface Turn {
  role: 'user' | 'assistant';
  text: string;
  // Número de secuencia dentro del hilo (1, 2, 3…) cuando ya está persistido.
  seq?: number | null;
  // Turnos del asistente: las tareas que el orquestador planificó (1..N).
  tasks?: EcChatTaskResult[];
  // Preguntas de seguimiento que el backend calculó para este turno.
  suggestions?: string[];
}

/**
 * Agente conversacional sobre el registro de compañías de Ecuador (SuperCías).
 *
 * No es solo un buscador con burbujas: se le puede PEDIR una lista ("call
 * centers en Guayas"), CONSULTAR el panorama ("¿en qué provincia se
 * concentran?" → tarjeta de informe con los agregados de todas las
 * coincidencias, no solo de las 20 filas) o pedirle CRITERIO ("¿a cuáles
 * llamo primero?", que responde con las empresas ya mostradas y sin volver a
 * consultar la base).
 *
 * Orquestador–trabajador en el backend: cada mensaje se convierte en 0..N
 * tareas que corren en paralelo, y cada intercambio se guarda en un HILO con
 * secuencia explícita — la barra lateral lista los hilos del workspace y
 * abrirlos reproduce la conversación entera (informes y sugerencias
 * incluidos) sin re-ejecutar ninguna búsqueda.
 */
@Component({
  selector: 'app-company-search',
  imports: [FormsModule, DecimalPipe, DatePipe, RouterLink],
  styles: [
    `
      .layout { display: flex; gap: 16px; align-items: flex-start; }
      .threads { flex: none; width: 240px; position: sticky; top: 8px; }
      .threads .card { padding: 10px; }
      .thread-item { padding: 8px 10px; border-radius: 10px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; }
      .thread-item:hover { background: var(--surface-2, #f1f5f9); }
      .thread-item.active { background: var(--primary, #4f46e5); color: #fff; }
      .thread-item.active .muted { color: #e0e7ff; }
      .thread-title { font-size: 13px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .thread-meta { font-size: 11px; }
      @media (max-width: 900px) { .layout { flex-direction: column; } .threads { position: static; width: 100%; } }

      .chat { flex: 1; min-width: 0; max-width: 920px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
      .bubble-row { display: flex; align-items: flex-end; gap: 6px; }
      .bubble-row.user { justify-content: flex-end; }
      .bubble-msg {
        padding: 10px 14px; border-radius: 14px; font-size: 14px; max-width: 80%;
        line-height: 1.45; white-space: pre-line;
      }
      .bubble-row.user .bubble-msg { background: var(--primary, #4f46e5); color: #fff; border-bottom-right-radius: 4px; }
      .bubble-row.assistant .bubble-msg { background: var(--surface-2, #f1f5f9); color: var(--text, #0f172a); border-bottom-left-radius: 4px; }
      /* La secuencia del hilo, discreta: confirma el orden 1,2,3… persistido. */
      .seqno { font-size: 10px; color: var(--muted, #94a3b8); font-variant-numeric: tabular-nums; }
      .task-label { font-size: 12px; font-weight: 700; color: var(--muted, #475569); margin: 6px 0 0; text-transform: none; }
      .task-error { padding: 8px 12px; border-radius: 10px; font-size: 13px; color: var(--neg, #b91c1c); background: var(--neg-bg, #fef2f2); border: 1px solid #fecaca; }
      .filter-chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 2px; }
      .suggestions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; align-items: center; }
      .suggestion { cursor: pointer; border: 1px solid var(--border, #e5e7eb); background: var(--surface, #fff); border-radius: 999px; padding: 6px 12px; font-size: 12.5px; color: var(--muted, #475569); }
      .suggestion:hover { border-color: var(--primary, #4f46e5); color: var(--primary, #4f46e5); }
      .sug-hint { font-size: 12px; color: var(--muted, #94a3b8); }

      /* Informe: los agregados de TODAS las coincidencias. Es la respuesta a
         "¿cuántas hay / dónde están?", que una tabla de 20 filas no responde. */
      .informe { padding: 12px 14px; }
      .informe-head { font-size: 12px; font-weight: 700; color: var(--muted, #475569); margin-bottom: 10px; }
      .kpis { display: flex; flex-wrap: wrap; gap: 8px; }
      .kpi { flex: 1 1 120px; min-width: 110px; padding: 8px 10px; border-radius: 10px; background: var(--surface-2, #f8fafc); border: 1px solid var(--border, #e5e7eb); }
      .kpi b { display: block; font-size: 17px; font-variant-numeric: tabular-nums; color: var(--text, #0f172a); }
      .kpi span { font-size: 11.5px; color: var(--muted, #64748b); line-height: 1.3; display: block; }
      .bars { margin-top: 12px; }
      .bars-title { font-size: 11.5px; font-weight: 600; color: var(--muted, #64748b); margin-bottom: 5px; }
      .bar-row { display: flex; align-items: center; gap: 8px; padding: 2px 0; font-size: 12.5px; }
      .bar-label { flex: none; width: 130px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text, #0f172a); }
      .bar-track { flex: 1; height: 8px; border-radius: 999px; background: var(--surface-2, #f1f5f9); overflow: hidden; }
      .bar-fill { display: block; height: 100%; border-radius: 999px; background: var(--primary, #4f46e5); }
      .bar-num { flex: none; width: 74px; text-align: right; font-variant-numeric: tabular-nums; color: var(--muted, #64748b); }
      @media (max-width: 560px) { .bar-label { width: 88px; } }
      .composer { position: sticky; bottom: 0; display: flex; gap: 8px; padding-top: 8px; background: var(--bg, #fff); }
      .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
      .empty-hint { color: var(--muted, #64748b); text-align: center; padding: 30px 10px; }
      /* Soft-red pill shown ONLY for non-ACTIVA companies (in dissolution /
         liquidation) — the healthy majority spends zero pixels on status. */
      .status-bad { display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 600; white-space: nowrap; vertical-align: middle; color: #b91c1c; background: #fef2f2; border: 1px solid #fecaca; }
      .tel { color: inherit; text-decoration: none; }
      .tel:hover { color: var(--primary, #4f46e5); text-decoration: underline; }
      /* Registry names are long ("GONZALEZ RODRIGUEZ JUAN CARLOS…"): clamp the
         cell and let the tooltip carry the full name. */
      .rep { max-width: 190px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      /* Grey = the "representative" is another company, not a person to call. */
      .rep-company { color: var(--muted, #94a3b8); }
      /* Discreet chevron: the whole row opens the registry record (/buscar/:ruc),
         and this is the only visual hint besides cursor/hover. */
      .chev { color: var(--muted, #94a3b8); font-size: 16px; text-align: right; width: 24px; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Asistente de prospección · Ecuador</h1>
        <div class="sub">
          Pídeme empresas, pregúntame por el panorama de un sector o pídeme criterio: trabajo sobre el registro oficial (SuperCías).
          @if (catalogTotal) { <b>{{ catalogTotal | number }}</b> empresas
            @if (catalogYear) { · datos {{ catalogYear }} } }
        </div>
      </div>
    </div>

    <div class="page">
      <div class="layout">
        <aside class="threads">
          <div class="card">
            <button class="btn primary" style="width:100%" (click)="newConversation()">+ Nueva conversación</button>
            @if (threads.length) {
              <div style="margin-top:10px; display:flex; flex-direction:column; gap:2px">
                @for (c of threads; track c.id) {
                  <div class="thread-item" [class.active]="c.id === activeId" (click)="openConversation(c.id)">
                    <span class="thread-title">{{ c.title || 'Sin título' }}</span>
                    <span class="thread-meta muted">{{ c.message_count }} mensajes · {{ c.updated_at | date: 'dd/MM HH:mm' }}</span>
                  </div>
                }
              </div>
            } @else {
              <div class="muted small" style="margin-top:10px; text-align:center">Aún no hay conversaciones guardadas.</div>
            }
          </div>
        </aside>

        <div class="chat">
        @if (!turns.length && !loadingThread) {
          <div class="empty-hint">
            <div style="font-size:30px">💬</div>
            <h3 style="margin:8px 0 4px">¿En qué te ayudo?</h3>
            <div>
              Escríbelo como se lo dirías a un colega: pídeme una <b>lista</b> ("call centers en Guayas"),
              pregúntame por el <b>panorama</b> ("¿en qué provincia se concentran?") o pídeme <b>criterio</b>
              ("¿a cuáles llamo primero?"). Cada conversación guarda su historial, así que puedes refinar
              con "de esas, solo las de Guayas". Por ejemplo:
            </div>
            <div class="suggestions" style="justify-content:center">
              @for (s of suggestions; track s) {
                <span class="suggestion" (click)="useSuggestion(s)">{{ s }}</span>
              }
            </div>
          </div>
        }
        @if (loadingThread) {
          <div class="empty-hint"><span class="spinner" style="width:16px;height:16px;border-width:2px"></span> Cargando conversación…</div>
        }

        @for (t of turns; track $index; let isLast = $last) {
          <div class="bubble-row {{ t.role }}">
            @if (t.role === 'assistant' && t.seq) { <span class="seqno" title="Posición en la secuencia del hilo">#{{ t.seq }}</span> }
            <div class="bubble-msg">{{ t.text }}</div>
            @if (t.role === 'user' && t.seq) { <span class="seqno" title="Posición en la secuencia del hilo">#{{ t.seq }}</span> }
          </div>

          @if (t.role === 'assistant') {
            @for (task of t.tasks ?? []; track $index) {
              @if ((t.tasks ?? []).length > 1 && task.label) {
                <div class="task-label">{{ task.label }} · {{ task.total | number }} coincidencias</div>
              }
              @if (task.error) {
                <div class="task-error">⚠️ No se pudo ejecutar esta búsqueda.</div>
              }
              @if (hasFilter(task.applied_filter)) {
                <div class="filter-chips">
                  @if (task.applied_filter.q) { <span class="badge blue">🔎 {{ task.applied_filter.q }}</span> }
                  @if (task.applied_filter.province) { <span class="badge gray">📍 {{ task.applied_filter.province }}</span> }
                  @if (task.applied_filter.min_revenue) { <span class="badge gray">ventas ≥ {{ money(task.applied_filter.min_revenue) }}</span> }
                  @if (task.applied_filter.max_revenue) { <span class="badge gray">ventas ≤ {{ money(task.applied_filter.max_revenue) }}</span> }
                  @if (task.applied_filter.min_employees) { <span class="badge gray">≥ {{ task.applied_filter.min_employees }} empleados</span> }
                  @if (task.applied_filter.max_employees) { <span class="badge gray">≤ {{ task.applied_filter.max_employees }} empleados</span> }
                  @if (task.applied_filter.exclude_defunct) { <span class="badge gray">sin empresas en liquidación</span> }
                  @if (task.applied_filter.legal_status) { <span class="badge gray">{{ statusChip(task.applied_filter.legal_status!) }}</span> }
                  @if (task.applied_filter.city) { <span class="badge gray">📍 {{ task.applied_filter.city }}</span> }
                  @if (task.applied_filter.has_phone) { <span class="badge gray">con teléfono ☎</span> }
                </div>
              }
              <!-- Informe: agregados de TODAS las coincidencias (solo en los
                   turnos de consulta). Responde "¿cuántas y dónde?", que la
                   tabla de 20 filas no puede responder. -->
              @if (task.insight; as ins) {
                @if (ins.total) {
                  <div class="card informe">
                    <div class="informe-head">📊 Panorama de las {{ ins.total | number }} coincidencias</div>
                    <div class="kpis">
                      <div class="kpi">
                        <b>{{ ins.with_phone | number }}</b>
                        <span>con teléfono marcable ({{ pct(ins.with_phone, ins.total) }}%)</span>
                      </div>
                      <div class="kpi">
                        <b>{{ ins.high_fit | number }}</b>
                        <span>alta afinidad con contact center</span>
                      </div>
                      <div class="kpi">
                        <b>{{ ins.with_financials | number }}</b>
                        <span>con estados financieros</span>
                      </div>
                      @if (ins.revenue_total) {
                        <div class="kpi"><b>{{ money(ins.revenue_total) }}</b><span>facturación sumada</span></div>
                      }
                      @if (avgEmployees(ins); as avg) {
                        <div class="kpi"><b>{{ avg | number }}</b><span>empleados promedio</span></div>
                      }
                    </div>
                    @if (ins.by_province.length > 1) {
                      <div class="bars">
                        <div class="bars-title">Por provincia</div>
                        @for (b of ins.by_province; track b.label) {
                          <div class="bar-row">
                            <span class="bar-label" [title]="b.label">{{ b.label }}</span>
                            <span class="bar-track">
                              <span class="bar-fill" [style.width.%]="share(b.count, ins.by_province[0].count)"></span>
                            </span>
                            <span class="bar-num">{{ b.count | number }} · {{ pct(b.count, ins.total) }}%</span>
                          </div>
                        }
                      </div>
                    }
                    @if (ins.by_activity.length > 1) {
                      <div class="bars">
                        <div class="bars-title">Actividades más frecuentes</div>
                        @for (b of ins.by_activity; track b.label) {
                          <div class="bar-row">
                            <span class="bar-label" style="width:auto; flex:1" [title]="b.label">{{ b.label }}</span>
                            <span class="bar-num">{{ b.count | number }}</span>
                          </div>
                        }
                      </div>
                    }
                  </div>
                }
              }
              @if (task.results.length) {
                <div class="card">
                  <div class="table-wrap" style="border:0">
                    <table class="tbl">
                      <thead><tr><th>Empresa</th><th class="num" title="Probabilidad de que necesite un contact center tipo Genesys (sector + tamaño + ventas)">Genesys</th><th>Teléfono</th><th>Representante</th><th>Ciudad</th><th class="num">Facturación</th><th class="num">Empleados</th><th></th></tr></thead>
                      <tbody>
                        @for (c of ranked(task); track c.id) {
                          <!-- Activity lives in the row tooltip: it is context, not
                               something a seller scans column-by-column. The whole
                               row opens the registry record (cursor/hover come from
                               the global .tbl styles). -->
                          <tr [routerLink]="['/buscar', c.ruc]" [title]="c.activity || ''">
                            <td class="cell-name">
                              {{ c.name }} <span class="muted small mono">{{ c.ruc }}</span>
                              @if (inactive(c)) { <span class="status-bad" title="Situación legal en el registro — no está activa">{{ c.legal_status }}</span> }
                            </td>
                            <td class="num">
                              <span class="badge" [title]="c.genesys_reason"
                                [style.background]="genesysBg(c.genesys_tier)"
                                [style.color]="genesysColor(c.genesys_tier)"
                                [style.border]="'1px solid ' + genesysColor(c.genesys_tier) + '40'">
                                {{ c.genesys_score }} · {{ c.genesys_tier }}
                              </span>
                            </td>
                            <td class="small">
                              <!-- stopPropagation: tapping the phone must dial, not
                                   also navigate the row to the detail page. -->
                              @if (c.phone) { <a class="tel mono" [href]="'tel:' + c.phone" (click)="$event.stopPropagation()">{{ c.phone }}</a> }
                              @else { <span class="muted">—</span> }
                            </td>
                            <td class="small">
                              @if (c.legal_rep_name) {
                                <div class="rep" [class.rep-company]="c.legal_rep_is_company" [title]="repTitle(c)">{{ c.legal_rep_name }}</div>
                                @if (c.legal_rep_title) { <div class="rep muted small">{{ c.legal_rep_title }}</div> }
                              } @else { <span class="muted">—</span> }
                            </td>
                            <td class="small">{{ c.city || c.province || '—' }}</td>
                            <td class="num">{{ c.revenue !== null && c.revenue !== undefined ? money(c.revenue) : '—' }}</td>
                            <td class="num">{{ c.employees !== null && c.employees !== undefined ? (c.employees | number) : '—' }}</td>
                            <td class="chev">›</td>
                          </tr>
                        }
                      </tbody>
                    </table>
                  </div>
                  @if (task.total > task.results.length) {
                    <div class="muted small" style="padding:8px 14px">
                      Mostrando {{ task.results.length }} de {{ task.total | number }} coincidencias — afina con más criterios (provincia, tamaño, sector).
                    </div>
                  }
                </div>
              }
            }
            <!-- Sugerencias del turno: solo bajo la ÚLTIMA respuesta, que es
                 donde el usuario está decidiendo qué preguntar ahora. -->
            @if (isLast && !loading && (t.suggestions ?? []).length) {
              <div class="suggestions">
                <span class="sug-hint">Sigue con:</span>
                @for (s of t.suggestions ?? []; track s) {
                  <span class="suggestion" (click)="useSuggestion(s)">{{ s }}</span>
                }
              </div>
            }
          }
        }

        @if (loading) {
          <div class="bubble-row assistant"><div class="bubble-msg"><span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Planificando y buscando…</div></div>
        }
        @if (error) {
          <div style="padding:10px 14px; border-radius:10px; color:var(--neg); background:var(--neg-bg); border:1px solid #fecaca">⚠️ {{ error }}</div>
        }

        <div class="composer">
          <input class="input" style="flex:1" placeholder="Ej: BPOs en Pichincha con ventas sobre 1 millón y más de 50 empleados"
            [(ngModel)]="draft" (keyup.enter)="send()" [disabled]="loading" />
          <button class="btn primary" (click)="send()" [disabled]="loading || draft.trim().length < 3">Enviar</button>
        </div>
        </div>
      </div>
    </div>
  `,
})
export class CompanySearchPage implements OnInit {
  private api = inject(ApiService);

  turns: Turn[] = [];
  draft = '';
  loading = false;
  loadingThread = false;
  error: string | null = null;
  catalogTotal = 0;
  catalogYear: number | null = null;

  // Hilos persistidos del workspace + el hilo activo.
  threads: EcChatConversationSummary[] = [];
  activeId: string | null = null;

  // Arranque del hilo: dos ejemplos de búsqueda y dos de consulta, para que
  // se vea desde el primer segundo que esto contesta preguntas, no solo lista.
  suggestions = [
    'Call centers en Pichincha con más de 100 empleados',
    '¿En qué provincia se concentran los call centers?',
    'Las BPO más grandes del Ecuador por facturación',
    '¿Cuántas empresas de software en Guayas tienen teléfono?',
  ];

  ngOnInit(): void {
    this.api.ecCatalogStats().subscribe({
      next: (s) => {
        this.catalogTotal = s.total;
        this.catalogYear = s.latest_year;
      },
      error: () => {},
    });
    this.refreshThreads();
  }

  refreshThreads(): void {
    this.api.ecChatConversations().subscribe({
      next: (r) => (this.threads = r.items),
      error: () => {},
    });
  }

  newConversation(): void {
    this.activeId = null;
    this.turns = [];
    this.error = null;
    this.draft = '';
  }

  openConversation(id: string): void {
    if (this.loading || id === this.activeId) return;
    this.loadingThread = true;
    this.error = null;
    this.turns = [];
    this.api.ecChatConversation(id).subscribe({
      next: (conv) => {
        this.loadingThread = false;
        this.activeId = conv.id;
        // Reproduce el hilo desde su historial persistido, en secuencia.
        this.turns = conv.messages.map((m) => ({
          role: m.role,
          text: m.content,
          seq: m.seq,
          tasks: m.role === 'assistant' ? (m.payload?.tasks ?? []) : undefined,
          // Las sugerencias se guardaron con el turno: el hilo se reabre con
          // los mismos chips con los que se respondió.
          suggestions: m.role === 'assistant' ? (m.payload?.suggestions ?? []) : undefined,
        }));
      },
      error: (e) => {
        this.loadingThread = false;
        this.error = apiError(e);
      },
    });
  }

  useSuggestion(s: string): void {
    this.draft = s;
    this.send();
  }

  send(): void {
    const message = this.draft.trim();
    if (message.length < 3 || this.loading) return;
    this.turns.push({ role: 'user', text: message, seq: null });
    this.draft = '';
    this.loading = true;
    this.error = null;
    this.api.ecChat(message, this.activeId).subscribe({
      next: (res) => {
        this.loading = false;
        // El backend confirma el hilo y la posición de cada turno.
        this.activeId = res.conversation_id ?? this.activeId;
        const userTurn = this.turns[this.turns.length - 1];
        if (userTurn?.role === 'user' && res.seq) userTurn.seq = res.seq - 1;
        this.turns.push({
          role: 'assistant',
          text: res.answer,
          seq: res.seq,
          tasks: this.toTasks(res),
          suggestions: res.suggestions ?? [],
        });
        this.refreshThreads();
      },
      error: (e) => {
        this.loading = false;
        this.error = apiError(e);
      },
    });
  }

  /** Tareas del turno: las del orquestador, o (backend antiguo) la forma
   * clásica de una sola búsqueda reconstruida como única tarea.
   * Un array VACÍO es legítimo — una consulta respondida con el historial no
   * ejecuta ninguna tarea — así que solo se reconstruye si no viene el campo. */
  private toTasks(res: EcChatResponse): EcChatTaskResult[] {
    if (res.tasks) return res.tasks;
    return [
      {
        label: '',
        lookup: false,
        applied_filter: res.applied_filter,
        total: res.total,
        results: res.results,
      },
    ];
  }

  hasFilter(f: EcAppliedFilter | undefined): boolean {
    if (!f) return false;
    return !!(
      f.q || f.province || f.min_revenue || f.max_revenue ||
      f.min_employees || f.max_employees ||
      f.legal_status || f.city || f.has_phone || f.exclude_defunct
    );
  }

  /** The server already returns rows in the requested order (order_by in the
   * applied filter — e.g. "las 20 principales por facturación"). Re-sorting
   * here by genesys_score would contradict both that order and the answer
   * text, so we only sort client-side when genesys_score IS the requested
   * key, or when an older backend sent no order_by at all. */
  ranked(task: EcChatTaskResult): EcCompany[] {
    const orderBy = task.applied_filter?.order_by;
    if (orderBy && orderBy !== 'genesys_score') return task.results;
    return [...task.results].sort((a, b) => b.genesys_score - a.genesys_score);
  }

  /** ~19% of the registry is in dissolution/liquidation. Flag ONLY those with
   * a badge; the healthy majority (ACTIVA) spends no space on status. */
  inactive(c: EcCompany): boolean {
    return !!c.legal_status && c.legal_status.trim().toUpperCase() !== 'ACTIVA';
  }

  /** Tooltip for the representative cell: warn when the "representative" is
   * another company (never someone to call); otherwise show the full name,
   * which the cell's ellipsis may have cut. */
  repTitle(c: EcCompany): string {
    if (c.legal_rep_is_company) return 'Es otra empresa, no una persona';
    return c.legal_rep_name || '';
  }

  /** Chip label for the SITUACIÓN LEGAL filter: "solo <situación>" reads as
   * the user's intent (solo activa, solo disolución…). */
  statusChip(status: string): string {
    return `solo ${status.trim().toLowerCase()}`;
  }

  genesysColor(tier: string): string {
    return tier === 'alto' ? '#dc2626' : tier === 'medio' ? '#d97706' : '#64748b';
  }

  genesysBg(tier: string): string {
    return tier === 'alto' ? '#fef2f2' : tier === 'medio' ? '#fffbeb' : '#f1f5f9';
  }

  /** Porcentaje redondeado sobre el total del conjunto analizado. */
  pct(part: number, total: number): number {
    if (!total) return 0;
    return Math.round((100 * part) / total);
  }

  /** Ancho de la barra RELATIVO al líder (no al total): con una provincia al
   * 40% el resto queda visible, que es lo que hace legible el reparto. */
  share(count: number, top: number): number {
    if (!top) return 0;
    return Math.max(3, Math.round((100 * count) / top));
  }

  /** Promedio solo sobre las empresas que declararon empleados (si el
   * denominador fuera el total, el promedio mentiría hacia abajo). */
  avgEmployees(ins: EcChatInsight): number | null {
    if (!ins.employees_total || !ins.with_employees) return null;
    return Math.round(ins.employees_total / ins.with_employees);
  }

  money(value: number): string {
    const abs = Math.abs(value);
    if (abs >= 1_000_000) return `US$ ${(value / 1_000_000).toFixed(1)}M`;
    if (abs >= 1_000) return `US$ ${(value / 1_000).toFixed(0)}K`;
    return `US$ ${value.toFixed(0)}`;
  }
}
