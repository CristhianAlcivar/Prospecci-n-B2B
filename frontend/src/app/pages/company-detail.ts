import { Observable } from 'rxjs';
import { Component, OnInit, ViewChild, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { LiveCountsService } from '../core/live-counts.service';
import { ToastService } from '../core/toast.service';
import {
  AccountCard,
  CompanyContact,
  CompanyPerson,
  EvidenceSource,
  Firmographics,
  TargetCompany,
} from '../core/models';
import { apiError, fmtDate } from '../core/util';
import { stageBadge, stageLabel } from '../core/sales';
import { avatarClass, bandClass } from '../core/tones';
import { Icon } from '../shared/icon';
import { AccountSalesPanel } from '../shared/account-sales-panel';
import { StateBlock } from '../shared/state-block';
import { DecisionMap } from '../shared/decision-map';

type Tab = 'brief' | 'outreach' | 'overview' | 'people' | 'decisores' | 'finance' | 'contacts' | 'evidence' | 'seguimiento';

/**
 * Rosters and contacts carry Ecuadorian names and titles as recorded ("Martínez",
 * "Gerente de Operación"), but nobody types accents into a search box. NFD splits
 * each accented letter into base + combining mark, so dropping the marks (\p{M})
 * leaves the accent-free lowercase form both sides can be compared on. Kept
 * identical to the helper in priorities/messages/research/agent-runs so the app
 * does not search one way per tab.
 */
function norm(v: string): string {
  return v.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

/**
 * Apollo-style company record: open a company and browse its profile in
 * tabs — Resumen (overview), Empleados (roster), Finanzas (revenue/funding)
 * and Contactos (decision-makers cross-linked with leads).
 */
@Component({
  selector: 'app-company-detail',
  imports: [FormsModule, RouterLink, StateBlock, AccountSalesPanel, Icon, DecisionMap],
  styles: [
    `
      /* Flujo de agentes que produjo el primer contacto (traza del orquestador). */
      .agent-flow { display: flex; align-items: stretch; gap: 0; overflow-x: auto; padding-bottom: 4px; }
      .af-node { flex: 0 0 auto; min-width: 150px; max-width: 220px; border: 1px solid var(--ai-border);
        background: var(--surface); border-radius: var(--radius-sm); padding: var(--sp-2) 10px; box-shadow: var(--shadow-xs); }
      .af-agent { font-weight: 600; font-size: var(--fs-xs); display: flex; align-items: center; gap: 5px; color: var(--ai-ink); text-transform: capitalize; }
      .af-model { font-size: var(--fs-xs); font-family: var(--font-mono); color: var(--text-2); margin: 2px 0; word-break: break-all; }
      .af-detail { font-size: var(--fs-xs); color: var(--muted); }
      .af-link { flex: 0 0 22px; align-self: center; height: 2px; background: var(--ai-border); }
      .q-issues { margin: 6px 0 0 18px; padding: 0; font-size: var(--fs-xs); }
      .q-issues li.err { color: var(--neg); }
      @media (max-width: 640px) {
        .agent-flow { flex-direction: column; }
        .af-node { max-width: none; }
        .af-link { width: 2px; height: 12px; flex-basis: 12px; align-self: flex-start; margin-left: 18px; }
      }
      /* Letra de la cuenta (A+, A, B, C): el dato protagonista del brief. */
      .band {
        display: inline-block; min-width: 76px; padding: 14px 18px; border-radius: var(--radius);
        font-family: var(--font-display); font-variant-numeric: tabular-nums;
        font-size: var(--fs-metric); font-weight: 700; line-height: 1; border: 1px solid transparent;
      }
      .band { color: var(--tone, var(--muted)); background: var(--tone-bg, var(--surface-2)); border-color: var(--tone-border, var(--border)); }

      /* Borradores de primer contacto: conservan los saltos de línea del texto. */
      .msg-body { white-space: pre-wrap; font-size: var(--fs-base); line-height: 1.55; overflow-wrap: anywhere; }

      /* Fuentes leídas por el scraping. */
      .ev { border-left: 2px solid var(--border); padding: 2px 0 2px var(--sp-3); }
      .ev + .ev { margin-top: var(--sp-3); }
      .ev-t { font-size: var(--fs-base); font-weight: 500; color: var(--primary); overflow-wrap: anywhere; }
      .ev-t:hover { text-decoration: underline; }
      .ev-u { font-size: var(--fs-xs); font-family: var(--font-mono); color: var(--muted); margin-top: 1px; }
      .ev-s { font-size: var(--fs-sm); color: var(--text-2); margin-top: var(--sp-1); line-height: 1.45; }

      /* Fictitious rows must read as "do not touch" BEFORE the vendor parses
         the source column: red tint + a red rail on the name cell. The :hover
         override is needed because .tbl's global hover would wash the tint out. */
      table.tbl tbody tr.fake td,
      table.tbl tbody tr.fake:hover td { background: var(--neg-bg); }
      table.tbl tbody tr.fake td.cell-name { box-shadow: inset 3px 0 0 var(--neg); }
      /* A struck-through address says "this mailbox does not exist" without words. */
      .fake-mail { text-decoration: line-through; opacity: 0.7; }

      /* Fila desplegada con la trayectoria de un empleado. */
      table.tbl tbody tr.trail td { background: var(--surface-2); }

      /* Cifras financieras: suelen ser rangos largos ("$10M–$50M"), no caben a 28px. */
      .kpi .value.fit { font-size: var(--fs-xl); overflow-wrap: anywhere; font-family: var(--font-display); font-variant-numeric: tabular-nums; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <a routerLink="/companies" class="back">← Empresas calificadas</a>
        @if (company) {
          <div class="row top nowrap">
            <div class="avatar lg {{ avatar(company.name) }}">
              @if (logoUrl) { <img [src]="logoUrl" alt="" /> } @else { {{ initial }} }
            </div>
            <div class="grow">
              <h1 class="break">{{ company.name }}</h1>
              @if (fg.razon_social && fg.razon_social !== company.name) {
                <div class="muted small">Razón social: {{ fg.razon_social }}</div>
              }
              <a class="muted small mono break" [href]="'https://' + company.domain" target="_blank">{{ company.domain }} ↗</a>
              <div class="chips mt-2">
                <button type="button" class="badge {{ stageBadge(company.sales_stage) }}" style="cursor: pointer"
                  title="Etapa del proceso comercial: clic para ver el seguimiento" (click)="tab = 'seguimiento'">
                  Etapa: {{ stageLabel(company.sales_stage) }}
                </button>
                <span class="badge {{ bandBadge(company.account_band) }}">Cuenta {{ company.account_band || '—' }}</span>
                <span class="badge {{ techCls(company.tech_category) }}">{{ techLabel(company.tech_category) }}</span>
                <span class="badge {{ statusCls(company.status) }}">{{ statusLabel(company.status) }}</span>
                @if (company.contacted_at) {
                  <span class="badge green" [title]="contactedTitle">✓ Contactada {{ date(company.contacted_at) }}</span>
                }
                @if (company.client_since) {
                  <span class="badge blue" title="Ya trabajamos con esta empresa: no aparece en las búsquedas de prospectos">Cliente desde {{ date(company.client_since) }}</span>
                }
                @if (company.industry) { <span class="badge gray">{{ company.industry }}</span> }
                @if (fg.location) { <span class="badge gray"><app-icon name="map-pin" [size]="12" /> {{ fg.location }}</span> }
              </div>
            </div>
          </div>
        }
      </div>
      <div class="actions">
        <button class="btn" (click)="consolidate(true)" [disabled]="consolidating || investigating || !company"
          title="Repite la búsqueda profunda en la web y reconsolida (más lento — solo si quieres datos frescos)">
          <app-icon name="refresh" /> Búsqueda profunda
        </button>
        <button class="btn" (click)="enrich()" [disabled]="enriching || !company"
          title="Refresca firmográficos + empleados combinando fuentes: Apollo (usa créditos) + web pública de la empresa + estimación IA">
          @if (enriching) { <span class="spinner"></span> Enriqueciendo… }
          @else { <app-icon name="zap" /> Enriquecer datos }
        </button>
        <button class="btn" (click)="setClient(!company?.client_since)" [disabled]="markingClient || !company"
          [title]="company?.client_since ? 'Vuelve a tratarla como prospecto: aparecerá otra vez en las búsquedas' : 'Ya trabajamos con ella: sale de todas las búsquedas de prospectos y de Prioridades'">
          @if (markingClient) { <span class="spinner"></span> Guardando… }
          @else if (company?.client_since) { <app-icon name="x" [size]="14" /> Quitar de clientes }
          @else { <app-icon name="check" [size]="14" /> Es cliente }
        </button>
        @if (company?.contacted_at) {
          <button class="btn" (click)="setContacted(false)" [disabled]="marking"
            title="Devuelve la cuenta a la rotación: vuelve a Prioridades y al pipeline">
            <app-icon name="refresh" [size]="14" /> Volver a pendientes
          </button>
        } @else {
          <button class="btn" (click)="setContacted(true)" [disabled]="marking || !company"
            title="Sácala de la rotación: no volverá a aparecer en Prioridades, ni la preparará ni la retrabajará el pipeline">
            @if (marking) { <span class="spinner"></span> Marcando… }
            @else { ✓ Ya la contacté }
          </button>
        }
        <button class="btn primary" (click)="consolidate(false)" [disabled]="consolidating || investigating || !company"
          title="Investiga la web (solo la 1ª vez) y genera el brief consultivo — toda la información en un solo paso, guardada en la base">
          @if (consolidating) { <span class="spinner"></span> Consolidando… }
          @else { <app-icon name="check-circle" /> Consolidar info }
        </button>
      </div>
    </div>

    <div class="page">
      <app-state-block [loading]="loading" [error]="loadError" [empty]="!loading && !company"
        emptyTitle="Empresa no encontrada" emptyText="Vuelve a la lista e inténtalo de nuevo.">
        @if (company) {
          <div class="stack">
          <div class="tabs mb-0">
            <button class="tab" [class.on]="tab === 'seguimiento'" (click)="tab = 'seguimiento'">Seguimiento</button>
            <button class="tab" [class.on]="tab === 'brief'" (click)="tab = 'brief'">
              Brief de venta
              @if (company.account_band) { <span class="badge {{ bandBadge(company.account_band) }}">{{ company.account_band }}</span> }
            </button>
            <button class="tab" [class.on]="tab === 'outreach'" (click)="tab = 'outreach'">
              Primer contacto
              @if (company.outreach_generated_at) { <span class="badge green">✓</span> }
            </button>
            <button class="tab" [class.on]="tab === 'overview'" (click)="tab = 'overview'">Resumen</button>
            <button class="tab" [class.on]="tab === 'people'" (click)="tab = 'people'">
              Empleados <span class="n">{{ people.length || company.people_count }}</span>
            </button>
            <button class="tab" [class.on]="tab === 'decisores'" (click)="tab = 'decisores'">Mapa de decisores</button>
            <button class="tab" [class.on]="tab === 'finance'" (click)="tab = 'finance'">Finanzas</button>
            <button class="tab" [class.on]="tab === 'contacts'" (click)="tab = 'contacts'">
              Contactos <span class="n">{{ contacts.length || company.contact_count }}</span>
            </button>
            <button class="tab" [class.on]="tab === 'evidence'" (click)="tab = 'evidence'">
              Evidencia
              @if (company.research_evidence.length) { <span class="n">{{ company.research_evidence.length }}</span> }
            </button>
          </div>

          <!-- ============ SEGUIMIENTO ============ -->
          @if (tab === 'seguimiento') {
            <app-account-sales-panel [companyId]="company.id" (stageChange)="onStageChange($event)" />
          }

          <!-- ============ BRIEF DE VENTA ============ -->
          @if (tab === 'brief') {
            <div class="with-aside">
              <div class="card self-start">
                <div class="hd"><h3>Probabilidad de compra</h3></div>
                <div class="bd">
                  <div class="text-center">
                    <div class="band {{ bandCls(company.account_band) }}">{{ company.account_band || '—' }}</div>
                    <div class="muted small tabular mono mt-2">{{ company.account_score ?? '—' }}/100</div>
                  </div>
                  <div class="stack md mt-4">
                    @for (b of breakdownRows(); track b.label) {
                      <div class="stack xs">
                        <div class="row sm between nowrap small">
                          <span>{{ b.label }}</span><span class="muted tabular nowrap">{{ b.value }}/{{ b.max }}</span>
                        </div>
                        <div class="meter"><i [style.width.%]="b.max ? (b.value / b.max) * 100 : 0"></i></div>
                      </div>
                    }
                  </div>
                  @if (company.signals_checked_at) {
                    <div class="help mt-3">Señales de compra reales (Fase 4) — el componente "señales" usa evidencia web.</div>
                  } @else {
                    <div class="help mt-3">Las "señales de compra" son un proxy — pulsa "Detectar señales" abajo para usar datos reales.</div>
                  }
                </div>
              </div>

              <div class="card ai">
                <div class="hd">
                  <h3>Hipótesis consultiva</h3><div class="spacer"></div>
                  <button class="btn sm ai" (click)="generateBrief()" [disabled]="briefing">
                    @if (briefing) { <span class="spinner"></span> Generando… }
                    @else { <app-icon [name]="company.brief_generated_at ? 'refresh' : 'sparkles'" /> {{ company.brief_generated_at ? 'Regenerar' : 'Generar hipótesis' }} }
                  </button>
                </div>
                <div class="bd">
                  @if (company.brief_generated_at) {
                    <div class="section-title">Dolor probable</div>
                    <div class="bubble">{{ company.pain_hypothesis }}</div>
                    <div class="section-title">Hipótesis de valor (Genesys)</div>
                    <div class="bubble">{{ company.value_hypothesis }}</div>
                    <div class="section-title">Preguntas de discovery</div>
                    <ol class="bullets">
                      @for (q of company.discovery_questions; track $index) { <li>{{ q }}</li> }
                    </ol>
                  } @else {
                    <div class="empty-hint">Aún sin hipótesis. Pulsa "Generar hipótesis" para tener dolor probable, propuesta de valor y 3 preguntas listas para abrir la conversación consultiva.</div>
                  }
                </div>
              </div>
            </div>

            <div class="card">
              <div class="hd">
                <h3>Señales de compra</h3><div class="spacer"></div>
                <button class="btn sm ai" (click)="detectSignals()" [disabled]="detectingSignals">
                  @if (detectingSignals) { <span class="spinner"></span> Detectando… }
                  @else { <app-icon [name]="company.signals_checked_at ? 'refresh' : 'search'" /> {{ company.signals_checked_at ? 'Actualizar señales' : 'Detectar señales' }} }
                </button>
              </div>
              <div class="bd">
                @if (company.signals_checked_at) {
                  @if (company.signals_summary) { <div class="muted small mb-3">{{ company.signals_summary }}</div> }
                  @if (company.buy_signals.length) {
                    <div class="stack sm">
                      @for (s of company.buy_signals; track $index) {
                        <div class="row sm top">
                          <span class="badge {{ strengthCls(s.strength) }} shrink-0">{{ signalLabel(s.category) }} · {{ s.strength }}</span>
                          <div class="small grow minw-sm">{{ s.description }}
                            @if (s.source) { · <a [href]="s.source" target="_blank" class="link mono small">fuente ↗</a> }
                          </div>
                        </div>
                      }
                    </div>
                  } @else {
                    <div class="empty-hint">No se detectaron señales recientes en la web pública.</div>
                  }
                } @else {
                  <div class="empty-hint">Sin analizar. Detecta contrataciones de CX, expansión, transformación digital, crecimiento o problemas de servicio — alimenta con datos reales los 30 puntos de "señales" del score.</div>
                }
              </div>
            </div>
          }

          <!-- ============ PRIMER CONTACTO ============ -->
          @if (tab === 'outreach') {
            <div class="card">
              <div class="hd">
                <h3>Primer contacto</h3><div class="spacer"></div>
                <button class="btn sm ai" (click)="generateOutreach()" [disabled]="outreaching">
                  @if (outreaching) { <span class="spinner"></span> Generando… }
                  @else { <app-icon [name]="company.outreach_generated_at ? 'refresh' : 'sparkles'" /> {{ company.outreach_generated_at ? 'Regenerar' : 'Generar mensajes' }} }
                </button>
              </div>
              <div class="bd">
                @if (company.outreach_generated_at && company.outreach['email_body']) {
                  <div class="stack md">
                    @if (company.outreach.recipient; as r) {
                      <div class="alert info">
                        <div><span class="alert-title">Para {{ r.name }}{{ r.title ? ' · ' + r.title : '' }} — {{ r.role_label }}{{ r.product_name ? ' · ' + r.product_name : '' }}</span>
                          <div class="small">Ángulo: {{ r.angle }}</div>
                        </div>
                        <button class="btn sm" (click)="tab = 'decisores'">Cambiar destinatario</button>
                      </div>
                    }
                    @if (company.outreach.trace?.length) {
                      <div class="agent-flow" aria-label="Agentes que produjeron estos mensajes">
                        @for (s of company.outreach.trace; track $index; let last = $last) {
                          <div class="af-node" [title]="s.detail">
                            <div class="af-agent"><app-icon name="check-circle" [size]="13" /> {{ s.agent }}</div>
                            <div class="af-model mono">{{ s.model }}</div>
                            <div class="af-detail">{{ s.detail }}</div>
                          </div>
                          @if (!last) { <div class="af-link" aria-hidden="true"></div> }
                        }
                      </div>
                    }
                    @if (company.outreach.quality; as q) {
                      <div class="box ai">
                        <div class="row sm between">
                          <b>Validación de calidad</b>
                          <span class="badge {{ qualityTone(q.verdict) }}">{{ q.verdict }} · {{ q.score }}/100</span>
                        </div>
                        <div class="small muted mt-1">Revisado por: {{ q.reviewed_by.join(' + ') }}</div>
                        @if (q.issues.length) {
                          <ul class="q-issues">
                            @for (i of q.issues; track $index) {
                              <li [class.err]="i.severity === 'error'"><b>{{ i.field }}</b>: {{ i.message }}
                                @if (i.source !== 'reglas') { <span class="muted">({{ i.source }})</span> }</li>
                            }
                          </ul>
                        } @else { <div class="small mt-1">Sin observaciones.</div> }
                      </div>
                    }
                    <div class="box">
                      <div class="row sm between mb-2"><b class="row xs nowrap"><span class="tone-chip sm tone-primary"><app-icon name="mail" /></span> Email inicial</b>
                        <button class="btn sm" (click)="copy(emailText(), 'email')">{{ copied === 'email' ? '✓ Copiado' : 'Copiar' }}</button>
                      </div>
                      <div class="muted small mb-2">Asunto: <b class="text-default">{{ company.outreach['email_subject'] }}</b></div>
                      <div class="msg-body">{{ company.outreach['email_body'] }}</div>
                    </div>
                    <div class="box">
                      <div class="row sm between mb-2"><b class="row xs nowrap"><span class="tone-chip sm stage-descubrimiento"><app-icon name="linkedin" /></span> Mensaje de LinkedIn</b>
                        <button class="btn sm" (click)="copy(company.outreach['linkedin'], 'linkedin')">{{ copied === 'linkedin' ? '✓ Copiado' : 'Copiar' }}</button>
                      </div>
                      <div class="msg-body">{{ company.outreach['linkedin'] }}</div>
                    </div>
                    <div class="box">
                      <div class="row sm between mb-2"><b class="row xs nowrap"><span class="tone-chip sm stage-calificacion"><app-icon name="phone" /></span> Guion de llamada</b>
                        <button class="btn sm" (click)="copy(company.outreach['call_script'], 'call')">{{ copied === 'call' ? '✓ Copiado' : 'Copiar' }}</button>
                      </div>
                      <div class="msg-body">{{ company.outreach['call_script'] }}</div>
                    </div>
                    <div class="help">Borradores generados con IA a partir del brief — revísalos y ajústalos antes de enviar.</div>
                  </div>
                } @else {
                  <div class="empty-hint">Aún sin mensajes. Pulsa "Generar mensajes" para tener el email, el mensaje de LinkedIn y el guion de llamada — personalizados por industria y listos para copiar. (Si no hay brief, se genera primero.)</div>
                }
              </div>
            </div>

            <!-- Cerrar el ciclo: lo que se acaba de enviar se registra aquí, y
                 la cuenta sale de la rotación de prospección. -->
            <div class="card">
              <div class="hd"><h3>¿Ya la contactaste?</h3></div>
              <div class="bd">
                @if (company.contacted_at) {
                  <div class="alert success">
                    <div>
                      <span class="alert-title">Contactada el {{ date(company.contacted_at) }}
                        @if (company.contact_channel) { · por {{ channelLabel(company.contact_channel) }} }
                      </span>
                      @if (company.contact_note) { <div class="small mt-1">{{ company.contact_note }}</div> }
                      <div class="small mt-1">
                        Está fuera de la rotación: no aparece en Prioridades, no se prepara sola y el pipeline no vuelve a trabajarla.
                      </div>
                    </div>
                    <button class="btn sm" (click)="setContacted(false)" [disabled]="marking">
                      <app-icon name="refresh" [size]="14" /> Volver a pendientes
                    </button>
                  </div>
                } @else {
                  <div class="muted small mb-3">
                    Regístralo y esta empresa deja de contarse como pendiente: sale de Prioridades, de la preparación automática y del pipeline de descubrimiento.
                  </div>
                  <div class="toolbar flush">
                    <select class="select maxw-xs" [(ngModel)]="contactChannel">
                      @for (ch of channels; track ch.value) { <option [value]="ch.value">{{ ch.label }}</option> }
                    </select>
                    <input class="input grow" placeholder="Nota (opcional): con quién hablaste, qué acordaron…" [(ngModel)]="contactNote" />
                    <button class="btn primary" (click)="setContacted(true)" [disabled]="marking">
                      @if (marking) { <span class="spinner"></span> Marcando… }
                      @else { ✓ Ya la contacté }
                    </button>
                  </div>
                }
              </div>
            </div>
          }

          <!-- ============ RESUMEN ============ -->
          @if (tab === 'overview') {
            <div class="with-aside right">
              <div class="stack">
                <div class="card"><div class="hd"><h3>Descripción</h3></div><div class="bd">
                  <div class="break">{{ fg.description || company.research_summary || 'Sin descripción aún — pulsa "Enriquecer datos".' }}</div>
                  @if (fg.keywords?.length) {
                    <div class="chips mt-3">
                      @for (k of fg.keywords!.slice(0, 12); track k) { <span class="tag">{{ k }}</span> }
                    </div>
                  }
                </div></div>

                <div class="card"><div class="hd"><h3>Datos de la empresa</h3></div><div class="bd">
                  <div class="facts">
                    <div class="fact"><div class="k">Industria</div><div class="v">{{ company.industry || '—' }}</div></div>
                    <div class="fact"><div class="k">Empleados</div><div class="v">{{ company.employee_count ?? company.size ?? '—' }}</div></div>
                    <div class="fact"><div class="k">Facturación anual</div><div class="v">{{ company.annual_revenue || '—' }}</div></div>
                    <div class="fact"><div class="k">Fundación</div><div class="v">{{ company.founded_year || '—' }}</div></div>
                    <div class="fact"><div class="k">Sede</div><div class="v">{{ fg.location || '—' }}</div></div>
                    <div class="fact"><div class="k">Teléfono</div><div class="v">{{ fg.phone || '—' }}</div></div>
                    <div class="fact"><div class="k">Web</div><div class="v">
                      <a [href]="fg.website_url || 'https://' + company.domain" target="_blank" class="link mono small">{{ company.domain }} ↗</a>
                    </div></div>
                    <div class="fact"><div class="k">LinkedIn</div><div class="v">
                      @if (fg.linkedin_url) { <a [href]="fg.linkedin_url" target="_blank" class="link mono small">perfil ↗</a> } @else { — }
                    </div></div>
                  </div>
                  @if (sourceNote) { <div class="help mt-3">{{ sourceNote }}</div> }
                </div></div>

                <div class="card"><div class="hd"><h3>Tecnología y equipos</h3></div><div class="bd">
                  <div class="small"><b>CCaaS:</b> {{ company.tech_verdict || '—' }}</div>
                  @if (company.technologies.length) {
                    <div class="chips mt-2">
                      @for (t of company.technologies; track t) { <span class="badge {{ techCls(company.tech_category) }}">{{ t }}</span> }
                    </div>
                  }
                  @if (fg.technologies?.length) {
                    <div class="section-title">Stack tecnológico ({{ fg.technologies!.length }})</div>
                    <div class="chips">
                      @for (t of fg.technologies!.slice(0, 40); track t.name) { <span class="tag" [title]="t.category || ''">{{ t.name }}</span> }
                    </div>
                  }
                  @if (departmentList().length) {
                    <div class="section-title">Empleados por departamento</div>
                    <div class="facts">
                      @for (d of departmentList(); track d.name) {
                        <div class="fact"><div class="k">{{ d.name }}</div><div class="v">{{ d.count }}</div></div>
                      }
                    </div>
                  }
                  @if (socialList().length) {
                    <div class="section-title">Redes</div>
                    <div class="chips">
                      @for (s of socialList(); track s.k) { <a class="badge gray" [href]="s.v" target="_blank">{{ s.k }} ↗</a> }
                    </div>
                  }
                </div></div>
              </div>

              <div class="card ai self-start"><div class="hd"><h3>Investigación IA</h3></div><div class="bd">
                @if (company.researched_at) {
                  <div class="stack md">
                    @if (company.fit_score !== null) {
                      <div><span class="badge {{ fitCls(company.fit_score) }}">fit {{ company.fit_score }}/100</span></div>
                    }
                    <div class="small">{{ company.research_summary }}</div>
                    @if (company.fit_reason) {
                      <div class="small"><b>¿Por qué encaja?</b> {{ company.fit_reason }}</div>
                    }
                    @if (company.suggested_approach) {
                      <div class="small"><b>Cómo abordar:</b> {{ company.suggested_approach }}</div>
                    }
                  </div>
                } @else {
                  <div class="empty-hint">Sin investigación IA aún — se genera al ejecutar el pipeline (requiere proveedor LLM real).</div>
                }
              </div></div>
            </div>
          }

          <!-- ============ EMPLEADOS ============ -->
          @if (tab === 'people') {
            @if (fakePeople) {
              <div class="alert error">
                <div><span class="alert-title">{{ fakePeople }} de {{ people.length }} empleados son FICTICIOS.</span>
                  Los generó el modo demo (falta APOLLO_API_KEY): esas personas y sus correos
                  <b>no existen</b>. Están marcados en rojo — no los llames ni les escribas.
                </div>
              </div>
            }
            <div class="card">
              <div class="hd">
                <h3>Empleados ({{ filteredPeople.length }}/{{ people.length }})</h3>
                <div class="spacer"></div>
                <input class="input sm maxw-sm" placeholder="Buscar por nombre, cargo, área…" [(ngModel)]="peopleQuery" />
              </div>
              <div class="bd flush">
                <app-state-block [loading]="loadingPeople" [error]="null" [empty]="!people.length"
                  emptyTitle="Aún sin empleados"
                  emptyText='Pulsa "Enriquecer datos" para traer la plantilla (Apollo con API key; demo/IA sin ella).'>
                  @if (!filteredPeople.length) {
                    <div class="empty-hint">Ningún empleado coincide con «{{ peopleQuery }}».
                      <button class="linklike" (click)="peopleQuery = ''">Limpiar búsqueda</button>
                    </div>
                  } @else {
                  <div class="table-wrap flush">
                    <table class="tbl static">
                      <thead><tr><th>Nombre</th><th>Cargo</th><th>Área</th><th>Ubicación</th><th>Email</th><th>LinkedIn</th><th>Fuente</th></tr></thead>
                      <tbody>
                        @for (p of filteredPeople; track p.id) {
                          <tr [class.fake]="isFake(p.source)">
                            <td class="cell-name">{{ p.name }}
                              @if (isSurnameLocked(p)) {
                                <span class="cell-sub" title="Apollo oculta el apellido hasta revelar el contacto (enriquecer). El nombre se completa solo al revelarlo.">· apellido al revelar</span>
                              }
                              @if (p.seniority) { <span class="cell-sub">· {{ p.seniority }}</span> }
                              @if (p.headline) { <div class="cell-sub">{{ p.headline }}</div> }
                              <div class="text-xs mt-1">
                                @if (p.employment_history.length) {
                                  <button class="linklike" (click)="toggle(p.id)">{{ isOpen(p.id) ? '▾' : '▸' }} trayectoria ({{ p.employment_history.length }})</button>
                                } @else {
                                  <button class="linklike" (click)="enrichPerson(p)" [disabled]="enrichingPerson === p.id">
                                    @if (enrichingPerson === p.id) { <span class="spinner xs"></span> enriqueciendo… } @else { <app-icon name="zap" [size]="13" /> enriquecer }
                                  </button>
                                }
                              </div>
                            </td>
                            <td class="small">{{ p.title || '—' }}</td>
                            <td class="small">{{ p.department || '—' }}</td>
                            <td class="small">{{ p.location || '—' }}</td>
                            <td class="small mono">
                              <span [class.fake-mail]="isFake(p.source) && !!p.email">{{ p.email || '—' }}</span>
                              @if (p.email_status) { <span class="muted small">({{ p.email_status }})</span> }
                            </td>
                            <td class="nowrap">
                              @if (p.linkedin_url) { <a [href]="p.linkedin_url" target="_blank" class="link mono small">in ↗</a> }
                              @if (p.twitter_url) { <a [href]="p.twitter_url" target="_blank" class="link mono small ml-1">tw ↗</a> }
                              @if (p.github_url) { <a [href]="p.github_url" target="_blank" class="link mono small ml-1">gh ↗</a> }
                              @if (!p.linkedin_url && !p.twitter_url && !p.github_url) { — }
                            </td>
                            <td>
                              <span class="badge {{ srcCls(p.source) }}" [title]="srcTitle(p.source)">{{ srcLabel(p.source) }}</span>
                            </td>
                          </tr>
                          @if (isOpen(p.id)) {
                            <tr class="trail"><td colspan="7">
                              <div class="stack xs">
                                @for (h of p.employment_history; track $index) {
                                  <div class="small">{{ h.current ? '● ' : '○ ' }}<b>{{ h.title || '—' }}</b> · {{ h.company || '—' }} <span class="muted">{{ fmtPeriod(h) }}</span></div>
                                }
                                @if (p.functions.length) { <div class="muted small">Funciones: {{ p.functions.join(', ') }}</div> }
                              </div>
                            </td></tr>
                          }
                        }
                      </tbody>
                    </table>
                  </div>
                  }
                </app-state-block>
              </div>
            </div>
            @if (people.length && rosterSource) { <div class="help">{{ rosterNote }}</div> }
          }

          <!-- ============ FINANZAS ============ -->
          @if (tab === 'decisores') {
            <app-decision-map [companyId]="company.id" [refreshKey]="rosterVersion"
              (reveal)="revealFromMap($event)" (write)="writeTo($event)" (rosterChanged)="loadPeople()" />
          }

          @if (tab === 'finance') {
            <div class="kpi-grid">
              <div class="kpi"><div class="label">Facturación anual</div><div class="value fit">{{ company.annual_revenue || '—' }}</div></div>
              <div class="kpi"><div class="label">Empleados</div><div class="value fit">{{ company.employee_count ?? company.size ?? '—' }}</div></div>
              <div class="kpi"><div class="label">Financiación total</div><div class="value fit">{{ fg.total_funding || '—' }}</div></div>
              <div class="kpi"><div class="label">Año de fundación</div><div class="value fit">{{ company.founded_year || '—' }}</div></div>
            </div>

            <div class="card"><div class="hd"><h3>Detalle financiero</h3></div><div class="bd">
              <div class="facts">
                <div class="fact"><div class="k">Última ronda</div><div class="v">{{ fg.latest_funding_stage || '—' }}</div></div>
                <div class="fact"><div class="k">Fecha última ronda</div><div class="v">{{ fg.latest_funding_date || '—' }}</div></div>
                <div class="fact"><div class="k">Ticker bursátil</div><div class="v">{{ fg.publicly_traded_symbol || 'No cotiza' }}</div></div>
                <div class="fact"><div class="k">Capitalización</div><div class="v">{{ fg.market_cap || '—' }}</div></div>
              </div>
              @if (fg.revenue_notes) {
                <div class="bubble mt-3"><b>Notas:</b> {{ fg.revenue_notes }}</div>
              }
              @if (sourceNote) { <div class="help mt-3">{{ sourceNote }}</div> }
            </div></div>

            @if (fg.funding_events?.length) {
              <div class="card"><div class="hd"><h3>Rondas de financiación</h3></div><div class="bd flush">
                <div class="table-wrap flush">
                  <table class="tbl static">
                    <thead><tr><th>Fecha</th><th>Tipo</th><th>Importe</th><th>Inversores</th></tr></thead>
                    <tbody>
                      @for (e of fg.funding_events!; track $index) {
                        <tr>
                          <td class="small">{{ e.date || '—' }}</td>
                          <td class="small">{{ e.type || '—' }}</td>
                          <td class="small">{{ e.amount ? (e.currency || '$') + e.amount : '—' }}</td>
                          <td class="small">{{ e.investors || '—' }}</td>
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
              </div></div>
            }

            @if (!company.enriched_at) {
              <div class="alert info">Sin datos financieros aún — pulsa "Enriquecer datos" (Apollo con API key; estimación IA/demo sin ella).</div>
            }
          }

          <!-- ============ CONTACTOS ============ -->
          @if (tab === 'contacts') {
            @if (fakeContacts) {
              <div class="alert error">
                <div><span class="alert-title">{{ fakeContacts }} de {{ contacts.length }} contactos son FICTICIOS.</span>
                  Los inventó el modo demo (falta APOLLO_API_KEY): el nombre y el correo tienen
                  pinta real pero <b>no existen</b>. Están marcados en rojo — no los llames ni les escribas.
                </div>
              </div>
            }
            <div class="card">
              <div class="hd">
                <h3>Contactos · decisores ({{ filteredContacts.length }}/{{ contacts.length }})</h3>
                <div class="spacer"></div>
                <input class="input sm maxw-sm" placeholder="Buscar por nombre, cargo, email…" [(ngModel)]="contactQuery" />
                <button class="btn sm ai" (click)="bringContacts()" [disabled]="bringing">
                  @if (bringing) { <span class="spinner"></span> Trayendo… }
                  @else { <app-icon name="zap" /> Traer contactos y correos }
                </button>
              </div>
              <div class="bd flush">
                <app-state-block [loading]="loadingContacts" [error]="null" [empty]="!contacts.length"
                  emptyTitle="Sin contactos aún"
                  emptyText='Pulsa "Traer contactos y correos": busca a los decisores de la empresa y revela sus correos verificados (Apollo). Empresas muy pequeñas pueden no estar en Apollo.'>
                  @if (!filteredContacts.length) {
                    <div class="empty-hint">Ningún contacto coincide con «{{ contactQuery }}».
                      <button class="linklike" (click)="contactQuery = ''">Limpiar búsqueda</button>
                    </div>
                  } @else {
                  <div class="table-wrap flush">
                    <table class="tbl static">
                      <thead><tr><th>Nombre</th><th>Cargo</th><th>Email</th><th>Teléfono</th><th>LinkedIn</th><th>Fuente</th><th class="actions"></th></tr></thead>
                      <tbody>
                        @for (c of filteredContacts; track $index) {
                          <tr [class.fake]="isFake(c.source)">
                            <td class="cell-name">{{ c.name }}
                              @if (isSurnameLocked(c)) {
                                <span class="cell-sub" title="Apollo oculta el apellido hasta revelar el contacto («correo»). El nombre se completa solo al revelarlo.">· apellido al revelar</span>
                              }
                              @if (c.seniority) { <span class="cell-sub">· {{ c.seniority }}</span> }
                              @if (c.headline) { <div class="cell-sub">{{ c.headline }}</div> }
                            </td>
                            <td class="small">{{ c.title || '—' }}</td>
                            <td class="small mono">
                              <span [class.fake-mail]="isFake(c.source) && !!c.email">{{ c.email || '—' }}</span>
                            </td>
                            <td class="small mono">
                              @if (c.phone) { {{ c.phone }} }
                              @else if (c.company_phone) { {{ c.company_phone }} <span class="muted small" title="Central telefónica de la empresa (SuperCías): llame y pregunte por esta persona. No es su línea directa.">central</span> }
                              @else { — }
                            </td>
                            <td>@if (c.linkedin_url) { <a [href]="c.linkedin_url" target="_blank" class="link mono small">perfil ↗</a> } @else { — }</td>
                            <td>
                              <span class="badge {{ srcCls(c.source) }}" [title]="srcTitle(c.source)">{{ srcLabel(c.source) }}</span>
                            </td>
                            <td class="actions">
                              @if (!c.email && c.person_id) {
                                <button class="linklike small" (click)="enrichContact(c)" [disabled]="enrichingPerson === c.person_id">
                                  @if (enrichingPerson === c.person_id) { <span class="spinner xs"></span> } @else { <app-icon name="zap" [size]="13" /> correo }
                                </button>
                              } @else if (c.lead_id) {
                                <a class="btn sm" routerLink="/leads">Lead</a>
                              }
                            </td>
                          </tr>
                        }
                      </tbody>
                    </table>
                  </div>
                  }
                </app-state-block>
              </div>
            </div>
            @if (siteEmails.length) {
              <div class="card">
                <div class="hd"><h3>Correos publicados en su web</h3></div>
                <div class="bd">
                  <div class="stack xs">
                    @for (e of siteEmails; track e.email) {
                      <div class="row sm baseline small">
                        <a class="link mono break" [href]="'mailto:' + e.email">{{ e.email }}</a>
                        <a class="muted small" [href]="e.source_url" target="_blank" title="Página donde aparece publicado">fuente ↗</a>
                      </div>
                    }
                  </div>
                  <div class="help mt-3">Buzones que la propia empresa publica (contacto/ventas): son de la empresa, no de una persona.</div>
                </div>
              </div>
            }
            <div class="help">Los decisores salen del roster de empleados; "correo" revela el email verificado de uno (Apollo, ~1 crédito). El teléfono marcado como "central" es el de la empresa según SuperCías.</div>
          }

          <!-- ============ EVIDENCIA DEL SCRAPING ============ -->
          @if (tab === 'evidence') {
            <div class="card">
              <div class="hd">
                <h3>Evidencia del scraping</h3><div class="spacer"></div>
                <button class="btn sm ai" (click)="investigate()" [disabled]="investigating">
                  @if (investigating) { <span class="spinner"></span> Investigando… }
                  @else { <app-icon [name]="company.evidence_collected_at ? 'refresh' : 'search'" /> {{ company.evidence_collected_at ? 'Volver a investigar' : 'Investigar con scraping' }} }
                </button>
              </div>
              <div class="bd">
                @if (company.evidence_collected_at) {
                  <div class="muted small mb-4">
                    {{ company.research_evidence.length }} fuentes leídas · {{ date(company.evidence_collected_at) }}.
                    El agente analizó estas páginas para la <b>investigación IA</b> (pestaña Resumen) y las <b>señales de compra</b> (pestaña Brief).
                  </div>

                  @if (siteEvidence().length) {
                    <div class="section-title">Sitio de la empresa ({{ siteEvidence().length }})</div>
                    @for (e of siteEvidence(); track e.url) {
                      <div class="ev">
                        <a [href]="e.url" target="_blank" class="ev-t">{{ e.title || e.url }} ↗</a>
                        <div class="ev-u mono">{{ evidenceHost(e.url) }}</div>
                        @if (e.snippet) { <div class="ev-s">{{ e.snippet }}…</div> }
                      </div>
                    }
                  }

                  @if (webEvidence().length) {
                    <div class="section-title">Resultados web públicos ({{ webEvidence().length }})</div>
                    @for (e of webEvidence(); track e.url) {
                      <div class="ev">
                        <a [href]="e.url" target="_blank" class="ev-t">{{ e.title || e.url }} ↗</a>
                        <div class="ev-u mono">{{ evidenceHost(e.url) }}</div>
                        @if (e.snippet) { <div class="ev-s">{{ e.snippet }}…</div> }
                      </div>
                    }
                  }
                } @else {
                  <div class="empty-hint">
                    Aún sin evidencia. Pulsa <b>"Investigar con scraping"</b>: el agente lee la web de
                    la empresa (portada + páginas de nosotros/servicios/clientes) y busca en
                    fuentes públicas señales de contratación, expansión y transformación —
                    alimentando la investigación IA y las señales de compra con datos reales.
                    <div class="help mt-2">Respeta los ToS: solo la web propia de la empresa y resultados que un buscador ya lista (sin LinkedIn ni redes sociales).</div>
                  </div>
                }
              </div>
            </div>
          }
          </div>
        }
      </app-state-block>
    </div>
  `,
})
export class CompanyDetailPage implements OnInit {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);

  company: TargetCompany | null = null;
  people: CompanyPerson[] = [];
  contacts: CompanyContact[] = [];

  tab: Tab = 'brief';
  stageLabel = stageLabel;
  stageBadge = stageBadge;
  peopleQuery = '';
  contactQuery = '';

  loading = true;
  loadError: string | null = null;
  loadingPeople = false;
  loadingContacts = false;
  enriching = false;
  briefing = false;
  outreaching = false;
  detectingSignals = false;
  investigating = false;
  consolidating = false;
  marking = false;
  copied: string | null = null;
  date = fmtDate;

  /** Canal + nota con los que se registra el "ya la contacté". */
  contactChannel = 'email';
  contactNote = '';
  channels = [
    { value: 'email', label: 'Email' },
    { value: 'linkedin', label: 'LinkedIn' },
    { value: 'whatsapp', label: 'WhatsApp' },
    { value: 'llamada', label: 'Llamada' },
    { value: 'reunion', label: 'Reunión' },
    { value: 'otro', label: 'Otro' },
  ];

  ngOnInit(): void {
    const id = this.route.snapshot.paramMap.get('id');
    const t = this.route.snapshot.queryParamMap.get('tab') as Tab | null;
    if (t && ['brief', 'outreach', 'overview', 'people', 'decisores', 'finance', 'contacts', 'evidence', 'seguimiento'].includes(t)) {
      this.tab = t;
    }
    if (!id) {
      this.loading = false;
      return;
    }
    this.api.getCompany(id).subscribe({
      next: (c) => {
        this.company = c;
        this.loading = false;
        this.loadPeople();
        this.loadContacts();
      },
      error: (e) => {
        this.loadError = apiError(e);
        this.loading = false;
      },
    });
  }

  /**
   * "Ya la contacté" / deshacer. Marcar saca la cuenta de la rotación de
   * prospección (Prioridades, preparación semanal y pipeline dejan de verla);
   * deshacer la devuelve. La respuesta trae la empresa ya actualizada, así que
   * no hace falta recargar la ficha.
   */
  /** El panel de seguimiento cambió la etapa: refleja el cambio en la cabecera. */
  onStageChange(card: AccountCard): void {
    // Llegar a Contacto o más allá también marca "ya la contacté" en el API.
    if (this.company)
      this.company = {
        ...this.company,
        sales_stage: card.sales_stage,
        stage_changed_at: card.stage_changed_at,
        lost_reason: card.lost_reason,
        contacted_at: card.contacted_at,
      };
  }

  /** Panel de seguimiento abierto: se refresca cuando el "ya la contacté" mueve la etapa. */
  @ViewChild(AccountSalesPanel) private salesPanel?: AccountSalesPanel;

  markingClient = false;

  /** Cliente actual: sale de toda búsqueda de prospectos (sus proyectos siguen aquí). */
  setClient(client: boolean): void {
    if (!this.company || this.markingClient) return;
    this.markingClient = true;
    const company = this.company;
    const req: Observable<{ client_since: string | null } | void> = client
      ? this.api.markClient(company.id)
      : this.api.unmarkClient(company.id);
    req.subscribe({
      next: (r) => {
        this.markingClient = false;
        const since = client ? (r && r.client_since) || new Date().toISOString() : null;
        this.company = { ...company, client_since: since, is_client: client };
        this.toast.success(
          client ? `"${company.name}" es cliente: ya no saldrá en las búsquedas de prospectos` : `"${company.name}" vuelve a ser prospecto`,
        );
        this.live.refresh(true);
      },
      error: (e: unknown) => {
        this.markingClient = false;
        this.toast.error(`No se pudo ${client ? 'marcar como cliente' : 'quitar de clientes'}: ${apiError(e)}`);
      },
    });
  }

  setContacted(contacted: boolean): void {
    if (!this.company || this.marking) return;
    this.marking = true;
    const id = this.company.id;
    // Sin "Deshacer": marcar mueve la cuenta a Contacto (con historial) y
    // desmarcar no la devuelve ni recupera fecha, canal y nota del contacto.
    const req = contacted
      ? this.api.markContacted(id, { channel: this.contactChannel, note: this.contactNote.trim() })
      : this.api.unmarkContacted(id);
    req.subscribe({
      next: (r) => {
        this.marking = false;
        this.toast.success(
          contacted ? 'Marcada como contactada · sale de Prioridades y del pipeline' : 'Vuelve a pendientes: de nuevo en Prioridades',
        );
        if (r.companies.length) this.company = r.companies[0];
        if (!contacted) this.contactNote = '';
        this.live.refresh(true);
        this.salesPanel?.load(true);
      },
      error: (e) => {
        this.marking = false;
        this.toast.error(`No se pudo ${contacted ? 'marcar como contactada' : 'devolver a pendientes'}: ${apiError(e)}`);
      },
    });
  }

  get contactedTitle(): string {
    const c = this.company;
    if (!c?.contacted_at) return '';
    const channel = c.contact_channel ? ` · ${this.channelLabel(c.contact_channel)}` : '';
    const note = c.contact_note ? ` · ${c.contact_note}` : '';
    return `Fuera de la rotación de prospección desde ${fmtDate(c.contacted_at)}${channel}${note}`;
  }

  channelLabel(value: string): string {
    return this.channels.find((c) => c.value === value)?.label || value;
  }

  get fg(): Firmographics {
    return this.company?.firmographics || {};
  }
  get initial(): string {
    return (this.company?.name || '?').charAt(0).toUpperCase();
  }
  get logoUrl(): string | null {
    return this.fg.logo_url || null;
  }

  bringing = false;
  bringContacts(): void {
    if (!this.company || this.bringing) return;
    this.bringing = true;
    this.api.bringContacts(this.company.id).subscribe({
      next: (r) => {
        this.bringing = false;
        this.toast.success(r.message || `Contactos traídos · ${r.decision_makers} decisores`);
        this.loadContacts();
        this.loadPeople();
      },
      error: (e) => {
        this.bringing = false;
        this.toast.error(`No se pudieron traer los contactos: ${apiError(e)}`);
      },
    });
  }

  enrichContact(c: CompanyContact): void {
    if (!this.company || !c.person_id || this.enrichingPerson) return;
    this.enrichingPerson = c.person_id;
    this.api.enrichPerson(this.company.id, c.person_id).subscribe({
      next: () => {
        this.enrichingPerson = null;
        this.toast.success(`Contacto enriquecido: ${c.name}`);
        this.loadContacts();
      },
      error: (e) => {
        this.enrichingPerson = null;
        this.toast.error(`No se pudo enriquecer a ${c.name}: ${apiError(e)}`);
      },
    });
  }

  enrichingPerson: string | null = null;
  enrichPerson(p: CompanyPerson): void {
    if (!this.company || this.enrichingPerson) return;
    this.enrichingPerson = p.id;
    this.api.enrichPerson(this.company.id, p.id).subscribe({
      next: (updated) => {
        this.enrichingPerson = null;
        this.people = this.people.map((x) => (x.id === updated.id ? updated : x));
        if (updated.employment_history.length) this.expandedPeople.add(updated.id);
        this.toast.success(`Empleado enriquecido: ${updated.name}`);
      },
      error: (e) => {
        this.enrichingPerson = null;
        this.toast.error(`No se pudo enriquecer a ${p.name}: ${apiError(e)}`);
      },
    });
  }

  /** Sube cada vez que cambia la plantilla, para que el mapa de decisores se recalcule. */
  rosterVersion = 0;

  /** «Escribirle» desde el mapa: mensaje dirigido a esa persona y a su rol. */
  writeTo(ev: { personId: string; product: string }): void {
    this.tab = 'outreach';
    this.generateOutreach(ev.personId, ev.product);
  }

  qualityTone(v: string | undefined): string {
    return v === 'aprobado' ? 'green' : v === 'rechazado' ? 'red' : 'warn';
  }

  /** «Revelar contacto» desde el mapa: reutiliza el enriquecimiento por persona. */
  revealFromMap(personId: string): void {
    if (!this.company || this.enrichingPerson) return;
    this.enrichingPerson = personId;
    this.api.enrichPerson(this.company.id, personId).subscribe({
      next: (updated) => {
        this.enrichingPerson = null;
        this.people = this.people.map((x) => (x.id === updated.id ? updated : x));
        this.rosterVersion++;
        this.toast.success(updated.email ? `Contacto revelado: ${updated.name}` : `${updated.name}: el proveedor no tiene su correo`);
      },
      error: (e) => {
        this.enrichingPerson = null;
        this.toast.error(`No se pudo revelar el contacto: ${apiError(e)}`);
      },
    });
  }

  expandedPeople = new Set<string>();
  toggle(id: string): void {
    if (this.expandedPeople.has(id)) this.expandedPeople.delete(id);
    else this.expandedPeople.add(id);
  }
  isOpen(id: string): boolean {
    return this.expandedPeople.has(id);
  }
  fmtPeriod(h: { start: string | null; end: string | null; current: boolean }): string {
    const start = (h.start || '').slice(0, 4);
    const end = h.current ? 'actual' : (h.end || '').slice(0, 4);
    if (!start && !end) return '';
    return `(${start || '?'}–${end || '?'})`;
  }
  departmentList(): { name: string; count: number }[] {
    const d = this.fg.departments || {};
    return Object.entries(d)
      .map(([name, count]) => ({ name: name.replace(/_/g, ' '), count: count as number }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 10);
  }
  socialList(): { k: string; v: string }[] {
    const s = this.fg.social || {};
    return Object.entries(s)
      .filter(([, v]) => !!v)
      .map(([k, v]) => ({ k, v: v as string }));
  }

  get filteredPeople(): CompanyPerson[] {
    const q = norm(this.peopleQuery.trim());
    if (!q) return this.people;
    return this.people.filter((p) =>
      [p.name, p.title, p.department, p.location, p.email, p.seniority]
        .filter(Boolean)
        .some((v) => norm(v!).includes(q)),
    );
  }

  /** Same accent-insensitive contains-match as `filteredPeople`, over the fields
   *  a contact actually carries (no department/location on this shape). */
  get filteredContacts(): CompanyContact[] {
    const q = norm(this.contactQuery.trim());
    if (!q) return this.contacts;
    return this.contacts.filter((c) =>
      [c.name, c.title, c.email, c.phone, c.seniority, c.headline]
        .filter(Boolean)
        .some((v) => norm(v!).includes(q)),
    );
  }

  /** Buzones publicados en la web de la empresa (los trae "⚡ Traer contactos"). */
  get siteEmails(): { email: string; source_url: string }[] {
    return this.company?.firmographics?.site_emails || [];
  }

  /**
   * Rows the demo generator invented. Counted over the FULL list, not the
   * filtered one: the warning is about the data a vendor is looking at, and it
   * must not disappear just because a search happens to hide the fake rows.
   */
  get fakePeople(): number {
    return this.people.filter((p) => this.isFake(p.source)).length;
  }
  get fakeContacts(): number {
    return this.contacts.filter((c) => this.isFake(c.source)).length;
  }
  isFake(src: string | null): boolean {
    return src === 'mock';
  }

  /** Apollo's bulk search censors last names on locked rows, so a real
   * provider row with a single-word name isn't broken data — the surname
   * unlocks (for a credit) on reveal. Only flag apollo rows: mock names are
   * fully invented and pipeline mailboxes aren't people. */
  isSurnameLocked(row: { name: string; source: string | null }): boolean {
    return row.source === 'apollo' && !row.name.trim().includes(' ');
  }

  get rosterSource(): string | null {
    // Fabricated rows outrank everything else when picking the note: a mixed
    // roster that contains fakes is still a roster you can't trust blindly.
    if (this.fakePeople) return 'mock';
    return this.people.find((p) => p.source !== 'pipeline')?.source || null;
  }
  get rosterNote(): string {
    if (this.rosterSource === 'apollo') return 'Plantilla obtenida de Apollo.io.';
    if (this.rosterSource === 'mock') {
      return 'Plantilla de demostración: sin APOLLO_API_KEY las filas en rojo son personas inventadas — no las contactes. Las de otras fuentes (Pipeline, SuperCías, Web) sí son reales.';
    }
    return 'Plantilla combinada de varias fuentes — mira la columna "Fuente" de cada fila.';
  }
  get sourceNote(): string | null {
    const src = this.company?.enrichment_source;
    if (!src) return null;
    const when = this.company?.enriched_at
      ? new Date(this.company.enriched_at).toLocaleString()
      : '';
    const labels: Record<string, string> = {
      apollo: `Datos de Apollo.io · ${when}`,
      ai_estimate: `Estimación generada con IA a partir de fuentes web públicas (verifícala antes de usarla) · ${when}`,
      mock: `Datos de demostración generados localmente (configura APOLLO_API_KEY o un LLM real) · ${when}`,
    };
    return labels[src] || null;
  }

  loadPeople(): void {
    if (!this.company) return;
    this.loadingPeople = true;
    this.api.getCompanyPeople(this.company.id).subscribe({
      next: (r) => {
        this.people = r.items;
        this.loadingPeople = false;
        this.rosterVersion++;
      },
      error: (e) => {
        this.toast.error(`No se pudieron cargar los empleados: ${apiError(e)}`);
        this.loadingPeople = false;
      },
    });
  }

  loadContacts(): void {
    if (!this.company) return;
    this.loadingContacts = true;
    this.api.getCompanyContacts(this.company.id).subscribe({
      next: (r) => {
        this.contacts = r;
        this.loadingContacts = false;
      },
      error: (e) => {
        this.toast.error(`No se pudieron cargar los contactos: ${apiError(e)}`);
        this.loadingContacts = false;
      },
    });
  }

  enrich(): void {
    if (!this.company) return;
    this.enriching = true;
    this.api.enrichCompany(this.company.id).subscribe({
      next: (r) => {
        this.enriching = false;
        this.company = r.company;
        if (r.error) {
          this.toast.error(`No se pudo enriquecer: ${r.error}`);
        } else {
          const src: Record<string, string> = {
            apollo: 'Apollo.io',
            ai_estimate: 'estimación IA',
            mock: 'datos de demostración',
            web: 'web pública',
          };
          const via = (r.provider || '').split('+').map((p: string) => src[p] || p).join(' + ');
          this.toast.success(`Perfil actualizado (${via}) · ${r.people_count} empleados`);
        }
        this.loadPeople();
        this.loadContacts();
      },
      error: (e) => {
        this.enriching = false;
        this.toast.error(`No se pudo enriquecer: ${apiError(e)}`);
      },
    });
  }

  generateBrief(): void {
    if (!this.company) return;
    this.briefing = true;
    this.api.generateBrief(this.company.id).subscribe({
      next: (c) => {
        this.briefing = false;
        this.company = c;
        this.toast.success(c.account_band ? `Brief generado · banda ${c.account_band}` : 'Brief generado');
        this.live.refresh(true); // la banda cuenta en Prioridades (A+)
      },
      error: (e) => {
        this.briefing = false;
        this.toast.error(`No se pudo generar el brief: ${apiError(e)}`);
      },
    });
  }

  generateOutreach(personId?: string, product?: string): void {
    if (!this.company) return;
    this.outreaching = true;
    // «Regenerar» mantiene destinatario y producto; desde el mapa se eligen otros.
    const prev = this.company.outreach?.recipient;
    const target = personId ?? prev?.person_id ?? undefined;
    const prod = product ?? (personId ? undefined : prev?.product_key) ?? undefined;
    this.api.generateOutreach(this.company.id, target, prod).subscribe({
      next: (c) => {
        this.outreaching = false;
        this.company = c;
        const q = c.outreach?.quality;
        const who = c.outreach?.recipient?.name;
        this.toast.success(
          `Mensajes listos${who ? ' para ' + who : ''}` + (q ? ` · calidad ${q.score}/100 (${q.verdict})` : ''),
        );
        this.live.refresh(true);
      },
      error: (e) => {
        this.outreaching = false;
        this.toast.error(`No se pudieron generar los mensajes: ${apiError(e)}`);
      },
    });
  }

  detectSignals(): void {
    if (!this.company) return;
    this.detectingSignals = true;
    this.api.detectSignals(this.company.id).subscribe({
      next: (c) => {
        this.detectingSignals = false;
        this.company = c;
        const n = c.buy_signals?.length ?? 0;
        if (n) this.toast.success(`${n} ${n === 1 ? 'señal de compra detectada' : 'señales de compra detectadas'}`);
        else this.toast.info('Sin señales de compra por ahora');
        this.live.refresh(true); // las señales pueden subir la banda
      },
      error: (e) => {
        this.detectingSignals = false;
        this.toast.error(`No se pudieron detectar señales: ${apiError(e)}`);
      },
    });
  }

  /**
   * One action that consolidates ALL of a company's intelligence in a single
   * pass and persists it: the deep web investigation (only the first time, or
   * when deep=true) + the consultative brief. Re-running without deep just
   * refreshes the brief from stored intel — no new web search.
   */
  consolidate(deep = false): void {
    if (!this.company || this.consolidating) return;
    this.consolidating = true;
    this.api.consolidate(this.company.id, deep).subscribe({
      next: (c) => {
        this.consolidating = false;
        this.company = c;
        const sources = c.research_evidence.length;
        this.toast.success(`Información consolidada · ${sources} fuentes · brief consultivo listo`);
        this.live.refresh(true);
        this.loadPeople();
        this.loadContacts();
      },
      error: (e) => {
        this.consolidating = false;
        this.toast.error(`No se pudo consolidar la información: ${apiError(e)}`);
      },
    });
  }

  investigate(): void {
    if (!this.company || this.investigating) return;
    this.investigating = true;
    this.api.investigate(this.company.id).subscribe({
      next: (c) => {
        this.investigating = false;
        this.company = c;
        this.tab = 'evidence';
        this.toast.success(`Investigación completada · ${c.research_evidence.length} fuentes leídas`);
        this.live.refresh(true);
        this.loadPeople(); // surface any officials the scraping found
        this.loadContacts();
      },
      error: (e) => {
        this.investigating = false;
        this.toast.error(`No se pudo investigar: ${apiError(e)}`);
      },
    });
  }

  siteEvidence(): EvidenceSource[] {
    return (this.company?.research_evidence || []).filter((e) => e.source === 'site');
  }
  webEvidence(): EvidenceSource[] {
    return (this.company?.research_evidence || []).filter((e) => e.source !== 'site');
  }
  evidenceHost(url: string): string {
    try {
      return new URL(url).hostname.replace(/^www\./, '');
    } catch {
      return url;
    }
  }

  strengthCls(strength: string): string {
    const m: Record<string, string> = { alta: 'red', media: 'amber', baja: 'gray' };
    return m[strength] || 'gray';
  }
  signalLabel(category: string): string {
    const m: Record<string, string> = {
      contratacion: 'Contratación',
      expansion: 'Expansión',
      transformacion: 'Transformación',
      crecimiento: 'Crecimiento',
      problema: 'Problema',
    };
    return m[category] || category;
  }

  emailText(): string {
    const o = this.company?.outreach;
    return `Asunto: ${o?.email_subject || ''}\n\n${o?.email_body || ''}`;
  }

  copy(text: string, key: string): void {
    if (!navigator.clipboard) {
      this.toast.error('No se pudo copiar: el navegador no da acceso al portapapeles');
      return;
    }
    navigator.clipboard.writeText(text).then(
      () => {
        this.copied = key;
        setTimeout(() => (this.copied = this.copied === key ? null : this.copied), 1600);
      },
      () => this.toast.error('No se pudo copiar: el navegador bloqueó el portapapeles'),
    );
  }

  /** Color de banda: una sola definición para toda la app (core/tones.ts). */
  avatar = avatarClass;
  bandCls(band: string | null): string {
    return bandClass(band);
  }
  bandBadge(band: string | null): string {
    return bandClass(band);
  }
  breakdownRows(): { label: string; value: number; max: number }[] {
    const b = this.company?.account_breakdown || {};
    return [
      { label: 'Perfil ICP / industria', value: b['perfil_icp'] || 0, max: 40 },
      { label: 'Tamaño', value: b['tamano'] || 0, max: 20 },
      { label: 'Señales de compra (parcial)', value: b['senales'] || 0, max: 30 },
      { label: 'Tecnología (Genesys)', value: b['tecnologia'] || 0, max: 10 },
    ];
  }

  techCls(cat: string): string {
    const m: Record<string, string> = { competitor: 'red', target: 'blue', none: 'gray', error: 'gray' };
    return m[cat] || 'gray';
  }
  techLabel(cat: string): string {
    const m: Record<string, string> = {
      competitor: 'Competencia · desplazar',
      target: 'Genesys',
      none: 'Sin CCaaS',
      error: 'No accesible',
    };
    return m[cat] || '—';
  }
  statusCls(st: string): string {
    const m: Record<string, string> = { qualified: 'green', review: 'amber', disqualified: 'gray' };
    return m[st] || 'gray';
  }
  statusLabel(st: string): string {
    const m: Record<string, string> = { qualified: 'Calificada', review: 'Revisar', disqualified: 'Descartada' };
    return m[st] || st;
  }
  fitCls(fit: number | null): string {
    if (fit === null) return 'gray';
    return fit >= 70 ? 'green' : fit >= 40 ? 'amber' : 'gray';
  }
  /**
   * Provenance styling, ordered by how much a vendor can trust the row:
   * `supercias` (official registry) is the ground truth, `mock` is fabricated.
   * `mock` is deliberately RED — the same colour as an error — because a
   * neutral grey "Demo" chip reads as a harmless tag and vendors were calling
   * invented people. Accepts null: legacy contacts carry no recorded origin.
   */
  srcCls(src: string | null): string {
    const m: Record<string, string> = {
      supercias: 'green',
      apollo: 'blue',
      linkedin: 'blue',
      pipeline: 'green',
      web: 'amber',
      mock: 'red',
    };
    return m[src || ''] || 'gray';
  }
  srcLabel(src: string | null): string {
    const m: Record<string, string> = {
      supercias: 'SuperCías · oficial',
      apollo: 'Apollo',
      linkedin: 'LinkedIn',
      pipeline: 'Pipeline',
      web: 'Web (scraping)',
      mock: 'FICTICIO · no llamar',
    };
    return m[src || ''] || src || '—';
  }
  /** Spelled out on hover — the badge has to stay short enough for a table cell. */
  srcTitle(src: string | null): string {
    const m: Record<string, string> = {
      supercias:
        'Representante legal inscrito en el registro oficial de la Superintendencia de Compañías. Es el dato más fiable que tenemos.',
      apollo: 'Persona real, obtenida de Apollo.io.',
      linkedin: 'Persona real, obtenida de la página de LinkedIn de la empresa (vía Apify). Sin correo ni teléfono.',
      pipeline: 'Persona real, importada por el pipeline de leads.',
      web: 'Extraído de la web pública de la empresa — verifícalo antes de usarlo.',
      mock:
        'Persona INVENTADA por el generador de demostración (falta APOLLO_API_KEY). ' +
        'El nombre y el correo están fabricados para que parezcan reales, pero no existen: ' +
        'no llames, no escribas y no lo pases a un AE.',
    };
    return m[src || ''] || 'Origen sin registrar — verifícalo antes de usarlo.';
  }
}
