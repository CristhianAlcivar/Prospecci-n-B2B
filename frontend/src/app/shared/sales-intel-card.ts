import { DatePipe } from '@angular/common';
import { Component, EventEmitter, Input, Output, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { AuthService } from '../core/auth.service';
import { SalesIntel, SalesIntelContact, SalesIntelFinding } from '../core/models';
import { ToastService } from '../core/toast.service';
import { bandClass } from '../core/tones';
import { Icon } from './icon';

// Orden y rótulo de los temas: lo que más ayuda a abrir la llamada va primero.
const TOPICS: { key: string; label: string }[] = [
  { key: 'plataforma', label: 'Plataforma de contacto' },
  { key: 'canales', label: 'Canales de atención' },
  { key: 'operacion', label: 'Operación' },
  { key: 'decisores', label: 'Decisores' },
  { key: 'quejas', label: 'Quejas de clientes' },
  { key: 'vacantes', label: 'Vacantes' },
  { key: 'noticias', label: 'Noticias' },
];

type StepKey = 'prep' | 'reach' | 'open' | 'ask' | 'follow' | 'log';
interface PlanStep {
  key: StepKey;
  title: string;
  /** Una línea que dice por qué importa el paso (visible aun plegado). */
  hint: string;
}
type DetailTab = 'why' | 'findings' | 'gaps' | 'evidence';

/** Lo que hay que hacer ahora mismo: una frase y una acción de un clic. */
interface NextAction {
  title: string;
  detail: string;
  kind: 'call' | 'mail' | 'linkedin' | 'people' | 'none';
  href?: string;
  label?: string;
}

/**
 * Ficha de venta de una empresa: pensada para quien va a levantar el teléfono.
 *
 * Arriba, el SIGUIENTE PASO (una acción de un clic: llamar, escribir o buscar
 * a quién llamar). Debajo, el PLAN DE CONTACTO: pasos numerados que se marcan
 * al hacerlos (prepararse → contactar → abrir → preguntar → insistir →
 * registrar) y que se abren de uno en uno para no abrumar. Al final, el
 * respaldo (por qué esta cuenta, hallazgos, vacíos, evidencia) en pestañas.
 * Los pasos y pestañas sin datos no se pintan.
 *
 * Es solo presentación: quien la usa llama al endpoint, recibe por
 * `retryDomain` el dominio escrito cuando el backend no pudo confirmar el sitio
 * y, si escucha `findPeople`, se ofrece el botón "Buscar empleados".
 */
@Component({
  selector: 'app-sales-intel-card',
  imports: [FormsModule, RouterLink, DatePipe, Icon],
  styles: [
    `
      :host { display: block; }
      .si-head h3 { font-size: var(--fs-md); font-weight: 600; }

      /* --- Siguiente paso --- */
      .next {
        display: flex; gap: var(--sp-3); align-items: center; flex-wrap: wrap;
        border: 1px solid var(--ai-border); background: var(--ai-soft);
        border-radius: var(--radius); padding: 14px 16px;
      }
      .next .txt { flex: 1 1 240px; min-width: 0; }
      .next .eyebrow { font: 500 var(--fs-xs)/1.4 var(--font-mono); text-transform: uppercase; letter-spacing: 0.1em; color: var(--ai-ink); }
      .next .t { font-family: var(--font-display); font-size: var(--fs-md); font-weight: 600; color: var(--text); margin-top: 2px; }
      .next .d { font-size: var(--fs-sm); color: var(--text-2); margin-top: 2px; }

      /* --- Plan de contacto --- */
      .plan-head { display: flex; align-items: center; gap: var(--sp-3); flex-wrap: wrap; }
      .plan-head .meter { flex: 1 1 120px; max-width: 220px; }
      .steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--sp-2); }
      .step { border: 1px solid var(--border); border-radius: var(--radius-md); background: var(--surface); }
      .step.current { border-color: var(--primary-border); box-shadow: 0 0 0 3px var(--primary-soft); }
      .step-hd { display: flex; align-items: center; gap: var(--sp-3); padding: 10px 12px; }
      .num {
        width: 26px; height: 26px; border-radius: 50%; flex-shrink: 0; display: inline-grid; place-items: center;
        font-size: var(--fs-xs); font-weight: 600; font-variant-numeric: tabular-nums; border: 1.5px solid var(--border-strong); color: var(--muted);
        background: var(--surface); cursor: pointer; padding: 0;
      }
      .num:hover { border-color: var(--primary); color: var(--primary); }
      .step.current .num { border-color: var(--primary); color: var(--primary); }
      .step.done .num { background: var(--brand); border-color: var(--brand-strong); color: var(--brand-ink); }
      .step-toggle {
        flex: 1; min-width: 0; text-align: left; background: none; border: 0; padding: 0; cursor: pointer; color: inherit;
        display: flex; align-items: center; gap: var(--sp-2);
      }
      .step-toggle .tt { font-weight: 500; font-size: var(--fs-base); color: var(--text); }
      .step.done .step-toggle .tt { color: var(--muted); text-decoration: line-through; text-decoration-color: var(--border-strong); }
      .step-toggle .hn { font-size: var(--fs-xs); color: var(--muted); }
      .step-toggle .chev { margin-left: auto; color: var(--muted); transition: transform var(--dur-fast); flex-shrink: 0; }
      .step-toggle[aria-expanded='true'] .chev { transform: rotate(180deg); }
      .step-bd { padding: 0 12px 12px 50px; display: flex; flex-direction: column; gap: var(--sp-3); }
      @media (max-width: 560px) { .step-bd { padding-left: 12px; } }

      /* contactos dentro del paso "Contacta" */
      .who { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-3); align-items: center; padding: 8px 0; }
      .who + .who { border-top: 1px dashed var(--border); }
      .who .nm { flex: 1 1 200px; min-width: 0; }
      .who .nm b { display: block; }
      .who .acts { display: flex; flex-wrap: wrap; gap: 6px; }
      .script { white-space: pre-line; font-size: var(--fs-base); line-height: 1.5; }
      .qs { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; }
      .qs label { display: flex; gap: 8px; align-items: flex-start; font-size: var(--fs-base); cursor: pointer; }
      .qs input { margin-top: 3px; }
      .qs .asked { color: var(--muted); text-decoration: line-through; }

      /* --- Respaldo --- */
      .finding { font-size: var(--fs-sm); line-height: 1.45; padding: 3px 0; display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; }
      .finding .txt { flex: 1 1 260px; min-width: 0; }
      .ev { font-size: var(--fs-sm); padding: var(--sp-1) 0; overflow-wrap: anywhere; }
      .ev .sn { color: var(--muted); }
      .tabs { margin-bottom: var(--sp-3); }
    `,
  ],
  template: `
    @if (intel.status === 'needs_domain') {
      <!-- No se pudo confirmar el sitio oficial: sin él la investigación sería
           adivinar, así que se pide al vendedor (con la sugerencia precargada). -->
      <div class="alert warning">
        <div class="stack sm">
          <div>{{ intel.message }}</div>
          <div class="input-row wrap">
            <input class="input" placeholder="empresa.com.ec"
              [(ngModel)]="domainInput" (keyup.enter)="retry()" [disabled]="busy" />
            <button class="btn primary" (click)="retry()" [disabled]="busy || !domainInput.trim()">
              @if (busy) { <span class="spinner"></span> Investigando… }
              @else { Investigar con este sitio }
            </button>
          </div>
          @if (intel.suggested_domain) {
            <div class="small">Sugerencia: precargué <b>{{ intel.suggested_domain }}</b> — verifica que sea el sitio correcto.</div>
          }
        </div>
      </div>
    } @else {
      <div class="stack md">
        <div class="row sm si-head">
          <h3>{{ intel.name || intel.commercial_name || ('RUC ' + intel.ruc) }}</h3>
          @if (intel.account_band) { <span class="badge" [class]="bandClass()" title="Banda de la cuenta">Banda {{ intel.account_band }}</span> }
          @if (intel.fit_score !== null && intel.fit_score !== undefined) {
            <span class="badge ai" [title]="intel.fit_reason">Fit {{ intel.fit_score }}</span>
          }
          @if (intel.domain) { <a class="link small" [href]="'https://' + intel.domain" target="_blank" rel="noopener">{{ intel.domain }} ↗</a> }
          <span class="spacer"></span>
          @if (intel.company_id) { <a class="btn sm" [routerLink]="['/companies', intel.company_id]">Abrir ficha completa</a> }
        </div>

        @if (intel.summary) { <div class="prose">{{ intel.summary }}</div> }

        @if (!intel.web_evidence) {
          <div class="alert warning sm">La búsqueda web no devolvió resultados: esta ficha se apoya solo en el sitio de la empresa y el registro. Tómala como orientativa.</div>
        }

        <!-- 1. Siguiente paso: lo único que hay que hacer ahora. -->
        @let na = next();
        <div class="next" role="region" aria-label="Siguiente paso recomendado">
          <span class="tone-chip tone-primary round" aria-hidden="true">
            <app-icon [name]="na.kind === 'mail' ? 'mail' : na.kind === 'linkedin' ? 'linkedin' : na.kind === 'people' ? 'users' : 'phone'" [size]="16" />
          </span>
          <div class="txt">
            <div class="eyebrow">Siguiente paso</div>
            <div class="t">{{ na.title }}</div>
            @if (na.detail) { <div class="d">{{ na.detail }}</div> }
          </div>
          @switch (na.kind) {
            @case ('call') { <a class="btn primary" [href]="na.href"><app-icon name="phone" [size]="15" /> {{ na.label }}</a> }
            @case ('mail') { <a class="btn primary" [href]="na.href"><app-icon name="mail" [size]="15" /> {{ na.label }}</a> }
            @case ('linkedin') { <a class="btn primary" [href]="na.href" target="_blank" rel="noopener"><app-icon name="linkedin" [size]="15" /> {{ na.label }}</a> }
            @case ('people') {
              @if (canFindPeople()) {
                <button class="btn primary" (click)="findPeople.emit()" [disabled]="busy"><app-icon name="users" [size]="15" /> Buscar empleados</button>
              }
            }
          }
        </div>

        <!-- 2. Plan de contacto: pasos numerados, uno abierto a la vez. -->
        <div class="stack sm">
          <div class="plan-head">
            <div class="section-title m-0">Plan de contacto</div>
            <div class="meter pos" role="progressbar" [attr.aria-valuenow]="doneCount()" aria-valuemin="0"
              [attr.aria-valuemax]="plan.length" [attr.aria-label]="'Pasos hechos: ' + doneCount() + ' de ' + plan.length">
              <i [style.width.%]="plan.length ? (doneCount() / plan.length) * 100 : 0"></i>
            </div>
            <span class="muted small">{{ doneCount() }} de {{ plan.length }} hechos</span>
            @if (doneCount()) { <button class="btn ghost sm" (click)="resetPlan()">Reiniciar</button> }
          </div>

          <ol class="steps">
            @for (s of plan; track s.key; let i = $index) {
              @let isDone = done.has(s.key);
              @let isOpen = open === s.key;
              <li class="step" [class.done]="isDone" [class.current]="current() === s.key">
                <div class="step-hd">
                  <button class="num" type="button" (click)="toggleDone(s.key)"
                    [attr.aria-pressed]="isDone" [attr.aria-label]="(isDone ? 'Desmarcar' : 'Marcar como hecho') + ': ' + s.title"
                    [title]="isDone ? 'Desmarcar' : 'Marcar como hecho'">
                    @if (isDone) { <app-icon name="check" [size]="14" /> } @else { {{ i + 1 }} }
                  </button>
                  <button class="step-toggle" type="button" (click)="open = isOpen ? null : s.key"
                    [attr.aria-expanded]="isOpen" [attr.aria-controls]="'step-' + s.key">
                    <span class="min-0">
                      <span class="tt">{{ s.title }}</span><br />
                      <span class="hn">{{ s.hint }}</span>
                    </span>
                    <app-icon class="chev" name="chevron-down" [size]="16" />
                  </button>
                </div>

                @if (isOpen) {
                  <div class="step-bd" [id]="'step-' + s.key">
                    @switch (s.key) {
                      @case ('prep') {
                        @if (intel.pain_hypothesis) { <div class="fact"><div class="k">Dolor probable</div><div class="v">{{ intel.pain_hypothesis }}</div></div> }
                        @if (intel.value_hypothesis) { <div class="fact"><div class="k">Qué les puedes ofrecer</div><div class="v">{{ intel.value_hypothesis }}</div></div> }
                        @if (intel.signals_summary) { <div class="fact"><div class="k">Por qué ahora</div><div class="v">{{ intel.signals_summary }}</div></div> }
                      }
                      @case ('reach') {
                        <div>
                          @for (c of rankedContacts(); track $index) {
                            <div class="who">
                              <div class="nm">
                                <b>{{ c.name }}</b>
                                @if (c.title) { <span class="muted small">{{ c.title }}</span> }
                              </div>
                              <div class="acts">
                                @if (c.phone) {
                                  <a class="btn sm" [href]="'tel:' + c.phone"><app-icon name="phone" [size]="13" /> {{ c.phone }}</a>
                                  <button class="btn ghost sm" (click)="copy(c.phone, 'Teléfono')" title="Copiar teléfono">Copiar</button>
                                }
                                @if (c.email) {
                                  <a class="btn sm" [href]="mailto(c)"><app-icon name="mail" [size]="13" /> {{ c.email }}</a>
                                }
                                @if (safeUrl(c.linkedin_url); as l) {
                                  <a class="btn sm" [href]="l" target="_blank" rel="noopener"><app-icon name="linkedin" [size]="13" /> LinkedIn</a>
                                }
                              </div>
                            </div>
                          }
                          @if (officialPhone) {
                            <div class="who">
                              <div class="nm">
                                <b>Central de la empresa</b>
                                <span class="muted small">Teléfono del registro SuperCías — pide por {{ askForWhom() }}</span>
                              </div>
                              <div class="acts">
                                <a class="btn sm" [href]="'tel:' + officialPhone"><app-icon name="phone" [size]="13" /> {{ officialPhone }}</a>
                                <button class="btn ghost sm" (click)="copy(officialPhone, 'Teléfono')">Copiar</button>
                              </div>
                            </div>
                          }
                          @if (!rankedContacts().length && !officialPhone) {
                            <div class="muted small">No apareció ningún contacto directo en la web ni en el registro.</div>
                          }
                        </div>
                        @if (!hasDirectLine() && canFindPeople()) {
                          <div class="box dashed row sm">
                            <span class="grow small">¿No tienes a quién llamar directo? Trae a los empleados de la empresa (Apollo + su web) y elige al decisor.</span>
                            <button class="btn sm" (click)="findPeople.emit()" [disabled]="busy"><app-icon name="users" [size]="13" /> Buscar empleados</button>
                          </div>
                        }
                      }
                      @case ('open') {
                        <div class="box ai script">{{ intel.suggested_approach }}</div>
                        <div><button class="btn sm" (click)="copy(intel.suggested_approach, 'Guion')">Copiar guion</button></div>
                      }
                      @case ('ask') {
                        <ul class="qs">
                          @for (q of intel.discovery_questions; track $index) {
                            <li>
                              <label>
                                <input type="checkbox" [checked]="asked.has($index)" (change)="toggleAsked($index)" />
                                <span [class.asked]="asked.has($index)">{{ q }}</span>
                              </label>
                            </li>
                          }
                        </ul>
                        <div class="muted small">Marca cada pregunta a medida que la haces; anota las respuestas al registrar la llamada.</div>
                      }
                      @case ('follow') {
                        <div class="text-sm">Si no contesta o te pide información, envía este correo corto y vuelve a intentar en 2 días hábiles.</div>
                        <div class="box ai script">{{ emailDraft() }}</div>
                        <div class="row sm">
                          @if (bestEmailContact(); as ec) {
                            <a class="btn sm primary" [href]="mailto(ec)"><app-icon name="mail" [size]="13" /> Abrir en el correo ({{ ec.email }})</a>
                          }
                          <button class="btn sm" (click)="copy(emailDraft(), 'Correo')">Copiar correo</button>
                          @for (c of linkedinContacts(); track $index) {
                            <a class="btn sm ghost" [href]="safeUrl(c.linkedin_url)" target="_blank" rel="noopener"><app-icon name="linkedin" [size]="13" /> {{ firstName(c.name) }} en LinkedIn</a>
                          }
                        </div>
                      }
                      @case ('log') {
                        @if (intel.company_id) {
                          <div class="text-sm">Anota cómo te fue (contestó, interesado, volver a llamar…) y agenda el próximo contacto para que nada se enfríe.</div>
                          <div><a class="btn sm primary" [routerLink]="['/companies', intel.company_id]" [queryParams]="{ tab: 'seguimiento' }">Registrar en seguimiento</a></div>
                        } @else {
                          <div class="text-sm">Para registrar llamadas y agendar seguimiento, la empresa tiene que ser una cuenta. "Buscar empleados" la convierte y trae a su gente.</div>
                          @if (canFindPeople()) {
                            <div><button class="btn sm primary" (click)="findPeople.emit()" [disabled]="busy">Convertir en cuenta</button></div>
                          }
                        }
                      }
                    }
                    @if (!isDone) {
                      <div><button class="btn ghost sm" (click)="toggleDone(s.key)"><app-icon name="check" [size]="13" /> Listo, siguiente paso</button></div>
                    }
                  </div>
                }
              </li>
            }
          </ol>
          @if (plan.length && doneCount() === plan.length) {
            <div class="alert success sm">Plan completo. Si la cuenta avanzó, muévela de etapa en el proceso comercial.</div>
          }
        </div>

        <!-- 3. Respaldo, en pestañas para no tapar el plan. -->
        @if (tabs().length) {
          <div>
            <div class="tabs" role="tablist">
              @for (t of tabs(); track t.key) {
                <button class="tab" role="tab" [class.on]="tab() === t.key" [attr.aria-selected]="tab() === t.key" (click)="detailTab = t.key">
                  {{ t.label }} @if (t.n !== null) { <span class="n">{{ t.n }}</span> }
                </button>
              }
            </div>

            @switch (tab()) {
              @case ('why') {
                <div class="stack md">
                  @if (intel.fit_reason) { <div class="fact"><div class="k">Por qué encaja</div><div class="v">{{ intel.fit_reason }}</div></div> }
                  @if (intel.technologies.length || intel.tech_verdict) {
                    <div class="fact">
                      <div class="k">Tecnología que usan</div>
                      @if (intel.technologies.length) {
                        <div class="chips mt-1">@for (t of intel.technologies; track t) { <span class="tag">{{ t }}</span> }</div>
                      }
                      @if (intel.tech_verdict) { <div class="v mt-1">{{ intel.tech_verdict }}</div> }
                    </div>
                  }
                  @if (intel.buy_signals.length) {
                    <div class="fact">
                      <div class="k">Señales de compra</div>
                      @for (s of intel.buy_signals; track $index) {
                        <div class="finding">
                          <span class="badge gray">{{ s.category }}</span>
                          <span class="txt">{{ s.description }}</span>
                          @if (s.strength) { <span class="muted small">{{ s.strength }}</span> }
                          @if (safeUrl(s.source); as u) { <a class="link small" [href]="u" target="_blank" rel="noopener">fuente ↗</a> }
                        </div>
                      }
                    </div>
                  }
                </div>
              }
              @case ('findings') {
                <div class="stack md">
                  @for (g of groups(); track g.label) {
                    <div>
                      <div class="text-sm fw-700">{{ g.label }}</div>
                      @for (f of g.items; track $index) {
                        <div class="finding">
                          <span class="txt">{{ f.finding }}</span>
                          <span class="badge" [class]="confClass(f.confidence)" title="Confianza del hallazgo">{{ f.confidence }}</span>
                          @if (safeUrl(f.source); as u) { <a class="link small" [href]="u" target="_blank" rel="noopener">fuente ↗</a> }
                          @else if (f.source) { <span class="muted small">{{ f.source }}</span> }
                        </div>
                      }
                    </div>
                  }
                </div>
              }
              @case ('gaps') {
                <div class="text-sm muted mb-1">Aprovecha la llamada para averiguarlo:</div>
                <ul class="bullets text-sm mt-0">@for (g of intel.gaps; track $index) { <li>{{ g }}</li> }</ul>
              }
              @case ('evidence') {
                @for (e of intel.evidence; track $index) {
                  <div class="ev">
                    @if (safeUrl(e.url); as u) { <a class="link" [href]="u" target="_blank" rel="noopener">{{ e.title || e.url }}</a> }
                    @else { {{ e.title || e.url }} }
                    <span class="muted small"> · {{ e.source }}</span>
                    @if (e.snippet) { <div class="sn">{{ e.snippet }}</div> }
                  </div>
                }
              }
            }
          </div>
        }

        @if (intel.researched_at) {
          <div class="muted small">Investigado el {{ intel.researched_at | date: 'dd/MM/yyyy HH:mm' }}</div>
        }
      </div>
    }
  `,
})
export class SalesIntelCard {
  private toast = inject(ToastService);
  private auth = inject(AuthService);
  private _intel!: SalesIntel;

  /** El backend puede omitir listas: se normalizan aquí para que la plantilla
   * no tenga que defenderse de cada una (y las secciones vacías no se pinten). */
  @Input({ required: true })
  set intel(v: SalesIntel) {
    const rucChanged = !this._intel || this._intel.ruc !== v.ruc;
    this._intel = {
      ...v,
      discovery_questions: v.discovery_questions ?? [],
      technologies: v.technologies ?? [],
      findings: v.findings ?? [],
      gaps: v.gaps ?? [],
      buy_signals: v.buy_signals ?? [],
      contacts: v.contacts ?? [],
      evidence: v.evidence ?? [],
    };
    // Precarga la sugerencia solo si el usuario aún no escribió nada.
    if (!this.domainInput.trim() && v.suggested_domain) this.domainInput = v.suggested_domain;
    if (rucChanged) this.restore();
    this.buildPlan();
  }
  get intel(): SalesIntel {
    return this._intel;
  }

  /** Mientras el reintento corre, el campo y el botón se bloquean. */
  @Input() busy = false;
  /** Teléfono oficial del registro (si quien usa la tarjeta lo tiene). */
  @Input() set officialPhone(v: string | null | undefined) {
    this._officialPhone = (v || '').trim() || null;
    if (this._intel) this.buildPlan();
  }
  get officialPhone(): string | null {
    return this._officialPhone;
  }
  private _officialPhone: string | null = null;

  /** Dominio escrito por el vendedor para reintentar (estado needs_domain). */
  @Output() retryDomain = new EventEmitter<string>();
  /** El vendedor pidió traer empleados (promover a cuenta). Solo se ofrece si alguien escucha. */
  @Output() findPeople = new EventEmitter<void>();

  domainInput = '';
  plan: PlanStep[] = [];
  /** Pasos hechos y preguntas ya hechas: por RUC, guardados en este navegador. */
  done = new Set<StepKey>();
  asked = new Set<number>();
  open: StepKey | null = null;
  detailTab: DetailTab | null = null;

  retry(): void {
    const d = this.domainInput.trim();
    if (d && !this.busy) this.retryDomain.emit(d);
  }

  canFindPeople(): boolean {
    return this.findPeople.observed;
  }

  // ---------------------------------------------------------------- plan

  private buildPlan(): void {
    const i = this._intel;
    if (!i || i.status !== 'ok') {
      this.plan = [];
      return;
    }
    const steps: PlanStep[] = [];
    if (i.pain_hypothesis || i.value_hypothesis) {
      steps.push({ key: 'prep', title: 'Prepárate (1 minuto)', hint: 'Qué les duele y qué les puedes ofrecer' });
    }
    const ranked = this.rankedContacts();
    const who = ranked[0];
    steps.push({
      key: 'reach',
      title: who ? `Contacta a ${who.name}` : this.officialPhone ? 'Llama a la central' : 'Encuentra a quién llamar',
      hint: ranked.length
        ? `${ranked.length} contacto${ranked.length === 1 ? '' : 's'} encontrado${ranked.length === 1 ? '' : 's'}${this.officialPhone ? ' + central' : ''}`
        : this.officialPhone ? `Pide por ${this.askForWhom()}` : 'No hay contactos directos todavía',
    });
    if (i.suggested_approach) {
      steps.push({ key: 'open', title: 'Abre la conversación', hint: 'Guion sugerido para los primeros 30 segundos' });
    }
    if (i.discovery_questions.length) {
      steps.push({ key: 'ask', title: 'Haz las preguntas clave', hint: `${i.discovery_questions.length} preguntas para calificar la oportunidad` });
    }
    steps.push({ key: 'follow', title: 'Si no contesta, deja rastro', hint: 'Correo listo para enviar y LinkedIn' });
    steps.push({ key: 'log', title: 'Registra el resultado', hint: 'Anota la llamada y agenda el próximo contacto' });
    this.plan = steps;
    // Abre el primer paso pendiente (si el usuario no tiene otro abierto).
    if (!this.open || !steps.some((s) => s.key === this.open)) this.open = this.current();
  }

  /** El primer paso sin marcar: el que el vendedor tiene que hacer ahora. */
  current(): StepKey | null {
    return this.plan.find((s) => !this.done.has(s.key))?.key ?? null;
  }

  doneCount(): number {
    return this.plan.filter((s) => this.done.has(s.key)).length;
  }

  toggleDone(k: StepKey): void {
    if (this.done.has(k)) {
      this.done.delete(k);
    } else {
      this.done.add(k);
      // Al marcar el paso abierto, se avanza solo al siguiente pendiente.
      if (this.open === k) this.open = this.current();
    }
    this.persist();
  }

  toggleAsked(idx: number): void {
    if (this.asked.has(idx)) this.asked.delete(idx);
    else this.asked.add(idx);
    this.persist();
  }

  resetPlan(): void {
    this.done.clear();
    this.asked.clear();
    this.open = this.current();
    this.persist();
  }

  private storeKey(): string {
    return `pb2b.plan.${this._intel?.ruc}`;
  }

  private restore(): void {
    this.done = new Set();
    this.asked = new Set();
    this.open = null;
    this.detailTab = null;
    try {
      const raw = localStorage.getItem(this.storeKey());
      if (!raw) return;
      const v = JSON.parse(raw) as { done?: StepKey[]; asked?: number[] };
      this.done = new Set(v.done ?? []);
      this.asked = new Set(v.asked ?? []);
    } catch {
      /* sin almacenamiento: el plan arranca vacío */
    }
  }

  private persist(): void {
    try {
      localStorage.setItem(this.storeKey(), JSON.stringify({ done: [...this.done], asked: [...this.asked] }));
    } catch {
      /* ignorado: el progreso solo dura esta sesión */
    }
  }

  // ---------------------------------------------------------------- siguiente paso

  next(): NextAction {
    const best = this.rankedContacts()[0];
    const role = best?.title ? ` (${best.title})` : '';
    if (best?.phone) {
      return {
        kind: 'call', href: 'tel:' + best.phone, label: 'Llamar',
        title: `Llama a ${best.name}${role}`,
        detail: this.intel.suggested_approach ? 'Antes, lee el guion del paso "Abre la conversación".' : best.phone,
      };
    }
    if (this.officialPhone) {
      return {
        kind: 'call', href: 'tel:' + this.officialPhone, label: 'Llamar a la central',
        title: best ? `Llama a la central y pide por ${best.name}${role}` : `Llama a la central y pide por ${this.askForWhom()}`,
        detail: `${this.officialPhone} · teléfono del registro oficial`,
      };
    }
    if (best?.email) {
      return {
        kind: 'mail', href: this.mailto(best), label: 'Escribir correo',
        title: `Escríbele a ${best.name}${role}`, detail: 'No hay teléfono directo: el correo ya va redactado.',
      };
    }
    const li = best && this.safeUrl(best.linkedin_url);
    if (best && li) {
      return {
        kind: 'linkedin', href: li, label: 'Abrir LinkedIn',
        title: `Conecta con ${best.name}${role} en LinkedIn`, detail: 'Es el único canal encontrado: preséntate con una nota corta.',
      };
    }
    return {
      kind: 'people',
      title: 'Encuentra a quién llamar',
      detail: this.canFindPeople()
        ? 'La investigación no encontró contactos directos. Busca a los empleados de la empresa para elegir al decisor.'
        : 'La investigación no encontró contactos directos. Abre la empresa desde Búsqueda inteligente para buscar empleados.',
    };
  }

  /** Contactos ordenados por lo fácil que es alcanzarlos: teléfono > correo > LinkedIn. */
  rankedContacts(): SalesIntelContact[] {
    const score = (c: SalesIntelContact) => (c.phone ? 4 : 0) + (c.email ? 2 : 0) + (this.safeUrl(c.linkedin_url) ? 1 : 0);
    return [...(this._intel?.contacts ?? [])].filter((c) => c.name).sort((a, b) => score(b) - score(a));
  }

  hasDirectLine(): boolean {
    return this.rankedContacts().some((c) => c.phone || c.email);
  }

  bestEmailContact(): SalesIntelContact | null {
    return this.rankedContacts().find((c) => c.email) ?? null;
  }

  linkedinContacts(): SalesIntelContact[] {
    return this.rankedContacts().filter((c) => this.safeUrl(c.linkedin_url)).slice(0, 3);
  }

  /** A quién pedir al llamar a la central: el decisor si hay uno, si no el área típica. */
  askForWhom(): string {
    const c = this.rankedContacts()[0];
    if (c) return c.title ? `${c.name} (${c.title})` : c.name;
    return 'el área de servicio al cliente u operaciones';
  }

  firstName(full: string): string {
    return (full || '').trim().split(/\s+/)[0] || full;
  }

  // ---------------------------------------------------------------- correo

  emailSubject(): string {
    const company = this.intel.commercial_name || this.intel.name || 'su empresa';
    return `Atención al cliente en ${company}`;
  }

  emailDraft(c: SalesIntelContact | null = this.bestEmailContact()): string {
    const company = this.intel.commercial_name || this.intel.name || 'su empresa';
    const me = this.auth.user()?.full_name || '[tu nombre]';
    const hello = c ? `Hola ${this.firstName(c.name)},` : 'Hola,';
    const value = (this.intel.value_hypothesis || '').trim();
    const pitch = value
      ? `Revisando cómo ${company} atiende a sus clientes, creo que podemos ayudarles: ${value.charAt(0).toLowerCase()}${value.slice(1)}`
      : `Ayudamos a empresas en Ecuador a mejorar su atención al cliente y su contact center, y creo que a ${company} le puede servir.`;
    return `Asunto: ${this.emailSubject()}\n\n${hello}\n\nSoy ${me}, de SETEINFO. ${pitch}\n\n¿Tendría 15 minutos esta semana para una llamada corta?\n\nSaludos,\n${me}`;
  }

  mailto(c: SalesIntelContact): string {
    const body = this.emailDraft(c).replace(/^Asunto:.*\n\n/, '');
    return `mailto:${c.email}?subject=${encodeURIComponent(this.emailSubject())}&body=${encodeURIComponent(body)}`;
  }

  copy(text: string | null | undefined, what: string): void {
    if (!text) return;
    if (!navigator.clipboard) {
      this.toast.error('No se pudo copiar: el navegador no da acceso al portapapeles');
      return;
    }
    navigator.clipboard.writeText(text).then(
      () => this.toast.success(`${what} copiado`),
      () => this.toast.error('No se pudo copiar: el navegador bloqueó el portapapeles'),
    );
  }

  // ---------------------------------------------------------------- respaldo

  tabs(): { key: DetailTab; label: string; n: number | null }[] {
    const i = this.intel;
    const out: { key: DetailTab; label: string; n: number | null }[] = [];
    if (i.fit_reason || i.technologies.length || i.tech_verdict || i.buy_signals.length) {
      out.push({ key: 'why', label: 'Por qué esta cuenta', n: null });
    }
    if (i.findings.length) out.push({ key: 'findings', label: 'Hallazgos', n: i.findings.length });
    if (i.gaps.length) out.push({ key: 'gaps', label: 'Lo que falta averiguar', n: i.gaps.length });
    if (i.evidence.length) out.push({ key: 'evidence', label: 'Fuentes', n: i.evidence.length });
    return out;
  }

  /** La pestaña elegida, o la primera disponible. */
  tab(): DetailTab | null {
    const t = this.tabs();
    return t.some((x) => x.key === this.detailTab) ? this.detailTab : (t[0]?.key ?? null);
  }

  /** Hallazgos agrupados por tema conocido, y al final los temas que el
   * backend añada después (no se pierden por no estar en la lista). */
  groups(): { label: string; items: SalesIntelFinding[] }[] {
    const byTopic = new Map<string, SalesIntelFinding[]>();
    for (const f of this.intel.findings) {
      const k = (f.topic || '').toLowerCase();
      byTopic.set(k, [...(byTopic.get(k) ?? []), f]);
    }
    const out: { label: string; items: SalesIntelFinding[] }[] = [];
    for (const t of TOPICS) {
      const items = byTopic.get(t.key);
      if (items) out.push({ label: t.label, items });
      byTopic.delete(t.key);
    }
    for (const [k, items] of byTopic) out.push({ label: k || 'Otros', items });
    return out;
  }

  bandClass(): string {
    return bandClass(this.intel.account_band);
  }

  confClass(c: string): string {
    const v = (c || '').toLowerCase();
    return v === 'alta' ? 'green' : v === 'media' ? 'amber' : 'gray';
  }

  /** Solo enlaces http(s): las fuentes vienen de la web y un `javascript:`
   * en un href sería una puerta de entrada. Devuelve null si no es navegable. */
  safeUrl(u: string | null | undefined): string | null {
    return u && /^https?:\/\//i.test(u.trim()) ? u.trim() : null;
  }
}
