import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import {
  CompanyContact,
  CompanyPerson,
  EvidenceSource,
  Firmographics,
  TargetCompany,
} from '../core/models';
import { apiError, fmtDate } from '../core/util';
import { StateBlock } from '../shared/state-block';

type Tab = 'brief' | 'outreach' | 'overview' | 'people' | 'finance' | 'contacts' | 'evidence';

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
  imports: [FormsModule, RouterLink, StateBlock],
  styles: [
    `
      .co-head { display: flex; align-items: flex-start; gap: 16px; }
      .co-logo {
        width: 56px; height: 56px; border-radius: 12px; flex-shrink: 0;
        display: flex; align-items: center; justify-content: center;
        font-size: 24px; font-weight: 700; color: #fff;
        background: linear-gradient(135deg, var(--primary, #4f46e5), #7c3aed);
      }
      .co-logo img { width: 100%; height: 100%; border-radius: 12px; object-fit: contain; background: #fff; }
      .tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--border, #e5e7eb); margin: 18px 0 16px; }
      .tab {
        border: none; background: none; cursor: pointer; padding: 9px 14px;
        font-size: 13.5px; font-weight: 600; color: var(--muted, #64748b);
        border-bottom: 2px solid transparent; margin-bottom: -1px;
      }
      .tab.on { color: var(--primary, #4f46e5); border-bottom-color: var(--primary, #4f46e5); }
      .tab .n { font-weight: 500; opacity: 0.75; margin-left: 4px; }
      .facts { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 10px 18px; }
      .fact .k { font-size: 11.5px; color: var(--muted, #64748b); font-weight: 600; text-transform: uppercase; letter-spacing: 0.03em; }
      .fact .v { font-size: 13.5px; margin-top: 2px; word-break: break-word; }
      .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; }
      .src-note { font-size: 12px; color: var(--muted, #64748b); margin-top: 10px; }
      .band { font-size: 34px; font-weight: 800; line-height: 1; padding: 14px 18px; border-radius: 12px; display: inline-block; min-width: 76px; }
      .band.aplus { color: var(--pos, #16a34a); background: var(--pos-bg, #dcfce7); }
      .band.a { color: var(--primary, #4f46e5); background: var(--primary-soft, #eef2ff); }
      .band.b { color: var(--warm, #b45309); background: var(--warm-bg, #fef3c7); }
      .band.c { color: var(--muted, #64748b); background: var(--surface-2, #f1f5f9); }
      .bar { height: 6px; background: var(--surface-2, #e5e7eb); border-radius: 999px; overflow: hidden; }
      .bar-fill { height: 100%; background: var(--primary, #4f46e5); border-radius: 999px; }
      .msg { border: 1px solid var(--border, #e5e7eb); border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
      .msg-h { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
      .msg-h .spacer { flex: 1; }
      .msg-body { white-space: pre-wrap; font-size: 13.5px; line-height: 1.5; }
      .linklike { display: inline-block; margin-top: 3px; background: none; border: none; padding: 0; cursor: pointer; color: var(--primary, #4f46e5); font-size: 11.5px; }
      .ev { border-left: 2px solid var(--border, #e5e7eb); padding: 2px 0 10px 12px; margin-bottom: 10px; }
      .ev-t { font-size: 13.5px; font-weight: 600; color: var(--primary, #4f46e5); text-decoration: none; word-break: break-word; }
      .ev-u { font-size: 11.5px; color: var(--muted, #64748b); margin-top: 1px; }
      .ev-s { font-size: 12.5px; color: var(--text, #334155); margin-top: 4px; line-height: 1.45; }
      /* Fictitious rows must read as "do not touch" BEFORE the vendor parses
         the source column: red tint + a red rail on the name cell. The :hover
         override is needed because .tbl's global hover would wash the tint out. */
      table.tbl tbody tr.fake td,
      table.tbl tbody tr.fake:hover td { background: var(--neg-bg, #fef2f2); }
      table.tbl tbody tr.fake td.cell-name { box-shadow: inset 3px 0 0 var(--neg, #dc2626); }
      /* A struck-through address says "this mailbox does not exist" without words. */
      .fake-mail { text-decoration: line-through; opacity: 0.7; }
      .fake-warn {
        display: flex; align-items: flex-start; gap: 8px;
        margin-bottom: 12px; padding: 10px 14px; border-radius: 10px;
        color: var(--neg, #dc2626); background: var(--neg-bg, #fef2f2);
        border: 1px solid #fecaca; font-size: 12.5px; line-height: 1.45;
      }
      .no-match { padding: 28px 18px; text-align: center; color: var(--muted, #64748b); font-size: 13px; }
      .done-box { border-radius: 10px; padding: 12px 14px; font-size: 13.5px; color: var(--pos, #16a34a); background: var(--pos-bg, #dcfce7); border: 1px solid #bbf7d0; }
      .done-box .small { color: var(--text, #334155); }
      .toolbar { display: flex; gap: 10px; align-items: center; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <a routerLink="/companies" class="muted small">← Empresas calificadas</a>
        @if (company) {
          <div class="co-head" style="margin-top:8px">
            <div class="co-logo">
              @if (logoUrl) { <img [src]="logoUrl" alt="" /> } @else { {{ initial }} }
            </div>
            <div>
              <h1 style="margin-bottom:2px">{{ company.name }}</h1>
              @if (fg.razon_social && fg.razon_social !== company.name) {
                <div class="muted small" style="margin-bottom:2px">Razón social: {{ fg.razon_social }}</div>
              }
              <a class="muted small mono" [href]="'https://' + company.domain" target="_blank">{{ company.domain }} ↗</a>
              <div class="chips" style="margin-top:8px">
                <span class="badge {{ bandBadge(company.account_band) }}">Cuenta {{ company.account_band || '—' }}</span>
                <span class="badge {{ techCls(company.tech_category) }}">{{ techLabel(company.tech_category) }}</span>
                <span class="badge {{ statusCls(company.status) }}">{{ statusLabel(company.status) }}</span>
                @if (company.contacted_at) {
                  <span class="badge green" [title]="contactedTitle">✓ Contactada {{ date(company.contacted_at) }}</span>
                }
                @if (company.industry) { <span class="badge gray">{{ company.industry }}</span> }
                @if (fg.location) { <span class="badge gray">📍 {{ fg.location }}</span> }
              </div>
            </div>
          </div>
        }
      </div>
      <div class="spacer"></div>
      <button class="btn primary" (click)="consolidate(false)" [disabled]="consolidating || investigating || !company"
        title="Investiga la web (solo la 1ª vez) y genera el brief consultivo — toda la información en un solo paso, guardada en la base">
        @if (consolidating) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Consolidando… }
        @else { 🧩 Consolidar info }
      </button>
      <button class="btn" (click)="consolidate(true)" [disabled]="consolidating || investigating || !company"
        title="Repite la búsqueda profunda en la web y reconsolida (más lento — solo si quieres datos frescos)">
        ↻ Búsqueda profunda
      </button>
      <button class="btn" (click)="enrich()" [disabled]="enriching || !company"
        title="Apollo: refresca firmográficos + roster de empleados (usa créditos)">
        @if (enriching) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Enriqueciendo… }
        @else { ⚡ Enriquecer datos }
      </button>
      @if (company?.contacted_at) {
        <button class="btn" (click)="setContacted(false)" [disabled]="marking"
          title="Devuelve la cuenta a la rotación: vuelve a Prioridades y al pipeline">
          ↩ Volver a pendientes
        </button>
      } @else {
        <button class="btn" (click)="setContacted(true)" [disabled]="marking || !company"
          title="Sácala de la rotación: no volverá a aparecer en Prioridades, ni la preparará ni la retrabajará el pipeline">
          @if (marking) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Marcando… }
          @else { ✓ Ya la contacté }
        </button>
      }
    </div>

    <div class="page">
      @if (notice) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--pos); background:var(--pos-bg); border:1px solid #bbf7d0">✓ {{ notice }}</div>
      }
      @if (error) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--neg); background:var(--neg-bg); border:1px solid #fecaca">⚠️ {{ error }}</div>
      }

      <app-state-block [loading]="loading" [error]="loadError" [empty]="!loading && !company"
        emptyTitle="Empresa no encontrada" emptyText="Vuelve a la lista e inténtalo de nuevo.">
        @if (company) {
          <div class="tabs">
            <button class="tab" [class.on]="tab === 'brief'" (click)="tab = 'brief'">
              Brief de venta
              @if (company.account_band) { <span class="badge {{ bandBadge(company.account_band) }}" style="margin-left:4px">{{ company.account_band }}</span> }
            </button>
            <button class="tab" [class.on]="tab === 'outreach'" (click)="tab = 'outreach'">
              Primer contacto
              @if (company.outreach_generated_at) { <span class="badge green" style="margin-left:4px">✓</span> }
            </button>
            <button class="tab" [class.on]="tab === 'overview'" (click)="tab = 'overview'">Resumen</button>
            <button class="tab" [class.on]="tab === 'people'" (click)="tab = 'people'">
              Empleados <span class="n">{{ people.length || company.people_count }}</span>
            </button>
            <button class="tab" [class.on]="tab === 'finance'" (click)="tab = 'finance'">Finanzas</button>
            <button class="tab" [class.on]="tab === 'contacts'" (click)="tab = 'contacts'">
              Contactos <span class="n">{{ contacts.length || company.contact_count }}</span>
            </button>
            <button class="tab" [class.on]="tab === 'evidence'" (click)="tab = 'evidence'">
              Evidencia
              @if (company.research_evidence.length) { <span class="n">{{ company.research_evidence.length }}</span> }
            </button>
          </div>

          <!-- ============ BRIEF DE VENTA ============ -->
          @if (tab === 'brief') {
            <div class="grid" style="grid-template-columns: 300px 1fr; align-items:start">
              <div class="card">
                <div class="hd"><h3>Probabilidad de compra</h3></div>
                <div class="bd" style="text-align:center">
                  <div class="band {{ bandCls(company.account_band) }}">{{ company.account_band || '—' }}</div>
                  <div class="muted small" style="margin-top:6px">{{ company.account_score ?? '—' }}/100</div>
                  <div style="margin-top:16px; text-align:left">
                    @for (b of breakdownRows(); track b.label) {
                      <div style="margin-bottom:9px">
                        <div class="small" style="display:flex; justify-content:space-between">
                          <span>{{ b.label }}</span><span class="muted">{{ b.value }}/{{ b.max }}</span>
                        </div>
                        <div class="bar"><div class="bar-fill" [style.width.%]="b.max ? (b.value / b.max) * 100 : 0"></div></div>
                      </div>
                    }
                  </div>
                  @if (company.signals_checked_at) {
                    <div class="src-note">Señales de compra reales (Fase 4) — el componente "señales" usa evidencia web.</div>
                  } @else {
                    <div class="src-note">Las "señales de compra" son un proxy — pulsa "🔎 Detectar señales" abajo para usar datos reales.</div>
                  }
                </div>
              </div>

              <div class="card">
                <div class="hd" style="display:flex; align-items:center; gap:10px">
                  <h3>Hipótesis consultiva</h3><div class="spacer"></div>
                  <button class="btn sm primary" (click)="generateBrief()" [disabled]="briefing">
                    @if (briefing) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Generando… }
                    @else { {{ company.brief_generated_at ? '↻ Regenerar' : '✨ Generar hipótesis' }} }
                  </button>
                </div>
                <div class="bd">
                  @if (company.brief_generated_at) {
                    <div class="section-title">Dolor probable</div>
                    <div class="bubble">{{ company.pain_hypothesis }}</div>
                    <div class="section-title">Hipótesis de valor (Genesys)</div>
                    <div class="bubble">{{ company.value_hypothesis }}</div>
                    <div class="section-title">Preguntas de discovery</div>
                    <ol style="padding-left:18px; margin:6px 0 0">
                      @for (q of company.discovery_questions; track $index) { <li style="margin-bottom:6px">{{ q }}</li> }
                    </ol>
                  } @else {
                    <div class="muted small">Aún sin hipótesis. Pulsa "✨ Generar hipótesis" para tener dolor probable, propuesta de valor y 3 preguntas listas para abrir la conversación consultiva.</div>
                  }
                </div>
              </div>
            </div>

            <div class="card" style="margin-top:14px">
              <div class="hd" style="display:flex; align-items:center; gap:10px">
                <h3>Señales de compra</h3><div class="spacer"></div>
                <button class="btn sm" (click)="detectSignals()" [disabled]="detectingSignals">
                  @if (detectingSignals) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Detectando… }
                  @else { {{ company.signals_checked_at ? '↻ Actualizar señales' : '🔎 Detectar señales' }} }
                </button>
              </div>
              <div class="bd">
                @if (company.signals_checked_at) {
                  @if (company.signals_summary) { <div class="muted small" style="margin-bottom:10px">{{ company.signals_summary }}</div> }
                  @if (company.buy_signals.length) {
                    @for (s of company.buy_signals; track $index) {
                      <div style="display:flex; gap:8px; align-items:flex-start; margin-bottom:8px">
                        <span class="badge {{ strengthCls(s.strength) }}" style="flex-shrink:0">{{ signalLabel(s.category) }} · {{ s.strength }}</span>
                        <div class="small" style="flex:1">{{ s.description }}
                          @if (s.source) { · <a [href]="s.source" target="_blank" class="mono small">fuente ↗</a> }
                        </div>
                      </div>
                    }
                  } @else {
                    <div class="muted small">No se detectaron señales recientes en la web pública.</div>
                  }
                } @else {
                  <div class="muted small">Sin analizar. Detecta contrataciones de CX, expansión, transformación digital, crecimiento o problemas de servicio — alimenta con datos reales los 30 puntos de "señales" del score.</div>
                }
              </div>
            </div>
          }

          <!-- ============ PRIMER CONTACTO ============ -->
          @if (tab === 'outreach') {
            <div class="card">
              <div class="hd" style="display:flex; align-items:center; gap:10px">
                <h3>Primer contacto</h3><div class="spacer"></div>
                <button class="btn sm primary" (click)="generateOutreach()" [disabled]="outreaching">
                  @if (outreaching) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Generando… }
                  @else { {{ company.outreach_generated_at ? '↻ Regenerar' : '✨ Generar mensajes' }} }
                </button>
              </div>
              <div class="bd">
                @if (company.outreach_generated_at && company.outreach['email_body']) {
                  <div class="msg">
                    <div class="msg-h"><b>📧 Email inicial</b><span class="spacer"></span>
                      <button class="btn sm" (click)="copy(emailText(), 'email')">{{ copied === 'email' ? '✓ Copiado' : 'Copiar' }}</button>
                    </div>
                    <div class="muted small" style="margin-bottom:4px">Asunto: <b>{{ company.outreach['email_subject'] }}</b></div>
                    <div class="msg-body">{{ company.outreach['email_body'] }}</div>
                  </div>
                  <div class="msg">
                    <div class="msg-h"><b>💼 Mensaje de LinkedIn</b><span class="spacer"></span>
                      <button class="btn sm" (click)="copy(company.outreach['linkedin'], 'linkedin')">{{ copied === 'linkedin' ? '✓ Copiado' : 'Copiar' }}</button>
                    </div>
                    <div class="msg-body">{{ company.outreach['linkedin'] }}</div>
                  </div>
                  <div class="msg">
                    <div class="msg-h"><b>📞 Guion de llamada</b><span class="spacer"></span>
                      <button class="btn sm" (click)="copy(company.outreach['call_script'], 'call')">{{ copied === 'call' ? '✓ Copiado' : 'Copiar' }}</button>
                    </div>
                    <div class="msg-body">{{ company.outreach['call_script'] }}</div>
                  </div>
                  <div class="src-note">Borradores generados con IA a partir del brief — revísalos y ajústalos antes de enviar.</div>
                } @else {
                  <div class="muted small">Aún sin mensajes. Pulsa "✨ Generar mensajes" para tener el email, el mensaje de LinkedIn y el guion de llamada — personalizados por industria y listos para copiar. (Si no hay brief, se genera primero.)</div>
                }
              </div>
            </div>

            <!-- Cerrar el ciclo: lo que se acaba de enviar se registra aquí, y
                 la cuenta sale de la rotación de prospección. -->
            <div class="card" style="margin-top:14px">
              <div class="hd"><h3>¿Ya la contactaste?</h3></div>
              <div class="bd">
                @if (company.contacted_at) {
                  <div class="done-box">
                    <div><b>✓ Contactada el {{ date(company.contacted_at) }}</b>
                      @if (company.contact_channel) { · por {{ channelLabel(company.contact_channel) }} }
                    </div>
                    @if (company.contact_note) { <div class="small" style="margin-top:4px">{{ company.contact_note }}</div> }
                    <div class="small" style="margin-top:6px">
                      Está fuera de la rotación: no aparece en Prioridades, no se prepara sola y el pipeline no vuelve a trabajarla.
                    </div>
                    <button class="btn sm" style="margin-top:10px" (click)="setContacted(false)" [disabled]="marking">
                      ↩ Volver a pendientes
                    </button>
                  </div>
                } @else {
                  <div class="muted small" style="margin-bottom:10px">
                    Regístralo y esta empresa deja de contarse como pendiente: sale de Prioridades, de la preparación automática y del pipeline de descubrimiento.
                  </div>
                  <div class="toolbar" style="gap:8px; align-items:center; flex-wrap:wrap">
                    <select class="input" style="max-width:170px" [(ngModel)]="contactChannel">
                      @for (ch of channels; track ch.value) { <option [value]="ch.value">{{ ch.label }}</option> }
                    </select>
                    <input class="input" style="flex:1; min-width:220px" placeholder="Nota (opcional): con quién hablaste, qué acordaron…" [(ngModel)]="contactNote" />
                    <button class="btn primary" (click)="setContacted(true)" [disabled]="marking">
                      @if (marking) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Marcando… }
                      @else { ✓ Ya la contacté }
                    </button>
                  </div>
                }
              </div>
            </div>
          }

          <!-- ============ RESUMEN ============ -->
          @if (tab === 'overview') {
            <div class="grid" style="grid-template-columns: 1fr 360px; align-items: start">
              <div style="display:flex; flex-direction:column; gap:14px">
                <div class="card"><div class="hd"><h3>Descripción</h3></div><div class="bd">
                  <div>{{ fg.description || company.research_summary || 'Sin descripción aún — pulsa "Enriquecer datos".' }}</div>
                  @if (fg.keywords?.length) {
                    <div class="chips" style="margin-top:10px">
                      @for (k of fg.keywords!.slice(0, 12); track k) { <span class="badge gray">{{ k }}</span> }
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
                      <a [href]="fg.website_url || 'https://' + company.domain" target="_blank" class="mono small">{{ company.domain }} ↗</a>
                    </div></div>
                    <div class="fact"><div class="k">LinkedIn</div><div class="v">
                      @if (fg.linkedin_url) { <a [href]="fg.linkedin_url" target="_blank" class="mono small">perfil ↗</a> } @else { — }
                    </div></div>
                  </div>
                  @if (sourceNote) { <div class="src-note">{{ sourceNote }}</div> }
                </div></div>

                <div class="card"><div class="hd"><h3>Tecnología y equipos</h3></div><div class="bd">
                  <div class="small"><b>CCaaS:</b> {{ company.tech_verdict || '—' }}</div>
                  @if (company.technologies.length) {
                    <div class="chips" style="margin-top:6px">
                      @for (t of company.technologies; track t) { <span class="badge {{ techCls(company.tech_category) }}">{{ t }}</span> }
                    </div>
                  }
                  @if (fg.technologies?.length) {
                    <div class="section-title" style="margin-top:12px">Stack tecnológico ({{ fg.technologies!.length }})</div>
                    <div class="chips">
                      @for (t of fg.technologies!.slice(0, 40); track t.name) { <span class="badge gray" [title]="t.category || ''">{{ t.name }}</span> }
                    </div>
                  }
                  @if (departmentList().length) {
                    <div class="section-title" style="margin-top:12px">Empleados por departamento</div>
                    <div class="facts">
                      @for (d of departmentList(); track d.name) {
                        <div class="fact"><div class="k">{{ d.name }}</div><div class="v">{{ d.count }}</div></div>
                      }
                    </div>
                  }
                  @if (socialList().length) {
                    <div class="section-title" style="margin-top:12px">Redes</div>
                    <div class="chips">
                      @for (s of socialList(); track s.k) { <a class="badge gray" [href]="s.v" target="_blank">{{ s.k }} ↗</a> }
                    </div>
                  }
                </div></div>
              </div>

              <div class="card"><div class="hd"><h3>Investigación IA</h3></div><div class="bd">
                @if (company.researched_at) {
                  @if (company.fit_score !== null) {
                    <div style="margin-bottom:10px"><span class="badge {{ fitCls(company.fit_score) }}">fit {{ company.fit_score }}/100</span></div>
                  }
                  <div class="small">{{ company.research_summary }}</div>
                  @if (company.fit_reason) {
                    <div class="small" style="margin-top:10px"><b>¿Por qué encaja?</b> {{ company.fit_reason }}</div>
                  }
                  @if (company.suggested_approach) {
                    <div class="small" style="margin-top:8px"><b>Cómo abordar:</b> {{ company.suggested_approach }}</div>
                  }
                } @else {
                  <div class="muted small">Sin investigación IA aún — se genera al ejecutar el pipeline (requiere proveedor LLM real).</div>
                }
              </div></div>
            </div>
          }

          <!-- ============ EMPLEADOS ============ -->
          @if (tab === 'people') {
            @if (fakePeople) {
              <div class="fake-warn">
                <span>🚫</span>
                <div><b>{{ fakePeople }} de {{ people.length }} empleados son FICTICIOS.</b>
                  Los generó el modo demo (falta APOLLO_API_KEY): esas personas y sus correos
                  <b>no existen</b>. Están marcados en rojo — no los llames ni les escribas.
                </div>
              </div>
            }
            <div class="card">
              <div class="hd" style="display:flex; align-items:center; gap:12px">
                <h3>Empleados ({{ filteredPeople.length }}/{{ people.length }})</h3>
                <div class="spacer"></div>
                <input class="input" style="max-width:260px" placeholder="Buscar por nombre, cargo, área…" [(ngModel)]="peopleQuery" />
              </div>
              <div class="bd" style="padding:0">
                <app-state-block [loading]="loadingPeople" [error]="null" [empty]="!people.length"
                  emptyTitle="Aún sin empleados"
                  emptyText='Pulsa "⚡ Enriquecer datos" para traer la plantilla (Apollo con API key; demo/IA sin ella).'>
                  @if (!filteredPeople.length) {
                    <div class="no-match">Ningún empleado coincide con «{{ peopleQuery }}».
                      <button class="linklike" (click)="peopleQuery = ''">Limpiar búsqueda</button>
                    </div>
                  } @else {
                  <div class="table-wrap" style="border:0">
                    <table class="tbl">
                      <thead><tr><th>Nombre</th><th>Cargo</th><th>Área</th><th>Ubicación</th><th>Email</th><th>LinkedIn</th><th>Fuente</th></tr></thead>
                      <tbody>
                        @for (p of filteredPeople; track p.id) {
                          <tr style="cursor:default" [class.fake]="isFake(p.source)">
                            <td class="cell-name">{{ p.name }}
                              @if (isSurnameLocked(p)) {
                                <span class="muted small" title="Apollo oculta el apellido hasta revelar el contacto (⚡ enriquecer). El nombre se completa solo al revelarlo.">· apellido al revelar</span>
                              }
                              @if (p.seniority) { <span class="muted small">· {{ p.seniority }}</span> }
                              @if (p.headline) { <div class="muted small">{{ p.headline }}</div> }
                              @if (p.employment_history.length) {
                                <button class="linklike" (click)="toggle(p.id)">{{ isOpen(p.id) ? '▾' : '▸' }} trayectoria ({{ p.employment_history.length }})</button>
                              } @else {
                                <button class="linklike" (click)="enrichPerson(p)" [disabled]="enrichingPerson === p.id">
                                  @if (enrichingPerson === p.id) { ⏳ enriqueciendo… } @else { ⚡ enriquecer }
                                </button>
                              }
                            </td>
                            <td class="small">{{ p.title || '—' }}</td>
                            <td class="small">{{ p.department || '—' }}</td>
                            <td class="small">{{ p.location || '—' }}</td>
                            <td class="small mono">
                              <span [class.fake-mail]="isFake(p.source) && !!p.email">{{ p.email || '—' }}</span>
                              @if (p.email_status) { <span class="muted small">({{ p.email_status }})</span> }
                            </td>
                            <td>
                              @if (p.linkedin_url) { <a [href]="p.linkedin_url" target="_blank" class="mono small">in ↗</a> }
                              @if (p.twitter_url) { <a [href]="p.twitter_url" target="_blank" class="mono small" style="margin-left:5px">tw ↗</a> }
                              @if (p.github_url) { <a [href]="p.github_url" target="_blank" class="mono small" style="margin-left:5px">gh ↗</a> }
                              @if (!p.linkedin_url && !p.twitter_url && !p.github_url) { — }
                            </td>
                            <td>
                              <span class="badge {{ srcCls(p.source) }}" [title]="srcTitle(p.source)">{{ srcLabel(p.source) }}</span>
                            </td>
                          </tr>
                          @if (isOpen(p.id)) {
                            <tr><td colspan="7" style="background:var(--surface-2,#f8fafc)">
                              @for (h of p.employment_history; track $index) {
                                <div class="small">{{ h.current ? '● ' : '○ ' }}<b>{{ h.title || '—' }}</b> · {{ h.company || '—' }} <span class="muted">{{ fmtPeriod(h) }}</span></div>
                              }
                              @if (p.functions.length) { <div class="muted small" style="margin-top:4px">Funciones: {{ p.functions.join(', ') }}</div> }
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
            @if (people.length && rosterSource) { <div class="src-note">{{ rosterNote }}</div> }
          }

          <!-- ============ FINANZAS ============ -->
          @if (tab === 'finance') {
            <div style="display:flex; flex-direction:column; gap:14px">
              <div class="kpis">
                <div class="kpi"><div class="label">Facturación anual</div><div class="value" style="font-size:22px">{{ company.annual_revenue || '—' }}</div></div>
                <div class="kpi"><div class="label">Empleados</div><div class="value" style="font-size:22px">{{ company.employee_count ?? company.size ?? '—' }}</div></div>
                <div class="kpi"><div class="label">Financiación total</div><div class="value" style="font-size:22px">{{ fg.total_funding || '—' }}</div></div>
                <div class="kpi"><div class="label">Año de fundación</div><div class="value" style="font-size:22px">{{ company.founded_year || '—' }}</div></div>
              </div>

              <div class="card"><div class="hd"><h3>Detalle financiero</h3></div><div class="bd">
                <div class="facts">
                  <div class="fact"><div class="k">Última ronda</div><div class="v">{{ fg.latest_funding_stage || '—' }}</div></div>
                  <div class="fact"><div class="k">Fecha última ronda</div><div class="v">{{ fg.latest_funding_date || '—' }}</div></div>
                  <div class="fact"><div class="k">Ticker bursátil</div><div class="v">{{ fg.publicly_traded_symbol || 'No cotiza' }}</div></div>
                  <div class="fact"><div class="k">Capitalización</div><div class="v">{{ fg.market_cap || '—' }}</div></div>
                </div>
                @if (fg.revenue_notes) {
                  <div class="bubble" style="margin-top:12px"><b>Notas:</b> {{ fg.revenue_notes }}</div>
                }
                @if (sourceNote) { <div class="src-note">{{ sourceNote }}</div> }
              </div></div>

              @if (fg.funding_events?.length) {
                <div class="card"><div class="hd"><h3>Rondas de financiación</h3></div><div class="bd" style="padding:0">
                  <div class="table-wrap" style="border:0">
                    <table class="tbl">
                      <thead><tr><th>Fecha</th><th>Tipo</th><th>Importe</th><th>Inversores</th></tr></thead>
                      <tbody>
                        @for (e of fg.funding_events!; track $index) {
                          <tr style="cursor:default">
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
                <div class="muted small">Sin datos financieros aún — pulsa "⚡ Enriquecer datos" (Apollo con API key; estimación IA/demo sin ella).</div>
              }
            </div>
          }

          <!-- ============ CONTACTOS ============ -->
          @if (tab === 'contacts') {
            @if (contactNotice) {
              <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--pos); background:var(--pos-bg); border:1px solid #bbf7d0">✓ {{ contactNotice }}</div>
            }
            @if (fakeContacts) {
              <div class="fake-warn">
                <span>🚫</span>
                <div><b>{{ fakeContacts }} de {{ contacts.length }} contactos son FICTICIOS.</b>
                  Los inventó el modo demo (falta APOLLO_API_KEY): el nombre y el correo tienen
                  pinta real pero <b>no existen</b>. Están marcados en rojo — no los llames ni les escribas.
                </div>
              </div>
            }
            <div class="card">
              <div class="hd" style="display:flex; align-items:center; gap:10px">
                <h3>Contactos · decisores ({{ filteredContacts.length }}/{{ contacts.length }})</h3>
                <div class="spacer"></div>
                <input class="input" style="max-width:260px" placeholder="Buscar por nombre, cargo, email…" [(ngModel)]="contactQuery" />
                <button class="btn sm primary" (click)="bringContacts()" [disabled]="bringing">
                  @if (bringing) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Trayendo… }
                  @else { ⚡ Traer contactos y correos }
                </button>
              </div>
              <div class="bd" style="padding:0">
                <app-state-block [loading]="loadingContacts" [error]="null" [empty]="!contacts.length"
                  emptyTitle="Sin contactos aún"
                  emptyText='Pulsa "⚡ Traer contactos y correos": busca a los decisores de la empresa y revela sus correos verificados (Apollo). Empresas muy pequeñas pueden no estar en Apollo.'>
                  @if (!filteredContacts.length) {
                    <div class="no-match">Ningún contacto coincide con «{{ contactQuery }}».
                      <button class="linklike" (click)="contactQuery = ''">Limpiar búsqueda</button>
                    </div>
                  } @else {
                  <div class="table-wrap" style="border:0">
                    <table class="tbl">
                      <thead><tr><th>Nombre</th><th>Cargo</th><th>Email</th><th>Teléfono</th><th>LinkedIn</th><th>Fuente</th><th></th></tr></thead>
                      <tbody>
                        @for (c of filteredContacts; track $index) {
                          <tr style="cursor:default" [class.fake]="isFake(c.source)">
                            <td class="cell-name">{{ c.name }}
                              @if (isSurnameLocked(c)) {
                                <span class="muted small" title="Apollo oculta el apellido hasta revelar el contacto (⚡). El nombre se completa solo al revelarlo.">· apellido al revelar</span>
                              }
                              @if (c.seniority) { <span class="muted small">· {{ c.seniority }}</span> }
                              @if (c.headline) { <div class="muted small">{{ c.headline }}</div> }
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
                            <td>@if (c.linkedin_url) { <a [href]="c.linkedin_url" target="_blank" class="mono small">perfil ↗</a> } @else { — }</td>
                            <td>
                              <span class="badge {{ srcCls(c.source) }}" [title]="srcTitle(c.source)">{{ srcLabel(c.source) }}</span>
                            </td>
                            <td>
                              @if (!c.email && c.person_id) {
                                <button class="linklike" (click)="enrichContact(c)" [disabled]="enrichingPerson === c.person_id">
                                  @if (enrichingPerson === c.person_id) { ⏳ } @else { ⚡ correo }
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
                  @for (e of siteEmails; track e.email) {
                    <div class="small" style="display:flex; gap:8px; align-items:baseline">
                      <a class="mono" [href]="'mailto:' + e.email">{{ e.email }}</a>
                      <a class="muted small" [href]="e.source_url" target="_blank" title="Página donde aparece publicado">fuente ↗</a>
                    </div>
                  }
                  <div class="muted small" style="margin-top:6px">Buzones que la propia empresa publica (contacto/ventas): son de la empresa, no de una persona.</div>
                </div>
              </div>
            }
            <div class="src-note">Los decisores salen del roster de empleados; "⚡ correo" revela el email verificado de uno (Apollo, ~1 crédito). El teléfono marcado como "central" es el de la empresa según SuperCías.</div>
          }

          <!-- ============ EVIDENCIA DEL SCRAPING ============ -->
          @if (tab === 'evidence') {
            <div class="card">
              <div class="hd" style="display:flex; align-items:center; gap:10px">
                <h3>Evidencia del scraping</h3><div class="spacer"></div>
                <button class="btn sm primary" (click)="investigate()" [disabled]="investigating">
                  @if (investigating) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Investigando… }
                  @else { {{ company.evidence_collected_at ? '↻ Volver a investigar' : '🔎 Investigar con scraping' }} }
                </button>
              </div>
              <div class="bd">
                @if (company.evidence_collected_at) {
                  <div class="muted small" style="margin-bottom:12px">
                    {{ company.research_evidence.length }} fuentes leídas · {{ date(company.evidence_collected_at) }}.
                    El agente analizó estas páginas para la <b>investigación IA</b> (pestaña Resumen) y las <b>señales de compra</b> (pestaña Brief).
                  </div>

                  @if (siteEvidence().length) {
                    <div class="section-title">🏢 Sitio de la empresa ({{ siteEvidence().length }})</div>
                    @for (e of siteEvidence(); track e.url) {
                      <div class="ev">
                        <a [href]="e.url" target="_blank" class="ev-t">{{ e.title || e.url }} ↗</a>
                        <div class="ev-u mono">{{ evidenceHost(e.url) }}</div>
                        @if (e.snippet) { <div class="ev-s">{{ e.snippet }}…</div> }
                      </div>
                    }
                  }

                  @if (webEvidence().length) {
                    <div class="section-title" style="margin-top:14px">🌐 Resultados web públicos ({{ webEvidence().length }})</div>
                    @for (e of webEvidence(); track e.url) {
                      <div class="ev">
                        <a [href]="e.url" target="_blank" class="ev-t">{{ e.title || e.url }} ↗</a>
                        <div class="ev-u mono">{{ evidenceHost(e.url) }}</div>
                        @if (e.snippet) { <div class="ev-s">{{ e.snippet }}…</div> }
                      </div>
                    }
                  }
                } @else {
                  <div class="muted small">
                    Aún sin evidencia. Pulsa <b>"🔎 Investigar con scraping"</b>: el agente lee la web de
                    la empresa (portada + páginas de nosotros/servicios/clientes) y busca en
                    fuentes públicas señales de contratación, expansión y transformación —
                    alimentando la investigación IA y las señales de compra con datos reales.
                    <div class="src-note" style="margin-top:8px">Respeta los ToS: solo la web propia de la empresa y resultados que un buscador ya lista (sin LinkedIn ni redes sociales).</div>
                  </div>
                }
              </div>
            </div>
          }
        }
      </app-state-block>
    </div>
  `,
})
export class CompanyDetailPage implements OnInit {
  private api = inject(ApiService);
  private route = inject(ActivatedRoute);

  company: TargetCompany | null = null;
  people: CompanyPerson[] = [];
  contacts: CompanyContact[] = [];

  tab: Tab = 'brief';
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
  error: string | null = null;
  notice: string | null = null;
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
    if (t && ['brief', 'outreach', 'overview', 'people', 'finance', 'contacts', 'evidence'].includes(t)) {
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
  setContacted(contacted: boolean): void {
    if (!this.company || this.marking) return;
    this.marking = true;
    this.error = null;
    this.notice = null;
    const id = this.company.id;
    const req = contacted
      ? this.api.markContacted(id, { channel: this.contactChannel, note: this.contactNote.trim() })
      : this.api.unmarkContacted(id);
    req.subscribe({
      next: (r) => {
        this.marking = false;
        this.notice = r.message;
        if (r.companies.length) this.company = r.companies[0];
        if (!contacted) this.contactNote = '';
      },
      error: (e) => {
        this.marking = false;
        this.error = apiError(e);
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
  contactNotice: string | null = null;
  bringContacts(): void {
    if (!this.company || this.bringing) return;
    this.bringing = true;
    this.error = null;
    this.contactNotice = null;
    this.api.bringContacts(this.company.id).subscribe({
      next: (r) => {
        this.bringing = false;
        this.contactNotice = r.message;
        this.loadContacts();
        this.loadPeople();
      },
      error: (e) => {
        this.bringing = false;
        this.error = apiError(e);
      },
    });
  }

  enrichContact(c: CompanyContact): void {
    if (!this.company || !c.person_id || this.enrichingPerson) return;
    this.enrichingPerson = c.person_id;
    this.error = null;
    this.api.enrichPerson(this.company.id, c.person_id).subscribe({
      next: () => {
        this.enrichingPerson = null;
        this.loadContacts();
      },
      error: (e) => {
        this.enrichingPerson = null;
        this.error = apiError(e);
      },
    });
  }

  enrichingPerson: string | null = null;
  enrichPerson(p: CompanyPerson): void {
    if (!this.company || this.enrichingPerson) return;
    this.enrichingPerson = p.id;
    this.error = null;
    this.api.enrichPerson(this.company.id, p.id).subscribe({
      next: (updated) => {
        this.enrichingPerson = null;
        this.people = this.people.map((x) => (x.id === updated.id ? updated : x));
        if (updated.employment_history.length) this.expandedPeople.add(updated.id);
      },
      error: (e) => {
        this.enrichingPerson = null;
        this.error = apiError(e);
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
      },
      error: (e) => {
        this.error = apiError(e);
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
        this.error = apiError(e);
        this.loadingContacts = false;
      },
    });
  }

  enrich(): void {
    if (!this.company) return;
    this.enriching = true;
    this.error = null;
    this.notice = null;
    this.api.enrichCompany(this.company.id).subscribe({
      next: (r) => {
        this.enriching = false;
        this.company = r.company;
        if (r.error) {
          this.error = r.error;
        } else {
          const src: Record<string, string> = {
            apollo: 'Apollo.io',
            ai_estimate: 'estimación IA',
            mock: 'datos de demostración',
          };
          this.notice = `Perfil actualizado (${src[r.provider] || r.provider}) · ${r.people_count} empleados`;
        }
        this.loadPeople();
        this.loadContacts();
      },
      error: (e) => {
        this.enriching = false;
        this.error = apiError(e);
      },
    });
  }

  generateBrief(): void {
    if (!this.company) return;
    this.briefing = true;
    this.error = null;
    this.api.generateBrief(this.company.id).subscribe({
      next: (c) => {
        this.briefing = false;
        this.company = c;
      },
      error: (e) => {
        this.briefing = false;
        this.error = apiError(e);
      },
    });
  }

  generateOutreach(): void {
    if (!this.company) return;
    this.outreaching = true;
    this.error = null;
    this.api.generateOutreach(this.company.id).subscribe({
      next: (c) => {
        this.outreaching = false;
        this.company = c;
      },
      error: (e) => {
        this.outreaching = false;
        this.error = apiError(e);
      },
    });
  }

  detectSignals(): void {
    if (!this.company) return;
    this.detectingSignals = true;
    this.error = null;
    this.api.detectSignals(this.company.id).subscribe({
      next: (c) => {
        this.detectingSignals = false;
        this.company = c;
      },
      error: (e) => {
        this.detectingSignals = false;
        this.error = apiError(e);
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
    this.error = null;
    this.notice = null;
    this.api.consolidate(this.company.id, deep).subscribe({
      next: (c) => {
        this.consolidating = false;
        this.company = c;
        const sources = c.research_evidence.length;
        this.notice = `Información consolidada y guardada · ${sources} fuentes · brief consultivo listo`;
        this.loadPeople();
        this.loadContacts();
      },
      error: (e) => {
        this.consolidating = false;
        this.error = apiError(e);
      },
    });
  }

  investigate(): void {
    if (!this.company || this.investigating) return;
    this.investigating = true;
    this.error = null;
    this.notice = null;
    this.api.investigate(this.company.id).subscribe({
      next: (c) => {
        this.investigating = false;
        this.company = c;
        this.tab = 'evidence';
        this.notice = `Investigación completada · ${c.research_evidence.length} fuentes leídas`;
        this.loadPeople(); // surface any officials the scraping found
        this.loadContacts();
      },
      error: (e) => {
        this.investigating = false;
        this.error = apiError(e);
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
    const o = this.company?.outreach || {};
    return `Asunto: ${o['email_subject'] || ''}\n\n${o['email_body'] || ''}`;
  }

  copy(text: string, key: string): void {
    navigator.clipboard?.writeText(text).then(() => {
      this.copied = key;
      setTimeout(() => (this.copied = this.copied === key ? null : this.copied), 1600);
    });
  }

  bandCls(band: string | null): string {
    const m: Record<string, string> = { 'A+': 'aplus', A: 'a', B: 'b', C: 'c' };
    return m[band || ''] || 'c';
  }
  bandBadge(band: string | null): string {
    const m: Record<string, string> = { 'A+': 'green', A: 'blue', B: 'amber', C: 'gray' };
    return m[band || ''] || 'gray';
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
      pipeline: 'green',
      web: 'amber',
      mock: 'red',
    };
    return m[src || ''] || 'gray';
  }
  srcLabel(src: string | null): string {
    const m: Record<string, string> = {
      supercias: '🏛️ SuperCías · oficial',
      apollo: 'Apollo',
      pipeline: 'Pipeline',
      web: 'Web (scraping)',
      mock: '🚫 FICTICIO · no llamar',
    };
    return m[src || ''] || src || '—';
  }
  /** Spelled out on hover — the badge has to stay short enough for a table cell. */
  srcTitle(src: string | null): string {
    const m: Record<string, string> = {
      supercias:
        'Representante legal inscrito en el registro oficial de la Superintendencia de Compañías. Es el dato más fiable que tenemos.',
      apollo: 'Persona real, obtenida de Apollo.io.',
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
