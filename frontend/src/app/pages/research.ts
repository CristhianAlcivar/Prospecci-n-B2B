import { Component, OnInit, inject } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { ResearchDashboard, ResearchedCompany } from '../core/models';
import { apiError } from '../core/util';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';

/**
 * Research text is LLM-written Spanish full of accents ("gestión", "expansión")
 * that nobody types into a search box. NFD splits each accented letter into base
 * + combining mark, so dropping the marks (\p{M}) leaves a shared plain form.
 */
function norm(v: string): string {
  return v.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

/**
 * "Panel de investigación" — qué encontraron los agentes de investigación:
 * cobertura, páginas consultadas (evidencia sitio/web), distribución de fit,
 * señales de compra y las últimas empresas investigadas con sus fuentes.
 */
@Component({
  selector: 'app-research',
  imports: [FormsModule, RouterLink, DatePipe, KpiCard, StateBlock],
  styles: [
    `
      .dist { display: flex; height: 12px; border-radius: 999px; overflow: hidden; background: var(--surface-2, #f1f5f9); }
      .dist .seg { height: 100%; }
      .dist .high { background: var(--pos, #16a34a); }
      .dist .mid { background: var(--warm, #f59e0b); }
      .dist .low { background: var(--neg, #dc2626); }
      .legend { display: flex; gap: 14px; flex-wrap: wrap; margin-top: 8px; font-size: 12.5px; color: var(--muted, #64748b); }
      .dot { display: inline-block; width: 9px; height: 9px; border-radius: 999px; margin-right: 5px; }
      .fit-badge { font-size: 18px; font-weight: 800; min-width: 52px; text-align: center; padding: 8px 6px; border-radius: 10px; }
      .fit-badge.high { color: var(--pos, #16a34a); background: var(--pos-bg, #dcfce7); }
      .fit-badge.mid { color: var(--warm, #b45309); background: var(--warm-bg, #fef3c7); }
      .fit-badge.low { color: var(--neg, #dc2626); background: #fee2e2; }
      .fit-badge.none { color: var(--muted, #64748b); background: var(--surface-2, #f1f5f9); }
      .src-pill { font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px; }
      .src-pill.site { color: var(--primary, #4f46e5); background: var(--primary-soft, #eef2ff); }
      .src-pill.web { color: var(--pos, #16a34a); background: var(--pos-bg, #dcfce7); }
      .evidence { margin-top: 10px; background: var(--surface-2, #f8fafc); border-radius: 10px; padding: 10px 12px; }
      .evi-item { padding: 8px 0; border-bottom: 1px solid var(--border, #e5e7eb); }
      .evi-item:last-child { border-bottom: none; }
      .evi-item a { color: inherit; font-weight: 600; word-break: break-all; }
      .toggle { cursor: pointer; color: var(--primary, #4f46e5); font-size: 13px; font-weight: 600; user-select: none; }
      .rc-head { display: flex; align-items: center; gap: 12px; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Panel de investigación</h1>
        <div class="sub">Lo que los agentes encontraron: consultas realizadas (páginas leídas), fit contra tu filtro y señales de compra.</div>
      </div>
      <div class="spacer"></div>
      <button class="btn" (click)="load()" [disabled]="loading">↻ Actualizar</button>
    </div>

    <div class="page">
      <app-state-block [loading]="loading" [error]="error">
        @if (data; as d) {
          <div class="grid cols-4" style="margin-bottom:16px">
            <app-kpi-card
              label="Empresas investigadas"
              [value]="d.totals.researched"
              [hint]="'de ' + d.totals.companies + ' · ' + d.totals.pending + ' pendientes'" />
            <app-kpi-card
              label="Páginas consultadas"
              [value]="d.totals.evidence_pages"
              [hint]="d.totals.evidence_site + ' del sitio propio · ' + d.totals.evidence_web + ' de la web'" />
            <app-kpi-card
              label="Fit medio"
              [value]="d.totals.avg_fit_score ?? '—'"
              hint="0-100 vs. filtro de interés" />
            <app-kpi-card
              label="Señales de compra"
              [value]="d.totals.signals_total"
              [hint]="d.totals.with_signals + ' empresas con señales'" />
          </div>

          <div class="grid cols-2" style="margin-bottom:16px">
            <div class="card">
              <div class="hd"><h3>Distribución de fit</h3><span class="spacer"></span><span class="muted small">{{ fitTotal() }} con score</span></div>
              <div class="bd">
                @if (fitTotal()) {
                  <div class="dist">
                    <div class="seg high" [style.width.%]="pct(d.totals.fit_high)"></div>
                    <div class="seg mid" [style.width.%]="pct(d.totals.fit_mid)"></div>
                    <div class="seg low" [style.width.%]="pct(d.totals.fit_low)"></div>
                  </div>
                  <div class="legend">
                    <span><span class="dot" style="background:var(--pos,#16a34a)"></span>Alto ≥70: <b>{{ d.totals.fit_high }}</b></span>
                    <span><span class="dot" style="background:var(--warm,#f59e0b)"></span>Medio 40-69: <b>{{ d.totals.fit_mid }}</b></span>
                    <span><span class="dot" style="background:var(--neg,#dc2626)"></span>Bajo &lt;40: <b>{{ d.totals.fit_low }}</b></span>
                  </div>
                } @else {
                  <div class="muted">Sin fit scores todavía — investiga empresas para calcularlos.</div>
                }
              </div>
            </div>

            <div class="card">
              <div class="hd"><h3>Estado del pipeline</h3></div>
              <div class="bd">
                <div class="grid cols-3">
                  <div><div class="muted small">Calificadas</div><div class="value" style="font-size:22px; color:var(--pos)">{{ d.totals.by_status['qualified'] || 0 }}</div></div>
                  <div><div class="muted small">En revisión</div><div class="value" style="font-size:22px; color:var(--warm, #b45309)">{{ d.totals.by_status['review'] || 0 }}</div></div>
                  <div><div class="muted small">Descartadas</div><div class="value" style="font-size:22px; color:var(--muted)">{{ d.totals.by_status['disqualified'] || 0 }}</div></div>
                </div>
                <div class="muted small" style="margin-top:10px">
                  {{ d.totals.with_evidence }} empresas tienen evidencia guardada (páginas leídas por el agente).
                </div>
              </div>
            </div>
          </div>

          <div class="card">
            <div class="hd">
              <h3>Investigaciones recientes</h3>
              <span class="spacer"></span>
              <span class="muted small">generado {{ d.generated_at | date: 'short' }}</span>
            </div>
            <div class="bd">
              @if (d.recent.length) {
                <div class="toolbar">
                  <input class="input" style="min-width:320px"
                    placeholder="Buscar por empresa, dominio, industria o hallazgo…" [(ngModel)]="query" />
                  <div class="spacer"></div>
                  <span class="muted small">{{ filteredRecent.length }} de {{ d.recent.length }}</span>
                </div>
              }
              @if (!d.recent.length) {
                <div class="state">
                  <div class="ico">🔬</div>
                  <h4>Aún no hay investigaciones</h4>
                  <div>Abre una empresa y pulsa «Investigar» (o «Consolidar info»), o corre el pipeline en Empresas calificadas.</div>
                </div>
              } @else if (!filteredRecent.length) {
                <div class="state">
                  <div class="ico">🔬</div>
                  <h4>Nada coincide con «{{ query.trim() }}»</h4>
                  <div>Ninguna de las {{ d.recent.length }} investigaciones recientes coincide. Prueba con otro nombre, dominio, industria o palabra del hallazgo.</div>
                </div>
              }
              @for (c of filteredRecent; track c.id) {
                <div class="card" style="margin-bottom:12px">
                  <div class="bd">
                    <div class="rc-head">
                      <div class="fit-badge {{ fitCls(c.fit_score) }}">{{ c.fit_score ?? '—' }}</div>
                      <div style="flex:1; min-width:0">
                        <div>
                          <a [routerLink]="['/companies', c.id]" style="font-weight:700; color:inherit; font-size:15px">{{ c.name }}</a>
                          <span class="muted small mono" style="margin-left:6px">{{ c.domain }}</span>
                          @if (c.account_band) { <span class="badge blue" style="margin-left:6px">Banda {{ c.account_band }}</span> }
                        </div>
                        <div class="muted small" style="margin-top:2px">
                          {{ c.industry || 'industria s/d' }}
                          · investigada {{ c.researched_at | date: 'short' }}
                          · {{ c.evidence.length }} fuentes ({{ c.evidence_site }} sitio · {{ c.evidence_web }} web)
                          @if (c.buy_signals_count) { · {{ c.buy_signals_count }} señales }
                        </div>
                      </div>
                      <a class="btn sm" [routerLink]="['/companies', c.id]">Abrir ficha →</a>
                    </div>

                    @if (c.summary) { <div style="margin-top:10px; line-height:1.5">{{ c.summary }}</div> }
                    @if (c.fit_reason) { <div class="muted small" style="margin-top:6px"><b>Por qué encaja:</b> {{ c.fit_reason }}</div> }
                    @if (c.suggested_approach) { <div class="muted small" style="margin-top:4px"><b>Enfoque sugerido:</b> {{ c.suggested_approach }}</div> }
                    @if (c.signals_summary) { <div class="muted small" style="margin-top:4px"><b>Señales:</b> {{ c.signals_summary }}</div> }

                    @if (c.evidence.length) {
                      <div style="margin-top:10px">
                        <span class="toggle" (click)="toggle(c)">
                          @if (isOpen(c)) { ▾ Ocultar fuentes consultadas ({{ c.evidence.length }}) }
                          @else { ▸ Ver fuentes consultadas ({{ c.evidence.length }}) }
                        </span>
                        @if (isOpen(c)) {
                          <div class="evidence">
                            @for (e of c.evidence; track e.url) {
                              <div class="evi-item">
                                <span class="src-pill {{ e.source === 'web' ? 'web' : 'site' }}">{{ e.source === 'web' ? 'WEB' : 'SITIO' }}</span>
                                <a [href]="e.url" target="_blank" rel="noopener" style="margin-left:8px">{{ e.title || e.url }}</a>
                                @if (e.snippet) { <div class="muted small" style="margin-top:3px">{{ e.snippet }}</div> }
                              </div>
                            }
                          </div>
                        }
                      </div>
                    }
                  </div>
                </div>
              }
            </div>
          </div>
        }
      </app-state-block>
    </div>
  `,
})
export class ResearchPage implements OnInit {
  private api = inject(ApiService);

  loading = true;
  error: string | null = null;
  data?: ResearchDashboard;
  /** Client-side filter over the 15 most recent researches the endpoint returns. */
  query = '';
  private open = new Set<string>();

  ngOnInit(): void {
    this.load();
  }

  /**
   * Search the identity of the account plus the AI's findings, since the AE
   * looks for accounts by name/domain but also hunts topics ("contact center")
   * across the summaries and reasons rendered in the card.
   */
  get filteredRecent(): ResearchedCompany[] {
    const recent = this.data?.recent ?? [];
    const q = norm(this.query.trim());
    if (!q) return recent;
    return recent.filter((c) =>
      [c.name, c.domain, c.industry, c.summary, c.fit_reason, c.suggested_approach, c.signals_summary]
        .filter(Boolean)
        .some((v) => norm(v!).includes(q)),
    );
  }

  load(): void {
    this.loading = true;
    this.error = null;
    this.api.researchDashboard(15).subscribe({
      next: (d) => {
        this.data = d;
        this.loading = false;
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
      },
    });
  }

  fitTotal(): number {
    const t = this.data?.totals;
    return t ? t.fit_high + t.fit_mid + t.fit_low : 0;
  }

  pct(n: number): number {
    const total = this.fitTotal();
    return total ? (n / total) * 100 : 0;
  }

  fitCls(score: number | null): string {
    if (score === null) return 'none';
    if (score >= 70) return 'high';
    if (score >= 40) return 'mid';
    return 'low';
  }

  toggle(c: ResearchedCompany): void {
    if (this.open.has(c.id)) this.open.delete(c.id);
    else this.open.add(c.id);
  }

  isOpen(c: ResearchedCompany): boolean {
    return this.open.has(c.id);
  }
}
