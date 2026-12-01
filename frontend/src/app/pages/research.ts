import { Component, OnInit, inject } from '@angular/core';
import { DatePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { ResearchDashboard, ResearchedCompany } from '../core/models';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { KpiCard } from '../shared/kpi-card';
import { avatarClass, bandClass, scoreClass, scoreTone } from '../core/tones';
import { Icon } from '../shared/icon';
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
  imports: [FormsModule, RouterLink, DatePipe, KpiCard, StateBlock, Icon],
  styles: [
    `
      /* Barra apilada de la distribución de fit (alto / medio / bajo). */
      .dist { display: flex; height: 12px; border-radius: var(--radius-pill); overflow: hidden; background: var(--surface-3); }
      .dist .seg { height: 100%; }
      .dist .high, .swatch.high { background: var(--pos); }
      .dist .mid, .swatch.mid { background: var(--stage-propuesta-solid); }
      .dist .low, .swatch.low { background: var(--neu-solid); }
      .legend { display: flex; gap: var(--sp-2) var(--sp-4); flex-wrap: wrap; margin-top: var(--sp-3); font-size: var(--fs-sm); color: var(--muted); }
      .legend b { color: var(--text); font-variant-numeric: tabular-nums; }
      .swatch { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }

      /* Tarjeta de cada empresa investigada. */
      .fit-badge {
        font-family: var(--font-display); font-size: var(--fs-lg); font-weight: 700; min-width: 52px; text-align: center; flex-shrink: 0;
        padding: var(--sp-2) 6px; border-radius: var(--radius-md); line-height: 1.3;
        font-variant-numeric: tabular-nums; border: 1px solid transparent;
      }
      /* fit: ≥70 verde, 40-69 ámbar, <40 pizarra — nunca rojo (core/tones.ts) */
      .fit-badge { color: var(--tone, var(--muted)); background: var(--tone-bg, var(--surface-2)); border-color: var(--tone-border, var(--border)); }
      .rc-main { flex: 1 1 240px; min-width: 0; }
      .rc-name { font-family: var(--font-display); font-weight: 600; font-size: var(--fs-md); color: var(--text); transition: color var(--dur-fast) var(--ease); }
      .rc-name:hover { color: var(--ai-ink); }
      .rc-card { transition: border-color var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease); }
      .rc-card:hover { border-color: var(--ai-border); box-shadow: var(--shadow-ai); }
      .rc-notes { border-left: 2px solid var(--ai-border); padding-left: var(--sp-3); }
      .toggle { border-radius: var(--radius-sm); }
      .toggle:focus-visible { outline: 2px solid var(--ai); outline-offset: 2px; }
      .evi-item a:hover { color: var(--ai-ink); }
      .rc-notes b { color: var(--text-2); }

      .toggle { display: inline-flex; align-items: center; gap: 4px; }
      .chev { transform: rotate(-90deg); transition: transform var(--dur-fast) var(--ease); }
      .chev.open { transform: none; }
      .evi-item { padding: var(--sp-2) 0; border-bottom: 1px solid var(--border); }
      .evi-item:first-child { padding-top: 0; }
      .evi-item:last-child { border-bottom: 0; padding-bottom: 0; }
      .evi-item a:hover { text-decoration: underline; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Panel de investigación</h1>
        <div class="sub">Lo que los agentes encontraron: consultas realizadas (páginas leídas), fit contra tu filtro y señales de compra.</div>
      </div>
      <div class="actions">
        <button class="btn" (click)="load(true)" [disabled]="loading"><app-icon name="refresh" /> Actualizar</button>
      </div>
    </div>

    <div class="page">
      @if (loading && !error) {
        <div class="stack" role="status" aria-label="Cargando el panel…">
          <div class="skel-kpis"><div class="skeleton kpi-sk"></div><div class="skeleton kpi-sk"></div><div class="skeleton kpi-sk"></div><div class="skeleton kpi-sk"></div></div>
          <div class="grid cols-2"><div class="skel-card"><div class="skeleton title"></div><div class="skeleton line"></div></div><div class="skel-card"><div class="skeleton title"></div><div class="skeleton line"></div></div></div>
          <div class="skel-card"><div class="skeleton title"></div><div class="skeleton line"></div><div class="skeleton line short"></div></div>
        </div>
      } @else {
      <app-state-block [error]="error">
        @if (data; as d) {
          <div class="stack">
            <div class="kpi-grid">
              <app-kpi-card tone="primary" icon="flask"
                label="Empresas investigadas"
                [value]="d.totals.researched"
                [hint]="'de ' + d.totals.companies + ' · ' + d.totals.pending + ' pendientes'" />
              <app-kpi-card tone="info" icon="globe"
                label="Páginas consultadas"
                [value]="d.totals.evidence_pages"
                [hint]="d.totals.evidence_site + ' del sitio propio · ' + d.totals.evidence_web + ' de la web'" />
              <app-kpi-card [tone]="fitTone(d.totals.avg_fit_score)" icon="target"
                label="Fit medio"
                [value]="d.totals.avg_fit_score ?? '—'"
                hint="0-100 vs. filtro de interés" />
              <app-kpi-card tone="pos" icon="zap"
                label="Señales de compra"
                [value]="d.totals.signals_total"
                [hint]="d.totals.with_signals + ' empresas con señales'" />
            </div>

            <div class="grid cols-2">
              <div class="card">
                <div class="hd"><span class="tone-chip tone-pos" aria-hidden="true"><app-icon name="target" /></span><h3>Distribución de fit</h3><span class="spacer"></span><span class="sub">{{ fitTotal() }} con score</span></div>
                <div class="bd">
                  @if (fitTotal()) {
                    <div class="dist">
                      <div class="seg high" [style.width.%]="pct(d.totals.fit_high)"></div>
                      <div class="seg mid" [style.width.%]="pct(d.totals.fit_mid)"></div>
                      <div class="seg low" [style.width.%]="pct(d.totals.fit_low)"></div>
                    </div>
                    <div class="legend">
                      <span><span class="swatch high"></span>Alto ≥70: <b>{{ d.totals.fit_high }}</b></span>
                      <span><span class="swatch mid"></span>Medio 40-69: <b>{{ d.totals.fit_mid }}</b></span>
                      <span><span class="swatch low"></span>Bajo &lt;40: <b>{{ d.totals.fit_low }}</b></span>
                    </div>
                  } @else {
                    <div class="empty-hint">Aún no hay puntuaciones de encaje: investiga una empresa para calcularlas.</div>
                  }
                </div>
              </div>

              <div class="card">
                <div class="hd"><span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="kanban" /></span><h3>Estado de las cuentas</h3></div>
                <div class="bd">
                  <div class="stat-row fill">
                    <div class="stat pos"><div class="n">{{ d.totals.by_status['qualified'] || 0 }}</div><div class="l">Calificadas</div></div>
                    <div class="stat warn"><div class="n">{{ d.totals.by_status['review'] || 0 }}</div><div class="l">En revisión</div></div>
                    <div class="stat"><div class="n muted">{{ d.totals.by_status['disqualified'] || 0 }}</div><div class="l">Descartadas</div></div>
                  </div>
                  <div class="help mt-3">
                    {{ d.totals.with_evidence }} empresas tienen evidencia guardada (páginas leídas por el agente).
                  </div>
                </div>
              </div>
            </div>

            <div class="card">
              <div class="hd">
                <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="flask" /></span>
                <h3>Investigaciones recientes</h3>
                <span class="spacer"></span>
                <span class="sub">generado {{ d.generated_at | date: 'short' }}</span>
              </div>
              <div class="bd">
                @if (d.recent.length) {
                  <div class="toolbar">
                    <input class="input grow"
                      placeholder="Buscar por empresa, dominio, industria o hallazgo…" [(ngModel)]="query" />
                    <span class="count">{{ filteredRecent.length }} de {{ d.recent.length }}</span>
                  </div>
                }
                @if (!d.recent.length) {
                  <app-state-block [empty]="true" emptyArt="search" emptyTitle="Aún no hay investigaciones"
                    emptyText="Abre una empresa y pulsa «Investigar», o ejecuta el pipeline para que el agente investigue por ti."
                    ctaLabel="Ir a Empresas calificadas" ctaLink="/companies" />
                } @else if (!filteredRecent.length) {
                  <app-state-block [empty]="true" emptyArt="search" [emptyTitle]="'Nada coincide con «' + query.trim() + '»'"
                    [emptyText]="'Ninguna de las ' + d.recent.length + ' investigaciones recientes coincide. Prueba con otro nombre, dominio, industria o palabra del hallazgo.'"
                    ctaLabel="Limpiar búsqueda" (cta)="query = ''" />
                }
                <div class="stack md">
                  @for (c of filteredRecent; track c.id) {
                    <div class="box rc-card">
                      <div class="row top">
                        <div class="fit-badge {{ fitCls(c.fit_score) }}" title="Fit score">{{ c.fit_score ?? '—' }}</div>
                        <div class="rc-main">
                          <div class="row sm baseline">
                            <span class="avatar sm round {{ avatar(c.name) }}" aria-hidden="true">{{ (c.name || '?').slice(0, 1) }}</span>
                            <a class="rc-name" [routerLink]="['/companies', c.id]">{{ c.name }}</a>
                            <span class="muted small mono">{{ c.domain }}</span>
                            @if (c.account_band) { <span class="badge {{ bandCls(c.account_band) }}">Banda {{ c.account_band }}</span> }
                          </div>
                          <div class="muted small mt-1">
                            {{ c.industry || 'industria s/d' }}
                            · investigada {{ c.researched_at | date: 'short' }}
                            · {{ c.evidence.length }} fuentes ({{ c.evidence_site }} sitio · {{ c.evidence_web }} web)
                            @if (c.buy_signals_count) { · {{ c.buy_signals_count }} señales }
                          </div>
                        </div>
                        <a class="btn sm" [routerLink]="['/companies', c.id]">Abrir ficha <app-icon name="arrow-right" [size]="13" /></a>
                      </div>

                      @if (c.summary) { <div class="mt-3">{{ c.summary }}</div> }
                      @if (c.fit_reason || c.suggested_approach || c.signals_summary) {
                        <div class="stack xs mt-2 rc-notes">
                          @if (c.fit_reason) { <div class="muted small"><b>Por qué encaja:</b> {{ c.fit_reason }}</div> }
                          @if (c.suggested_approach) { <div class="muted small"><b>Enfoque sugerido:</b> {{ c.suggested_approach }}</div> }
                          @if (c.signals_summary) { <div class="muted small"><b>Señales:</b> {{ c.signals_summary }}</div> }
                        </div>
                      }

                      @if (c.evidence.length) {
                        <div class="mt-3">
                          <button type="button" class="link small fw-600 toggle" [attr.aria-expanded]="isOpen(c)" (click)="toggle(c)">
                            <app-icon name="chevron-down" [size]="14" class="chev" [class.open]="isOpen(c)" />
                            {{ isOpen(c) ? 'Ocultar' : 'Ver' }} fuentes consultadas ({{ c.evidence.length }})
                          </button>
                          @if (isOpen(c)) {
                            <div class="box ai mt-2">
                              @for (e of c.evidence; track e.url) {
                                <div class="evi-item">
                                  <div class="row sm nowrap top">
                                    <span class="badge {{ e.source === 'web' ? 'info' : 'ai' }}"><app-icon [name]="e.source === 'web' ? 'globe' : 'building'" [size]="12" />{{ e.source === 'web' ? 'Web' : 'Sitio' }}</span>
                                    <a class="grow fw-600 break" [href]="e.url" target="_blank" rel="noopener">{{ e.title || e.url }}</a>
                                  </div>
                                  @if (e.snippet) { <div class="muted small mt-1">{{ e.snippet }}</div> }
                                </div>
                              }
                            </div>
                          }
                        </div>
                      }
                    </div>
                  }
                </div>
              </div>
            </div>
          </div>
        }
      </app-state-block>
      }
    </div>
  `,
})
export class ResearchPage implements OnInit {
  private api = inject(ApiService);
  private toast = inject(ToastService);

  avatar = avatarClass;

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

  load(announce = false): void {
    this.loading = true;
    this.error = null;
    this.api.researchDashboard(15).subscribe({
      next: (d) => {
        this.data = d;
        this.loading = false;
        if (announce) this.toast.info('Panel de investigación actualizado.');
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
        this.toast.error(this.error);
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
    return scoreClass(score);
  }
  bandCls = bandClass;
  fitTone = (s: number | null | undefined) => scoreTone(s) ?? 'neutral';

  toggle(c: ResearchedCompany): void {
    if (this.open.has(c.id)) this.open.delete(c.id);
    else this.open.add(c.id);
  }

  isOpen(c: ResearchedCompany): boolean {
    return this.open.has(c.id);
  }
}
