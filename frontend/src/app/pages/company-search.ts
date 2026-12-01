import { DatePipe, DecimalPipe } from '@angular/common';
import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../core/api.service';
import {
  CountryChoice,
  COUNTRY_CHOICES,
  Indicator,
  buildIndicators,
  countriesFor,
  intEs,
  money as fmtMoney,
  quickActions,
  sortPatch,
  sourceUnavailable,
  useCasesLine,
} from '../core/discovery';
import { StepsWatch } from '../core/steps-watch';
import {
  EcAppliedFilter,
  EcChatConversationSummary,
  EcChatInsight,
  EcChatPatch,
  EcChatResponse,
  EcChatState,
  EcChatTaskResult,
  EcCompany,
  ProductInfo,
  ProgressStep,
  SalesIntel,
} from '../core/models';
import { ToastService } from '../core/toast.service';
import { tierClass } from '../core/tones';
import { apiError } from '../core/util';
import { ActiveFilters } from '../shared/active-filters';
import { AgentTrace } from '../shared/agent-trace';
import { CompanyDrawer } from '../shared/company-drawer';
import { DiscoveryResults } from '../shared/discovery-results';
import { SalesIntelCard } from '../shared/sales-intel-card';

const HISTORY_KEY = 'seteinfo.descubrimiento.historial';

function readHistoryOpen(): boolean {
  try {
    return localStorage.getItem(HISTORY_KEY) === '1';
  } catch {
    return false;
  }
}

interface Turn {
  role: 'user' | 'assistant';
  text: string;
  // Número de secuencia dentro del hilo (1, 2, 3…) cuando ya está persistido.
  seq?: number | null;
  // Turnos del asistente: las tareas que el orquestador planificó (1..N).
  tasks?: EcChatTaskResult[];
  // Preguntas de seguimiento que el backend calculó para este turno.
  suggestions?: string[];
  // Estado de la búsqueda (filtros, producto, orden). Ausente con un backend anterior.
  state?: EcChatState | null;
  // Paso a paso de lo que hicieron los agentes para contestar este turno.
  steps?: ProgressStep[];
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
 *
 * También INVESTIGA una empresa para venta ("Investiga a <empresa> para
 * venta", o el botón de cada fila): la ficha de venta (dolor, enfoque,
 * decisores, señales) aparece en el hilo como un turno más del asistente.
 */
import { Icon } from '../shared/icon';
@Component({
  selector: 'app-company-search',
  imports: [FormsModule, DecimalPipe, DatePipe, AgentTrace, SalesIntelCard, Icon, ActiveFilters, DiscoveryResults, CompanyDrawer],
  styles: [
    `
      /* ======================= Descubrimiento de empresas =======================
         Pantalla de referencia del design system: investigación comercial asistida por IA.
         Usuario = burbuja violeta (IA es violeta); asistente = tarjeta blanca con avatar ✦;
         métricas en tarjetas; redactor flotante pegado abajo. */
      :host { display: block; }
      .chat-layout { display: grid; grid-template-columns: minmax(0, 1fr); gap: var(--sp-5); align-items: start; }
      .chat-layout.with-history { grid-template-columns: 280px minmax(0, 1fr); }
      .threads { position: sticky; top: calc(var(--topbar-h) + 8px); min-width: 0; animation: rise var(--dur-in) var(--ease) both; }
      .threads .card { border-radius: var(--radius-lg); }
      .thread-list { max-height: calc(100vh - 200px); overflow-y: auto; }
      .thread-item { flex-direction: column; align-items: stretch; gap: 2px; padding: 10px 12px; border-radius: var(--radius-md); }
      .thread-title { font-size: var(--fs-sm); font-weight: 500; color: var(--text); }
      .thread-item.active .thread-title { font-weight: 600; color: var(--brand-ink); }
      @media (max-width: 1100px) {
        .chat-layout.with-history { grid-template-columns: minmax(0, 1fr); }
        .threads { position: static; }
        .thread-list { max-height: 220px; }
      }

      .chat { width: 100%; max-width: 1240px; margin: 0 auto; gap: var(--sp-5); }

      /* --- Cabecera: indicador de catálogo --- */
      .catalog-pill {
        display: inline-flex; align-items: center; gap: 8px; min-height: var(--control-h); padding: 6px 14px;
        border: 1px solid var(--border); border-radius: var(--radius-pill); background: var(--surface);
        font-size: var(--fs-sm); color: var(--text-2); box-shadow: var(--shadow-xs); white-space: nowrap;
      }
      .catalog-pill b { font: 600 var(--fs-sm)/1 var(--font-display); color: var(--text); font-variant-numeric: tabular-nums; }
      .catalog-pill .live { width: 7px; height: 7px; border-radius: 50%; background: var(--pos-solid); box-shadow: 0 0 0 3px var(--pos-bg); }

      /* --- Panel de búsqueda (glass + degradado localizado) --- */
      .search-head {
        position: relative; overflow: hidden; padding: var(--sp-5); border-radius: var(--radius-lg);
        background: var(--glass); backdrop-filter: saturate(1.6) blur(14px);
      }
      .search-head::after {
        content: ''; position: absolute; right: -80px; bottom: -120px; width: 420px; height: 260px; pointer-events: none;
        background: radial-gradient(closest-side, rgba(196, 248, 42, 0.35), transparent),
                    radial-gradient(closest-side at 30% 30%, rgba(99, 91, 255, 0.14), transparent);
        filter: blur(8px);
      }
      .search-head > * { position: relative; z-index: 1; }
      .search-head .controls { display: flex; flex-wrap: wrap; gap: var(--sp-4) var(--sp-6); align-items: flex-end; }
      .search-head .ctl { display: flex; flex-direction: column; gap: 8px; font-size: var(--fs-xs); font-weight: 500; color: var(--text-2); }
      .search-head .ctl .select { min-width: 280px; min-height: 40px; }
      .use-cases { font-size: var(--fs-sm); color: var(--muted); margin-top: var(--sp-3); }
      .quick { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: var(--sp-4); }
      .quick .btn { min-height: 40px; padding: 8px 16px; border-radius: 12px; font-size: var(--fs-sm); }
      .quick .btn app-icon { color: var(--muted); transition: color var(--dur-fast); }
      .quick .btn:hover:not(:disabled) { transform: translateY(-1px); box-shadow: var(--shadow-md); }
      .quick .btn:hover:not(:disabled) app-icon { color: var(--ai-ink); }
      .quick .btn.primary app-icon { color: var(--brand-ink); }
      .quick-hint { font-size: var(--fs-xs); color: var(--muted); margin-top: var(--sp-3); }

      /* --- Bienvenida --- */
      .welcome { text-align: center; padding: var(--sp-6) var(--sp-4) var(--sp-4); }
      .welcome .orb {
        width: 56px; height: 56px; margin: 0 auto; border-radius: 18px; display: grid; place-items: center;
        background: var(--ai-grad); color: #fff; box-shadow: var(--shadow-ai);
      }
      .welcome h4 { margin: var(--sp-4) 0 var(--sp-2); font: 600 var(--fs-xl)/1.2 var(--font-display); letter-spacing: -0.02em; }
      .welcome .intro { max-width: 68ch; margin: 0 auto; color: var(--text-2); font-size: var(--fs-base); line-height: 1.6; }
      .welcome .intro b { font-weight: 600; color: var(--text); }
      .welcome .starter { justify-content: center; max-width: 760px; margin: var(--sp-5) auto 0; }

      /* --- Mensajes --- */
      .bubble-row { display: flex; align-items: flex-start; gap: var(--sp-3); animation: rise var(--dur-in) var(--ease) both; }
      .bubble-row.user { justify-content: flex-end; align-items: center; }
      .bubble-msg { font-size: var(--fs-base); line-height: 1.6; white-space: pre-line; overflow-wrap: anywhere; min-width: 0; }
      .bubble-row.user .bubble-msg {
        max-width: min(78%, 64ch); padding: 11px 18px; border-radius: 18px 18px 6px 18px;
        background: var(--ai-grad); color: #fff; font-weight: 500; box-shadow: var(--shadow-ai);
      }
      .bubble-row.assistant .bubble-msg {
        flex: 1; max-width: 920px; padding: 16px 20px; border-radius: 6px 18px 18px 18px;
        background: var(--surface); color: var(--text); border: 1px solid var(--border); box-shadow: var(--shadow);
      }
      .ai-avatar {
        flex: none; width: 36px; height: 36px; border-radius: 12px; display: grid; place-items: center;
        background: var(--ai-soft); color: var(--ai); border: 1px solid var(--ai-border);
      }
      .ai-avatar.thinking { animation: ai-breathe 1.6s ease-in-out infinite; }
      @keyframes ai-breathe { 50% { box-shadow: 0 0 0 6px color-mix(in srgb, var(--ai) 14%, transparent); } }
      .ai-meta { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; font-size: var(--fs-xs); color: var(--muted); }
      .ai-meta b { font-weight: 600; color: var(--ai-ink); }
      /* Bloque del asistente: lo que cuelga de su respuesta se alinea con el texto, no con el avatar. */
      .ai-block { display: flex; flex-direction: column; gap: var(--sp-4); padding-left: 48px; min-width: 0; }
      .chips .chip { white-space: normal; max-width: 100%; text-align: left; overflow-wrap: anywhere; }
      .seqno { font: 500 11px/1 var(--font-mono); color: var(--muted-2); font-variant-numeric: tabular-nums; }
      .skel-bubble { width: 220px; height: 40px; border-radius: 18px; }
      .thinking-text { display: inline-flex; align-items: center; gap: 10px; color: var(--text-2); }

      /* Traza de agentes (colapsada por defecto) */
      .trace-done { font-size: var(--fs-sm); color: var(--text-2); }
      .trace-done summary {
        display: inline-flex; align-items: center; gap: 8px; cursor: pointer; list-style: none; padding: 6px 12px 6px 8px;
        border-radius: var(--radius-pill); border: 1px solid var(--ai-border); background: var(--ai-soft); color: var(--ai-ink);
        font-weight: 500; transition: background var(--dur-fast);
      }
      .trace-done summary::-webkit-details-marker { display: none; }
      .trace-done summary:hover { background: var(--ai-hover); }
      .trace-done summary .chev { transition: transform var(--dur-fast) var(--ease); }
      .trace-done[open] summary .chev { transform: rotate(180deg); }
      .trace-done[open] summary { margin-bottom: var(--sp-3); }
      .trace-live { margin-left: 48px; }
      .task-label { font: 600 var(--fs-sm)/1.4 var(--font-display); color: var(--text); }

      /* --- Métricas del resultado (tarjetas) --- */
      .indicators { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: var(--sp-4); }
      .indic {
        position: relative; overflow: hidden; text-align: left; font: inherit; color: inherit; width: 100%;
        display: flex; align-items: center; gap: var(--sp-4); padding: 18px 20px; border-radius: var(--radius);
        border: 1px solid var(--border); background: var(--surface); box-shadow: var(--shadow);
      }
      .indic .ico {
        flex: none; width: 44px; height: 44px; border-radius: 14px; display: grid; place-items: center;
        background: var(--ai-soft); color: var(--ai);
      }
      .indic[data-key='found'] .ico { background: var(--brand); color: var(--brand-ink); }
      .indic[data-key='phone'] .ico { background: var(--info-bg); color: var(--info); }
      .indic[data-key='people'] .ico { background: var(--surface-3); color: var(--text-2); }
      .indic[data-key='found'] {
        border-color: var(--brand-border);
        background: linear-gradient(120deg, var(--surface) 30%, var(--brand-soft) 100%);
      }
      /* textura de puntos, solo en la métrica principal (como la referencia) */
      .indic[data-key='found']::after {
        content: ''; position: absolute; right: 0; top: 0; bottom: 0; width: 45%; pointer-events: none;
        background-image: radial-gradient(rgba(124, 179, 5, 0.45) 1px, transparent 1.4px); background-size: 7px 7px;
        -webkit-mask: linear-gradient(90deg, transparent, #000 60%); mask: linear-gradient(90deg, transparent, #000 60%);
        opacity: 0.7;
      }
      .indic .txt { min-width: 0; position: relative; z-index: 1; }
      button.indic { cursor: pointer; transition: border-color var(--dur-fast), box-shadow var(--dur-fast), transform var(--dur-fast) var(--ease); }
      button.indic:hover:not(:disabled) { border-color: var(--border-strong); box-shadow: var(--shadow-md); transform: translateY(-2px); }
      button.indic:disabled { cursor: default; }
      .indic.on { border-color: var(--brand-hover); box-shadow: 0 0 0 3px var(--brand-soft), var(--shadow); }
      .indic .n { font: 700 32px/1.05 var(--font-display); letter-spacing: -0.03em; font-variant-numeric: tabular-nums; color: var(--text); }
      .indic .l { font-size: var(--fs-sm); font-weight: 500; margin-top: 4px; color: var(--text-2); }
      .indic .s { font-size: var(--fs-xs); color: var(--muted); }

      /* --- Panorama --- */
      .insight-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: var(--sp-3); }
      .insight-grid .stat { text-align: left; background: var(--surface-2); border-color: transparent; }
      .bar-row { display: grid; grid-template-columns: 160px minmax(0, 1fr) auto; align-items: center; gap: var(--sp-3); padding: 5px 0; font-size: var(--fs-sm); }
      .bar-row.noviz { grid-template-columns: minmax(0, 1fr) auto; }
      .bar-label { color: var(--text); min-width: 0; }
      .bar-row .meter { height: 8px; }
      .bar-row .meter > i { background: linear-gradient(90deg, var(--ai) 0%, var(--ai-light) 100%); }
      .bar-num { min-width: 78px; text-align: right; font: 500 var(--fs-xs)/1.4 var(--font-mono); color: var(--muted); }
      @media (max-width: 560px) { .bar-row { grid-template-columns: 96px minmax(0, 1fr) auto; } }

      /* --- Estados de la tabla --- */
      .refreshing { display: flex; align-items: center; gap: var(--sp-2); font-size: var(--fs-sm); color: var(--muted); }
      .unavailable, .empty-res { text-align: center; padding: var(--sp-6) var(--sp-4); }
      .unavailable h4, .empty-res h4 { margin: var(--sp-3) 0 var(--sp-1); font: 600 var(--fs-md)/1.3 var(--font-display); }
      .results-card { overflow: hidden; }

      /* --- Redactor flotante --- */
      .composer {
        position: sticky; bottom: 0; z-index: 3; padding: var(--sp-4) 0 var(--sp-5);
        background: linear-gradient(to bottom, transparent, var(--bg) 40%);
      }
      .composer-box {
        display: flex; align-items: center; gap: var(--sp-2); padding: 8px 8px 8px 16px;
        border: 1px solid var(--border); border-radius: var(--radius-lg);
        background: var(--glass); backdrop-filter: saturate(1.6) blur(16px);
        box-shadow: var(--shadow-md); transition: border-color var(--dur-fast), box-shadow var(--dur-fast);
      }
      .composer-box:focus-within { border-color: var(--ai-border); box-shadow: 0 0 0 4px var(--focus), var(--shadow-md); }
      .composer-box .spark { flex: none; color: var(--ai); display: grid; place-items: center; }
      .composer-box .input {
        flex: 1; min-width: 0; border: 0; box-shadow: none; background: transparent; min-height: 44px; padding: 8px 4px;
        font-size: var(--fs-md);
      }
      .composer-box .input:focus { box-shadow: none; }
      .composer-box .btn.primary { min-height: 44px; padding: 10px 20px; border-radius: 14px; font-size: var(--fs-base); }
      .composer-hint { text-align: center; font-size: var(--fs-xs); color: var(--muted); margin-top: 8px; }

      @media (max-width: 720px) {
        .ai-block, .trace-live { padding-left: 0; margin-left: 0; }
        .ai-avatar { width: 30px; height: 30px; border-radius: 10px; }
        .bubble-row.assistant .bubble-msg { padding: 14px 16px; }
        .bubble-row.user .bubble-msg { max-width: 88%; }
        .search-head { padding: var(--sp-4); }
        .search-head .ctl, .search-head .ctl .select { width: 100%; min-width: 0; }
        .search-head .segmented { width: 100%; }
        .search-head .segmented > button { flex: 1; }
        .indic .n { font-size: 28px; }
        .composer-box .btn.primary .lbl { display: none; }
        .composer-box .btn.primary { padding: 10px 14px; }
      }
      @media (prefers-reduced-motion: reduce) {
        .ai-avatar.thinking { animation: none; }
      }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Descubrimiento de empresas</h1>
      </div>
      <div class="actions">
        @if (catalogTotal) {
          <span class="catalog-pill" title="Empresas en el catálogo SuperCías cargado">
            <span class="live" aria-hidden="true"></span>
            <b>{{ catalogTotal | number }}</b> empresas
            @if (catalogYear) { <span class="muted">· datos {{ catalogYear }}</span> }
          </span>
        }
        <button type="button" class="btn toggle" [attr.aria-expanded]="historyOpen" aria-controls="threads-panel" (click)="toggleHistory()">
          <app-icon name="clock" [size]="16" /> Historial
          @if (threads.length) { <span class="count">{{ threads.length }}</span> }
        </button>
        <button type="button" class="btn primary" (click)="newConversation()"><app-icon name="plus" [size]="16" /> Nueva conversación</button>
      </div>
    </div>

    <div class="page">
      <div class="chat-layout" [class.with-history]="historyOpen">
        @if (historyOpen) {
        <aside class="threads" id="threads-panel" aria-label="Conversaciones guardadas">
          <div class="card">
            <div class="bd tight stack md">
              <div class="flex">
                <div class="section-title grow">Conversaciones</div>
                <button type="button" class="btn sm ghost" title="Ocultar historial" aria-label="Ocultar historial" (click)="toggleHistory()"><app-icon name="x" [size]="14" /></button>
              </div>
              @if (threads.length) {
                <div>
                  <div class="list thread-list">
                    @for (c of threads; track c.id) {
                      <div class="list-item thread-item" [class.active]="c.id === activeId" (click)="openConversation(c.id); closeHistoryIfNarrow()">
                        <span class="thread-title truncate">{{ c.title || 'Sin título' }}</span>
                        <span class="muted text-xs">{{ c.message_count }} mensajes · {{ c.updated_at | date: 'dd/MM HH:mm' }}</span>
                      </div>
                    }
                  </div>
                </div>
              } @else if (threadsLoading) {
                <div class="stack sm" role="status" aria-label="Cargando conversaciones…"><div class="skeleton line"></div><div class="skeleton line short"></div></div>
              } @else {
                <div class="muted small text-center">Aún no hay conversaciones guardadas.</div>
              }
            </div>
          </div>
        </aside>
        }

        <div class="chat stack">
          <section class="card glass search-head" aria-label="Cabecera de búsqueda">
            <div class="controls">
              <div class="ctl">
                <span id="lbl-country">País</span>
                <div class="segmented" role="group" aria-labelledby="lbl-country">
                  @for (c of countryChoices; track c.key) {
                    <button type="button" [class.on]="country === c.key" [attr.aria-pressed]="country === c.key" (click)="country = c.key">{{ c.label }}</button>
                  }
                </div>
              </div>
              @if (products.length) {
                <label class="ctl">Solución SETEINFO
                  <select class="select sm" [(ngModel)]="product" aria-label="Solución SETEINFO">
                    <option value="">Cualquier solución</option>
                    @for (p of products; track p.key) { <option [value]="p.key">{{ p.name }}</option> }
                  </select>
                </label>
              }
            </div>
            @if (useCases) { <div class="use-cases">Casos de uso: {{ useCases }}</div> }
            <div class="quick" role="group" aria-label="Accesos rápidos">
              @for (q of quick(); track q.key) {
                <button type="button" class="btn" [class.primary]="q.key === 'buscar'" [class.ai]="q.key === 'oportunidades' || q.key === 'mercado'" [title]="q.hint" [disabled]="busy" (click)="ask(q.phrase)">
                  <app-icon [name]="quickIcon(q.key)" [size]="16" /> {{ q.label }}
                </button>
              }
            </div>
            <div class="quick-hint">Encontrar contactos: por ahora devuelve empresas con teléfono corporativo; aún no identificamos personas.</div>
          </section>

          @if (!turns.length && !loadingThread) {
            <div class="welcome">
              <span class="orb" aria-hidden="true"><app-icon name="sparkles" [size]="26" /></span>
              <h4>¿En qué te ayudo?</h4>
              <div class="intro">
                Escríbelo como se lo dirías a un colega: pídeme una <b>lista</b> ("call centers en Guayas"),
                pregúntame por el <b>panorama</b> ("¿en qué provincia se concentran?"), pídeme <b>criterio</b>
                ("¿a cuáles llamo primero?") o que <b>investigue una empresa para venta</b>
                ("Investiga a Konecta para venta": te devuelvo dolor probable, con qué abrir la llamada,
                decisores y señales de compra; tarda cerca de un minuto). Cada conversación guarda su historial, así que puedes refinar
                con "de esas, solo las de Guayas". Por ejemplo:
              </div>
              <div class="chips starter">
                @for (s of suggestions; track s) {
                  <span class="chip" (click)="useSuggestion(s)">{{ s }}</span>
                }
              </div>
            </div>
          }
          @if (loadingThread) {
            <div class="stack md" role="status" aria-label="Cargando conversación…">
              <div class="row end"><div class="skeleton skel-bubble"></div></div>
              <div class="skel-card"><div class="skeleton title"></div><div class="skeleton line"></div><div class="skeleton line short"></div></div>
            </div>
          }

          @for (t of turns; track $index; let isLast = $last) {
            <div class="bubble-row {{ t.role }}">
              @if (t.role === 'assistant') {
                <span class="ai-avatar" aria-hidden="true"><app-icon name="sparkles" [size]="18" /></span>
                <div class="bubble-msg">
                  <div class="ai-meta"><b>Asistente SETEINFO</b>
                    @if (t.seq) { <span class="seqno" title="Posición en la secuencia del hilo">#{{ t.seq }}</span> }
                  </div>{{ t.text }}</div>
              } @else {
                <div class="bubble-msg">{{ t.text }}</div>
                @if (t.seq) { <span class="seqno" title="Posición en la secuencia del hilo">#{{ t.seq }}</span> }
              }
            </div>

            @if (t.role === 'assistant') {
              <div class="ai-block">
              @if ((t.steps ?? []).length) {
                <details class="trace-done">
                  <summary><app-icon name="activity" [size]="15" /> Ver qué hizo cada agente ({{ agentCount(t.steps) }} agentes) <app-icon class="chev" name="chevron-down" [size]="14" /></summary>
                  <app-agent-trace [steps]="t.steps ?? []" />
                </details>
              }
              @for (task of t.tasks ?? []; track $index) {
                @if ((t.tasks ?? []).length > 1 && task.label && task.kind !== 'investigar') {
                  <div class="task-label">{{ task.label }} · {{ task.total | number }} coincidencias</div>
                }
                @if (task.error) {
                  <div class="alert error sm">No se pudo ejecutar esta búsqueda.</div>
                }
                @if (t.state?.filters || hasFilter(task.applied_filter)) {
                  <app-active-filters [filters]="t.state?.filters ?? null" [legacy]="task.applied_filter" [products]="products"
                    [editable]="canPatch(t, isLast) && (t.tasks ?? []).length === 1" [disabled]="busy" (patch)="applyPatch($event)" />
                }
                @if (coverageNote(task) && !unavailable(task)) {
                  <div class="alert info">{{ coverageNote(task) }}</div>
                }
                <!-- Ficha de venta (turnos "investigar" o el botón de la fila). El
                     reintento con dominio reemplaza ESTA ficha, no añade otra. -->
                @if (task.sales_intel; as si) {
                  <div class="card pad">
                    <app-sales-intel-card [intel]="si" [busy]="!!investigating"
                      (retryDomain)="investigate(si.ruc, si.name || si.commercial_name || si.ruc, $event, task)" />
                  </div>
                }
                <!-- Informe: agregados de TODAS las coincidencias (solo en los
                     turnos de consulta). Responde "¿cuántas y dónde?", que la
                     tabla de 20 filas no puede responder. -->
                @if (t.state && task.insight && task.kind !== 'investigar') {
                  <div class="indicators" role="group" aria-label="Indicadores de la búsqueda">
                    @for (i of indicators(t, task); track i.key) {
                      @if (i.patch) {
                        <button type="button" class="indic" [attr.data-key]="i.key" [class.on]="i.active" [disabled]="busy || i.active" (click)="applyPatch(i.patch)"
                          [attr.aria-label]="i.label + ': ' + fmt(i.value) + ' ' + i.scope + (i.key === 'found' ? '. Quitar filtros de afinidad y teléfono' : '. Aplicar este filtro')">
                          <span class="ico" aria-hidden="true"><app-icon [name]="indicIcon(i.key)" [size]="22" /></span>
                          <span class="txt"><div class="n">{{ fmt(i.value) }}</div><div class="l">{{ i.label }}</div><div class="s">{{ i.scope }}</div></span>
                        </button>
                      } @else {
                        <div class="indic" [attr.data-key]="i.key" [class.on]="i.active">
                          <span class="ico" aria-hidden="true"><app-icon [name]="indicIcon(i.key)" [size]="22" /></span>
                          <span class="txt"><div class="n">{{ fmt(i.value) }}</div><div class="l">{{ i.label }}</div><div class="s">{{ i.scope }}</div></span>
                        </div>
                      }
                    }
                  </div>
                }
                @if (task.insight; as ins) {
                  @if (ins.total) {
                    <div class="card">
                      <div class="hd"><h3><app-icon name="chart" [size]="18" class="text-ai" /> Panorama de las {{ ins.total | number }} coincidencias</h3><span class="badge ai">Análisis</span></div>
                      <div class="bd stack">
                        <div class="insight-grid">
                          @if (!t.state) {
                          <div class="stat">
                            <div class="n">{{ ins.with_phone | number }}</div>
                            <div class="l">con teléfono marcable ({{ pct(ins.with_phone, ins.total) }}%)</div>
                          </div>
                          <div class="stat">
                            <div class="n">{{ ins.high_fit | number }}</div>
                            <div class="l">alta afinidad con contact center</div>
                          </div>
                          <div class="stat">
                            <div class="n">{{ ins.with_financials | number }}</div>
                            <div class="l">con estados financieros</div>
                          </div>
                          }
                          @if (ins.revenue_total) {
                            <div class="stat"><div class="n">{{ money(ins.revenue_total) }}</div><div class="l">facturación sumada</div></div>
                          }
                          @if (avgEmployees(ins); as avg) {
                            <div class="stat"><div class="n">{{ avg | number }}</div><div class="l">empleados promedio</div></div>
                          }
                        </div>
                        @if (ins.by_province.length > 1) {
                          <div>
                            <div class="section-title">Por provincia</div>
                            @for (b of ins.by_province; track b.label) {
                              <div class="bar-row">
                                <span class="bar-label truncate" [title]="b.label">{{ b.label }}</span>
                                <span class="meter grow">
                                  <i [style.width.%]="share(b.count, ins.by_province[0].count)"></i>
                                </span>
                                <span class="bar-num">{{ b.count | number }} · {{ pct(b.count, ins.total) }}%</span>
                              </div>
                            }
                          </div>
                        }
                        @if (ins.by_activity.length > 1) {
                          <div>
                            <div class="section-title">Actividades más frecuentes</div>
                            @for (b of ins.by_activity; track b.label) {
                              <div class="bar-row noviz">
                                <span class="bar-label truncate" [title]="b.label">{{ b.label }}</span>
                                <span class="bar-num">{{ b.count | number }}</span>
                              </div>
                            }
                          </div>
                        }
                      </div>
                    </div>
                  }
                }
                @if (task.results.length) {
                  <div class="card results-card">
                    @if (refining && isLast) { <div class="refreshing bd tight" role="status"><span class="spinner sm"></span> Actualizando resultados…</div> }
                    <app-discovery-results [rows]="ranked(task, !!t.state)" [total]="task.total" [offset]="task.offset ?? 0"
                      [limit]="task.limit ?? 0" [orderBy]="orderOf(t, task)"
                      [interactive]="canPatch(t, isLast) && (t.tasks ?? []).length === 1" [busy]="busy"
                      (open)="openCompany($event)" (investigate)="investigate($event.ruc, $event.name)"
                      (sort)="applyPatch(sortPatchFor($event))" (paginate)="applyPatch({ offset: $event })" />
                  </div>
                } @else if (!task.error && task.kind !== 'investigar' && !task.sales_intel && !task.insight?.total) {
                  @if (unavailable(task)) {
                    <div class="card unavailable" role="status">
                      <span class="tone-chip tone-neutral round" aria-hidden="true"><app-icon name="folder" [size]="18" /></span>
                      <h4>Fuente no disponible</h4>
                      <div class="muted">{{ coverageNote(task) }}</div>
                      @if (!emptyCatalog(task)) {
                        <div class="muted small mt-2">Prueba con Ecuador mientras se carga ese catálogo.</div>
                      }
                    </div>
                  } @else {
                    <div class="card empty-res" role="status">
                      <span class="tone-chip tone-primary round" aria-hidden="true"><app-icon name="search" [size]="18" /></span>
                      <h4>No encontramos empresas con estos criterios</h4>
                      <div class="muted">Amplía la búsqueda: quita algún filtro, prueba otra provincia o baja la afinidad mínima.</div>
                    </div>
                  }
                }
                @if (task.external_results?.length) {
                  <div class="card ext-res">
                    <div class="hd">
                      <h3>Fuera del registro <span class="badge warn">no verificadas</span></h3>
                      <div class="spacer"></div>
                      <span class="small muted">{{ task.external_results!.length }} empresa(s) · Apollo / web</span>
                    </div>
                    <div class="bd tight small muted">No aparecen en SuperCías con estos criterios. Las encontramos en fuentes externas: revisa que sean del sector antes de prospectarlas.</div>
                    <div class="table-wrap flush">
                      <table class="tbl static">
                        <thead><tr><th>Empresa</th><th>Web</th><th>Ubicación</th><th>Contactos</th><th>Fuente</th></tr></thead>
                        <tbody>
                          @for (c of task.external_results; track c.domain ?? c.name) {
                            <tr>
                              <td class="cell-name">{{ c.name }}
                                @if (c.titles.length) { <div class="cell-sub">{{ c.titles.join(' · ') }}</div> }
                              </td>
                              <td>@if (c.domain) { <a class="link mono small" [href]="'https://' + c.domain" target="_blank" rel="noopener">{{ c.domain }} ↗</a> } @else { — }</td>
                              <td class="small">{{ c.location || '—' }}</td>
                              <td class="small">{{ c.contacts || '—' }}</td>
                              <td>@for (p of c.providers; track p) { <span class="badge gray">{{ p === 'scraping' ? 'web' : p }}</span> }</td>
                            </tr>
                          }
                        </tbody>
                      </table>
                    </div>
                  </div>
                } @else if (task.external_note && !task.total) {
                  <div class="alert warn">{{ task.external_note }}</div>
                }
              }
              <!-- Sugerencias del turno: solo bajo la ÚLTIMA respuesta, que es
                   donde el usuario está decidiendo qué preguntar ahora. -->
              @if (isLast && !loading && (t.suggestions ?? []).length) {
                <div class="chips">
                  <span class="muted small">Sigue con:</span>
                  @for (s of t.suggestions ?? []; track s) {
                    <span class="chip" (click)="useSuggestion(s)">{{ s }}</span>
                  }
                </div>
              }
              </div>
            }
          }

          @if (loading) {
            <div class="bubble-row assistant" role="status">
              <span class="ai-avatar thinking" aria-hidden="true"><app-icon name="sparkles" [size]="18" /></span>
              <div class="bubble-msg"><span class="thinking-text"><span class="spinner sm"></span>
              @if (researching) { Investigando para venta… Lee el sitio de la empresa, busca en la web y arma el enfoque: tarda entre 1 y 3 minutos. }
              @else { Planificando y buscando… }
            </span></div></div>
          }
          @if (investigating) {
            <div class="bubble-row assistant" role="status">
              <span class="ai-avatar thinking" aria-hidden="true"><app-icon name="sparkles" [size]="18" /></span>
              <div class="bubble-msg"><span class="thinking-text"><span class="spinner sm"></span> Investigando a {{ investigating }} para venta… Lee su sitio, busca en la web y arma el enfoque: tarda entre 1 y 3 minutos.</span></div>
            </div>
          }
          @if ((loading || investigating) && steps.length) {
            <app-agent-trace class="trace-live" [steps]="steps" [live]="true" />
          }
          @if (error) {
            <div class="alert error" role="alert">
              <div class="grow">{{ error }}</div>
              @if (retryAction) { <button type="button" class="btn sm" (click)="retry()">Reintentar</button> }
            </div>
          }

          <div class="composer">
            <div class="composer-box">
              <span class="spark" aria-hidden="true"><app-icon name="sparkles" [size]="20" /></span>
              <input class="input" placeholder="¿Qué empresas quieres descubrir hoy?" aria-label="¿Qué empresas quieres descubrir hoy?"
                [(ngModel)]="draft" (keyup.enter)="send()" [disabled]="busy" />
              <button class="btn primary" (click)="send()" [disabled]="busy || draft.trim().length < 3" aria-label="Enviar">
                @if (busy) { <span class="spinner sm"></span> } @else { <app-icon name="send" [size]="16" /> }
                <span class="lbl">Enviar</span>
              </button>
            </div>
            <div class="composer-hint">Las afinidades son estimaciones de encaje comercial, no probabilidades de cierre.</div>
          </div>
        </div>
      </div>
    </div>

    @if (drawer; as d) {
      <app-company-drawer [ruc]="d.ruc" [country]="d.country" [fallbackName]="d.name" (close)="drawer = null" />
    }
  `,
})
export class CompanySearchPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private toast = inject(ToastService);

  turns: Turn[] = [];
  draft = '';
  loading = false;
  // Cambiando filtros, orden o página de la última búsqueda (sin pasar por el planificador).
  refining = false;
  threadsLoading = true;
  // Cabecera de búsqueda
  countryChoices = COUNTRY_CHOICES;
  country: CountryChoice = 'EC';
  products: ProductInfo[] = [];
  product = '';
  // Empresa abierta en el panel lateral (no sustituye a los resultados).
  drawer: { ruc: string; country: string | null; name: string } | null = null;
  // Qué repetir si el usuario pulsa "Reintentar" tras un error.
  retryAction: (() => void) | null = null;
  readonly fmt = intEs;
  loadingThread = false;
  // Nombre de la empresa en investigación (null = ninguna). Una a la vez: cada
  // investigación es larga y cara en búsquedas web.
  investigating: string | null = null;
  // El turno en curso es una investigación (≈1 min), no una búsqueda en el
  // registro (instantánea): cambia el texto de espera.
  researching = false;
  // Lo que los agentes van reportando mientras se espera la respuesta.
  private watch = new StepsWatch(this.api);
  get steps(): ProgressStep[] {
    return this.watch.steps;
  }
  error: string | null = null;
  catalogTotal = 0;
  catalogYear: number | null = null;

  // Hilos persistidos del workspace + el hilo activo.
  threads: EcChatConversationSummary[] = [];
  activeId: string | null = null;
  /** Historial de conversaciones visible; cerrado por defecto para dar el ancho a los resultados. */
  historyOpen = readHistoryOpen();

  // Arranque del hilo: dos ejemplos de búsqueda y dos de consulta, para que
  // se vea desde el primer segundo que esto contesta preguntas, no solo lista.
  suggestions = [
    'Call centers en Pichincha con más de 100 empleados',
    '¿En qué provincia se concentran los call centers?',
    'Las BPO más grandes del Ecuador por facturación',
    'Investiga a Banco Pichincha para venta',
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
    // Sin catálogo de soluciones el selector simplemente no aparece.
    this.api.products().subscribe({
      next: (r) => (this.products = r.products ?? []),
      error: () => {},
    });
  }

  refreshThreads(): void {
    this.api.ecChatConversations().subscribe({
      next: (r) => {
        this.threads = r.items;
        this.threadsLoading = false;
      },
      error: () => (this.threadsLoading = false),
    });
  }

  /** Hay algo en curso: bloquea el cuadro, los accesos rápidos y los controles. */
  get busy(): boolean {
    return this.loading || this.refining || !!this.investigating;
  }

  get selectedProduct(): ProductInfo | null {
    return this.products.find((p) => p.key === this.product) ?? null;
  }

  get useCases(): string {
    return useCasesLine(this.selectedProduct);
  }

  quick() {
    return quickActions(this.selectedProduct?.name);
  }

  /** Los controles de la tabla solo actúan sobre la última búsqueda y si el backend envía su estado. */
  canPatch(t: Turn, isLast: boolean): boolean {
    return isLast && !!t.state && !!this.activeId && !this.busy;
  }

  indicators(t: Turn, task: EcChatTaskResult): Indicator[] {
    const active = (t.state?.filters ?? []).map((f) => f.field);
    const last = this.turns[this.turns.length - 1] === t;
    return buildIndicators(task.total, task.insight, { canPatch: this.canPatch(t, last) && (t.tasks ?? []).length === 1, activeFields: active });
  }

  orderOf(t: Turn, task: EcChatTaskResult): string | null {
    const f: EcAppliedFilter | undefined = task.applied_filter;
    return t.state?.order_by ?? f?.order_by ?? null;
  }

  coverageNote(task: EcChatTaskResult): string | null {
    const f: EcAppliedFilter | undefined = task.applied_filter;
    return f?.coverage_note ?? null;
  }

  /** La base no tiene catálogo alguno (no es "Perú aún no cargado"). */
  emptyCatalog(task: EcChatTaskResult): boolean {
    return /vac[íi]o/i.test(this.coverageNote(task) ?? '');
  }

  unavailable(task: EcChatTaskResult): boolean {
    return task.total === 0 && sourceUnavailable(this.coverageNote(task));
  }

  sortPatchFor = sortPatch;

  openCompany(c: EcCompany): void {
    this.drawer = { ruc: c.ruc, country: c.country ?? null, name: c.commercial_name || c.name };
  }

  /** Aplica un cambio visual (filtro, orden, página) a la última búsqueda del hilo. */
  applyPatch(patch: EcChatPatch): void {
    if (!this.activeId || this.busy) return;
    this.refining = true;
    this.error = null;
    this.retryAction = () => this.applyPatch(patch);
    const progressId = this.watch.start();
    this.api.ecChat('', this.activeId, progressId, { patch }).subscribe({
      next: (res) => {
        this.refining = false;
        this.retryAction = null;
        const turn = this.assistantTurn(res);
        // La tabla se actualiza en su sitio en vez de apilar una tabla por cada clic.
        const last = this.turns[this.turns.length - 1];
        if (last?.role === 'assistant') {
          turn.suggestions = turn.suggestions?.length ? turn.suggestions : last.suggestions;
          this.turns[this.turns.length - 1] = turn;
        } else {
          this.turns.push(turn);
        }
        this.watch.stop();
        this.refreshThreads();
      },
      error: (e) => {
        this.refining = false;
        this.watch.stop();
        this.error = apiError(e);
      },
    });
  }

  retry(): void {
    const action = this.retryAction;
    this.error = null;
    action?.();
  }

  private assistantTurn(res: EcChatResponse): Turn {
    this.activeId = res.conversation_id ?? this.activeId;
    return {
      role: 'assistant',
      text: res.answer,
      seq: res.seq,
      tasks: this.toTasks(res),
      suggestions: res.suggestions ?? [],
      state: res.state ?? null,
    };
  }

  toggleHistory(): void {
    this.historyOpen = !this.historyOpen;
    try {
      localStorage.setItem(HISTORY_KEY, this.historyOpen ? '1' : '0');
    } catch {
      /* sin almacenamiento: solo dura esta visita */
    }
  }

  /** En pantallas estrechas el historial va encima del chat: al elegir un hilo se cierra. */
  closeHistoryIfNarrow(): void {
    if (typeof window !== 'undefined' && window.innerWidth <= 1100) this.historyOpen = false;
  }

  newConversation(): void {
    this.activeId = null;
    this.turns = [];
    this.error = null;
    this.retryAction = null;
    this.drawer = null;
    this.draft = '';
  }

  openConversation(id: string): void {
    if (this.busy || id === this.activeId) return;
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
          tasks: m.role === 'assistant' ? this.normTasks(m.payload?.tasks) : undefined,
          // Las sugerencias se guardaron con el turno: el hilo se reabre con
          // los mismos chips con los que se respondió.
          suggestions: m.role === 'assistant' ? (m.payload?.suggestions ?? []) : undefined,
          steps: m.role === 'assistant' ? (m.payload?.trace ?? []) : undefined,
          state: m.role === 'assistant' ? (m.payload?.state ?? null) : undefined,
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

  /** Acceso rápido o frase de ejemplo: llena el cuadro y envía. */
  ask(phrase: string): void {
    this.useSuggestion(phrase);
  }

  send(): void {
    const message = this.draft.trim();
    if (message.length < 3 || this.busy) return;
    this.draft = '';
    this.sendText(message, false);
  }

  private sendText(message: string, retrying: boolean): void {
    const last = this.turns[this.turns.length - 1];
    if (!(retrying && last?.role === 'user' && last.text === message)) {
      this.turns.push({ role: 'user', text: message, seq: null });
    }
    this.loading = true;
    this.error = null;
    this.retryAction = () => this.sendText(message, true);
    this.researching = /investiga|ficha de venta|llamada con|^(es|s[ií])\b/i.test(message);
    const research = this.researching;
    const progressId = this.watch.start();
    // País y solución elegidos en la cabecera viajan con cada búsqueda.
    const context = { countries: countriesFor(this.country), product: this.product || null };
    this.api.ecChat(message, this.activeId, progressId, { context }).subscribe({
      next: (res) => {
        this.loading = false;
        this.retryAction = null;
        const userTurn = this.turns[this.turns.length - 1];
        const answered = this.assistantTurn(res);
        // El backend confirma el hilo y la posición de cada turno.
        if (userTurn?.role === 'user' && res.seq) userTurn.seq = res.seq - 1;
        this.turns.push(answered);
        this.watch.stop((steps) => (answered.steps = steps));
        this.refreshThreads();
        // Una investigación tarda minutos: el aviso llega aunque se esté mirando otra cosa.
        if (research) this.intelToast(answered.tasks);
      },
      error: (e) => {
        this.loading = false;
        this.watch.stop();
        // El error se queda en el hilo, junto al mensaje que falló (no se repite en aviso).
        this.error = apiError(e);
      },
    });
  }

  /** Investiga una empresa del registro para venta y pinta la ficha en el hilo.
   * Siempre que se puede va POR EL CHAT (el orquestador reconoce estas frases
   * sin LLM): así el turno queda guardado en el hilo y la respuesta trae el
   * criterio del asesor. Solo el reintento con dominio sobre una ficha que ya
   * no es el último turno usa el endpoint directo y actualiza esa ficha en
   * sitio (`replace`), sin persistirse. */
  investigate(ruc: string, name: string, domain?: string, replace?: EcChatTaskResult): void {
    if (this.investigating || this.loading) return;
    if (!replace) {
      this.useSuggestion(`Investiga a ${name} (RUC ${ruc}) para venta`);
      return;
    }
    const last = this.turns[this.turns.length - 1];
    if (domain && last?.tasks?.includes(replace)) {
      this.useSuggestion(`Es ${domain}`);
      return;
    }
    if (!replace) {
      this.turns.push({ role: 'user', text: `Investigar para venta: ${name}`, seq: null });
    }
    this.investigating = name;
    this.error = null;
    const progressId = this.watch.start();
    this.api.salesIntel(ruc, { domain, progressId }).subscribe({
      next: (intel) => {
        this.investigating = null;
        this.watch.stop();
        if (replace) {
          replace.sales_intel = intel;
        } else {
          this.turns.push({ role: 'assistant', text: this.intelText(intel, name), seq: null, tasks: [this.intelTask(intel, name)] });
        }
        this.intelToast([this.intelTask(intel, name)]);
      },
      error: (e) => {
        this.investigating = null;
        this.watch.stop();
        // Reintento sobre una ficha antigua del hilo: el aviso global se ve aunque esté lejos.
        this.toast.error(`No se pudo investigar a ${name}: ${apiError(e)}`);
      },
    });
  }

  /** Resultado de una investigación para venta (por chat o directa). */
  private intelToast(tasks: EcChatTaskResult[] | undefined): void {
    const intel = tasks?.find((t) => t.kind === 'investigar' && t.sales_intel)?.sales_intel;
    if (!intel) return;
    if (intel.status === 'needs_domain') {
      this.toast.info('Falta confirmar el sitio web de la empresa: indícalo en la ficha');
    } else {
      const band = intel.account_band ? ` · banda ${intel.account_band}` : '';
      this.toast.success(`Ficha de venta de ${intel.name || 'la empresa'} lista${band}`);
    }
  }

  /** Icono de cada acceso rápido (solo presentación). */
  quickIcon(key: string): string {
    return ({ buscar: 'search', oportunidades: 'sparkles', contactos: 'users', mercado: 'chart' } as Record<string, string>)[key] ?? 'search';
  }

  /** Icono de cada tarjeta de métrica (solo presentación). */
  indicIcon(key: string): string {
    return ({ found: 'building', high: 'target', phone: 'phone', people: 'users' } as Record<string, string>)[key] ?? 'chart';
  }

  agentCount(steps: ProgressStep[] | undefined): number {
    return new Set((steps ?? []).map((s) => s.agent || 'orquestador')).size;
  }

  ngOnDestroy(): void {
    this.watch.clear();
  }

  /** Un turno "investigar" puede venir sin `results` (y uno antiguo sin
   * `kind`/`sales_intel`): se normaliza aquí para que la plantilla no dependa de ello. */
  private normTasks(tasks: EcChatTaskResult[] | undefined): EcChatTaskResult[] {
    return (tasks ?? []).map((t) => ({ ...t, results: t.results ?? [], total: t.total ?? 0 }));
  }

  private intelTask(intel: SalesIntel, name: string): EcChatTaskResult {
    return { label: name, lookup: false, applied_filter: {} as EcAppliedFilter, total: 0, results: [], kind: 'investigar', sales_intel: intel };
  }

  private intelText(intel: SalesIntel, name: string): string {
    return intel.status === 'needs_domain' ? intel.message : `Ficha de venta de ${intel.name || name}:`;
  }

  /** Tareas del turno: las del orquestador, o (backend antiguo) la forma
   * clásica de una sola búsqueda reconstruida como única tarea.
   * Un array VACÍO es legítimo — una consulta respondida con el historial no
   * ejecuta ninguna tarea — así que solo se reconstruye si no viene el campo. */
  private toTasks(res: EcChatResponse): EcChatTaskResult[] {
    if (res.tasks) return this.normTasks(res.tasks);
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
      f.q || f.sector_label || f.province || f.min_revenue || f.max_revenue ||
      f.min_employees || f.max_employees ||
      f.legal_status || f.city || f.has_phone || f.exclude_defunct
    );
  }

  /** The server already returns rows in the requested order (order_by in the
   * applied filter — e.g. "las 20 principales por facturación"). Re-sorting
   * here by genesys_score would contradict both that order and the answer
   * text, so we only sort client-side when genesys_score IS the requested
   * key, or when an older backend sent no order_by at all. */
  ranked(task: EcChatTaskResult, hasState = false): EcCompany[] {
    // Con estado de búsqueda el orden lo decide el backend (y el usuario con las cabeceras).
    if (hasState) return task.results;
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

  /** Encaje Genesys: alto = verde, medio = ámbar, bajo = pizarra (core/tones.ts). Alto nunca es rojo. */
  tierCls(tier: string): string {
    return tierClass(tier);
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
    return fmtMoney(value);
  }
}
