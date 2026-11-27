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
      /* Dos columnas: hilos guardados + conversación. */
      .chat-layout { display: grid; grid-template-columns: 260px minmax(0, 1fr); gap: var(--sp-4); align-items: start; }
      .threads { position: sticky; top: 112px; min-width: 0; }
      .thread-list { max-height: calc(100vh - 250px); overflow-y: auto; }
      .thread-item { flex-direction: column; align-items: stretch; gap: 2px; }
      .thread-title { font-size: 13px; font-weight: 600; }
      @media (max-width: 1100px) {
        .chat-layout { grid-template-columns: minmax(0, 1fr); }
        .threads { position: static; }
        .thread-list { max-height: 200px; }
      }

      .chat { width: 100%; max-width: 980px; margin: 0 auto; }
      .state .intro { max-width: 70ch; margin: 0 auto; }
      .state .starter { justify-content: center; max-width: 720px; margin-top: var(--sp-4); }

      /* Burbujas del hilo */
      .bubble-row { display: flex; align-items: flex-end; gap: var(--sp-2); }
      .bubble-row.user { justify-content: flex-end; }
      .bubble-msg {
        padding: 10px 14px; border-radius: 14px; font-size: 14px; max-width: min(80%, 72ch);
        line-height: 1.5; white-space: pre-line; overflow-wrap: anywhere;
      }
      .bubble-row.user .bubble-msg { background: var(--primary); color: var(--surface); border-bottom-right-radius: var(--sp-1); }
      .bubble-row.assistant .bubble-msg {
        background: var(--surface); color: var(--text); border: 1px solid var(--border);
        border-bottom-left-radius: var(--sp-1); box-shadow: var(--shadow-xs);
      }
      /* La secuencia del hilo, discreta: confirma el orden 1,2,3… persistido. */
      /* Sugerencias largas (nombre de empresa) no deben ensanchar la página en móvil. */
      .chips .chip { white-space: normal; max-width: 100%; text-align: left; overflow-wrap: anywhere; }
      .seqno { font-size: 10.5px; color: var(--muted-2); font-variant-numeric: tabular-nums; }
      /* Paso a paso gráfico de los agentes, bajo la respuesta. */
      .trace-done { font-size: 12.5px; color: var(--text-2); }
      .trace-done summary { cursor: pointer; margin-bottom: var(--sp-1); }
      .trace-live { margin-top: var(--sp-2); }
      .task-label { font-size: 12.5px; font-weight: 700; color: var(--text-2); margin-top: var(--sp-2); }

      /* Informe: los agregados de TODAS las coincidencias. Es la respuesta a
         "¿cuántas hay / dónde están?", que una tabla de 20 filas no responde. */
      .insight-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: var(--sp-2); }
      .insight-grid .stat { text-align: left; background: var(--surface-2); }
      .bar-row { display: flex; align-items: center; gap: var(--sp-2); padding: 3px 0; font-size: 12.5px; }
      .bar-label { flex: none; width: 140px; color: var(--text); }
      .bar-label.wide { flex: 1; width: auto; min-width: 0; }
      .bar-num { flex: none; min-width: 78px; text-align: right; font-variant-numeric: tabular-nums; color: var(--muted); }
      @media (max-width: 560px) { .bar-label { width: 92px; } }

      /* Cabecera de búsqueda */
      .search-head { padding: var(--sp-3) var(--sp-4); }
      .search-head .controls { display: flex; flex-wrap: wrap; gap: var(--sp-3); align-items: flex-end; }
      .search-head .ctl { display: flex; flex-direction: column; gap: 4px; font-size: 12px; font-weight: 600; color: var(--text-2); }
      .search-head .ctl .select { min-width: 220px; }
      .use-cases { font-size: 12.5px; color: var(--muted); margin-top: var(--sp-2); }
      .quick { display: flex; flex-wrap: wrap; gap: var(--sp-2); margin-top: var(--sp-3); }
      .quick .btn { font-weight: 600; }
      .quick-hint { font-size: 12px; color: var(--muted); margin-top: var(--sp-1); }

      /* Indicadores */
      .indicators { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: var(--sp-2); }
      .indic {
        text-align: left; font: inherit; color: inherit; padding: 10px 14px; border-radius: var(--radius-md);
        border: 1px solid var(--border); background: var(--surface); display: block; width: 100%;
      }
      button.indic { cursor: pointer; transition: border-color var(--dur-fast), box-shadow var(--dur-fast); }
      button.indic:hover:not(:disabled) { border-color: var(--primary-border); box-shadow: var(--shadow-md); }
      button.indic:disabled { cursor: default; }
      .indic.on { border-color: var(--primary-border); background: var(--primary-soft); }
      .indic .n { font: 650 22px/1.1 var(--font-display); font-variant-numeric: tabular-nums; }
      .indic .l { font-size: 12.5px; font-weight: 600; margin-top: 2px; }
      .indic .s { font-size: 11.5px; color: var(--muted); }

      /* Estados de la tabla */
      .refreshing { display: flex; align-items: center; gap: var(--sp-2); font-size: 12.5px; color: var(--muted); }
      .unavailable, .empty-res { text-align: center; padding: var(--sp-5) var(--sp-4); }
      .unavailable h4, .empty-res h4 { margin: var(--sp-2) 0 var(--sp-1); }

      /* El redactor queda pegado abajo mientras se recorre el hilo. */
      .composer {
        position: sticky; bottom: 0; z-index: 2; padding: var(--sp-3) 0 var(--sp-4);
        background: linear-gradient(to bottom, transparent, var(--bg) 35%);
      }
      .composer-box {
        padding: var(--sp-2); border: 1px solid var(--border-strong); border-radius: var(--radius);
        background: var(--surface); box-shadow: var(--shadow-md);
      }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Descubrimiento de empresas</h1>
        <div class="sub">
          Pide empresas, el panorama de un mercado, criterio para priorizar o que investiguemos una empresa para venta: trabajamos sobre los registros oficiales y la web.
        </div>
      </div>
      @if (catalogTotal) {
        <div class="actions">
          <span class="badge lg" title="Empresas en el catálogo SuperCías cargado">
            <b>{{ catalogTotal | number }}</b> empresas
            @if (catalogYear) { · datos {{ catalogYear }} }
          </span>
        </div>
      }
    </div>

    <div class="page">
      <div class="chat-layout">
        <aside class="threads">
          <div class="card">
            <div class="bd tight stack md">
              <button class="btn primary block" (click)="newConversation()">+ Nueva conversación</button>
              @if (threads.length) {
                <div>
                  <div class="section-title">Conversaciones</div>
                  <div class="list thread-list">
                    @for (c of threads; track c.id) {
                      <div class="list-item thread-item" [class.active]="c.id === activeId" (click)="openConversation(c.id)">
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

        <div class="chat stack">
          <section class="card search-head" aria-label="Cabecera de búsqueda">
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
                <button type="button" class="btn sm" [title]="q.hint" [disabled]="busy" (click)="ask(q.phrase)">{{ q.label }}</button>
              }
            </div>
            <div class="quick-hint">Encontrar contactos: por ahora devuelve empresas con teléfono corporativo; aún no identificamos personas.</div>
          </section>

          @if (!turns.length && !loadingThread) {
            <div class="state">
              <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="message" [size]="20" /></span>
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
            <div class="state sm"><span class="loading-inline"><span class="spinner sm"></span> Cargando conversación…</span></div>
          }

          @for (t of turns; track $index; let isLast = $last) {
            <div class="bubble-row {{ t.role }}">
              @if (t.role === 'assistant' && t.seq) { <span class="seqno" title="Posición en la secuencia del hilo">#{{ t.seq }}</span> }
              <div class="bubble-msg">{{ t.text }}</div>
              @if (t.role === 'user' && t.seq) { <span class="seqno" title="Posición en la secuencia del hilo">#{{ t.seq }}</span> }
            </div>

            @if (t.role === 'assistant') {
              @if ((t.steps ?? []).length) {
                <details class="trace-done">
                  <summary>Ver qué hizo cada agente ({{ agentCount(t.steps) }} agentes)</summary>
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
                        <button type="button" class="indic" [class.on]="i.active" [disabled]="busy || i.active" (click)="applyPatch(i.patch)"
                          [attr.aria-label]="i.label + ': ' + fmt(i.value) + ' ' + i.scope + (i.key === 'found' ? '. Quitar filtros de afinidad y teléfono' : '. Aplicar este filtro')">
                          <div class="n">{{ fmt(i.value) }}</div><div class="l">{{ i.label }}</div><div class="s">{{ i.scope }}</div>
                        </button>
                      } @else {
                        <div class="indic" [class.on]="i.active"><div class="n">{{ fmt(i.value) }}</div><div class="l">{{ i.label }}</div><div class="s">{{ i.scope }}</div></div>
                      }
                    }
                  </div>
                }
                @if (task.insight; as ins) {
                  @if (ins.total) {
                    <div class="card">
                      <div class="hd"><h3>Panorama de las {{ ins.total | number }} coincidencias</h3></div>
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
                              <div class="bar-row">
                                <span class="bar-label wide truncate" [title]="b.label">{{ b.label }}</span>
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
                  <div class="card">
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
                      <div class="muted small mt-2">Prueba con Ecuador mientras se carga ese catálogo.</div>
                    </div>
                  } @else {
                    <div class="card empty-res" role="status">
                      <span class="tone-chip tone-primary round" aria-hidden="true"><app-icon name="search" [size]="18" /></span>
                      <h4>No encontramos empresas con estos criterios</h4>
                      <div class="muted">Amplía la búsqueda: quita algún filtro, prueba otra provincia o baja la afinidad mínima.</div>
                    </div>
                  }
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
            }
          }

          @if (loading) {
            <div class="bubble-row assistant"><div class="bubble-msg"><span class="spinner sm"></span>
              @if (researching) { Investigando para venta… Lee el sitio de la empresa, busca en la web y arma el enfoque: tarda entre 1 y 3 minutos. }
              @else { Planificando y buscando… }
            </div></div>
          }
          @if (investigating) {
            <div class="bubble-row assistant"><div class="bubble-msg"><span class="spinner sm"></span> Investigando a {{ investigating }} para venta… Lee su sitio, busca en la web y arma el enfoque: tarda entre 1 y 3 minutos.</div></div>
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
            <div class="composer-box input-row">
              <input class="input" placeholder="¿Qué empresas quieres descubrir hoy?" aria-label="¿Qué empresas quieres descubrir hoy?"
                [(ngModel)]="draft" (keyup.enter)="send()" [disabled]="busy" />
              <button class="btn primary" (click)="send()" [disabled]="busy || draft.trim().length < 3">Enviar</button>
            </div>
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
