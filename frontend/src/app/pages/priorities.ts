import { Component, OnInit, inject } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { WeeklyDigestItem } from '../core/models';
import { apiError, fmtDate } from '../core/util';
import { StateBlock } from '../shared/state-block';

/**
 * Ecuadorian company data arrives however the registry stored it ("INFORMÁTICA",
 * "Automotríz"), but nobody types accents into a search box. NFD splits each
 * accented letter into base + combining mark, so dropping the marks (\p{M})
 * leaves the accent-free lowercase form both sides can be compared on.
 */
function norm(v: string): string {
  return v.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
}

/**
 * "Prioridades de la semana" — the AE's weekly prioritized account list:
 * cuentas ordenadas por banda A+/A/B/C, con decisores y brief consultivo,
 * marcando las nuevas de la semana. Es la entrega que define el éxito
 * (conversaciones, no nº de leads).
 */
@Component({
  selector: 'app-priorities',
  imports: [FormsModule, RouterLink, StateBlock, DecimalPipe],
  styles: [
    `
      .summary { display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }
      .suggestions { display: flex; flex-wrap: wrap; gap: 8px; }
      .suggestion { cursor: pointer; border: 1px solid var(--border, #e5e7eb); background: var(--surface, #fff); border-radius: 999px; padding: 6px 14px; font-size: 12.5px; color: var(--muted, #475569); }
      .suggestion:hover { border-color: var(--primary, #4f46e5); }
      .suggestion.on { background: var(--primary, #4f46e5); color: #fff; border-color: var(--primary, #4f46e5); }
      .pill { border: 1px solid var(--border, #e5e7eb); border-radius: 12px; padding: 10px 16px; min-width: 84px; text-align: center; background: var(--surface, #fff); }
      .pill .n { font-size: 24px; font-weight: 760; line-height: 1; }
      .pill .l { font-size: 11.5px; color: var(--muted, #64748b); font-weight: 600; margin-top: 3px; }
      .pill.aplus .n { color: var(--pos, #16a34a); }
      .pill.a .n { color: var(--primary, #4f46e5); }
      .pill.b .n { color: var(--warm, #b45309); }
      .acct { border-left: 4px solid var(--border, #e5e7eb); margin-bottom: 12px; }
      .acct.aplus { border-left-color: var(--pos, #16a34a); }
      .acct.a { border-left-color: var(--primary, #4f46e5); }
      .acct.b { border-left-color: var(--warm, #f59e0b); }
      .acct.c { border-left-color: var(--border-strong, #cbd5e1); }
      .band-pill { font-size: 22px; font-weight: 800; min-width: 56px; text-align: center; padding: 8px 6px; border-radius: 10px; }
      .band-pill.aplus { color: var(--pos, #16a34a); background: var(--pos-bg, #dcfce7); }
      .band-pill.a { color: var(--primary, #4f46e5); background: var(--primary-soft, #eef2ff); }
      .band-pill.b { color: var(--warm, #b45309); background: var(--warm-bg, #fef3c7); }
      .band-pill.c { color: var(--muted, #64748b); background: var(--surface-2, #f1f5f9); }
      .brief-mini { margin-top: 10px; background: var(--surface-2, #f8fafc); border-radius: 10px; padding: 10px 12px; font-size: 13px; line-height: 1.5; }
      .acct-head { display: flex; align-items: center; gap: 12px; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Prioridades de la semana</h1>
        <div class="sub">Tus cuentas con su probabilidad de compra (A+/A/B/C) — las recién descubiertas primero — con decisores e hipótesis para abrir una conversación consultiva.</div>
      </div>
      <div class="spacer"></div>
      <button class="btn" (click)="discover()" [disabled]="discovering">
        @if (discovering) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Buscando… }
        @else { 🔍 Descubrir empresas nuevas }
      </button>
      <button class="btn primary" (click)="prepare()" [disabled]="preparing || loading" style="margin-left:8px">
        @if (preparing) { <span class="spinner" style="width:14px;height:14px;border-width:2px"></span> Preparando… }
        @else { ⚙ Preparar cuentas }
      </button>
      <button class="btn" (click)="load()" [disabled]="loading" style="margin-left:8px">↻</button>
    </div>

    <div class="page">
      @if (notice) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--pos); background:var(--pos-bg); border:1px solid #bbf7d0">✓ {{ notice }}</div>
      }
      <div class="toolbar">
        <input class="input" style="min-width:300px"
          placeholder="Buscar por empresa, dominio, industria o banda…" [(ngModel)]="query" />
        <div class="suggestions">
          @for (f of periods; track f.value) {
            <span class="suggestion" [class.on]="period === f.value" (click)="setPeriod(f.value)">{{ f.label }}</span>
          }
        </div>
        <div class="spacer"></div>
        <span class="muted small">{{ filtered.length }} de {{ items.length }}</span>
      </div>

      <!-- Las cuentas ya contactadas están fuera de la lista por definición:
           esta línea lo dice en voz alta para que nadie las crea perdidas. -->
      @if (contactedHidden || includeContacted) {
        <div class="muted small" style="margin-bottom:12px; display:flex; align-items:center; gap:8px; flex-wrap:wrap">
          @if (includeContacted) {
            <span>Mostrando también las {{ contactedHidden }} cuenta(s) ya contactadas.</span>
          } @else {
            <span>🚫 {{ contactedHidden }} cuenta(s) ya contactadas quedan fuera de estas prioridades.</span>
          }
          <span class="suggestion" (click)="toggleContacted()">
            {{ includeContacted ? 'Ocultarlas' : 'Verlas' }}
          </span>
        </div>
      }

      @if (digest) {
        <div class="summary">
          <div class="pill aplus"><div class="n">{{ digest.totals['A+'] || 0 }}</div><div class="l">A+ · listas</div></div>
          <div class="pill a"><div class="n">{{ digest.totals['A'] || 0 }}</div><div class="l">A · prioritarias</div></div>
          <div class="pill b"><div class="n">{{ digest.totals['B'] || 0 }}</div><div class="l">B · nutrir</div></div>
          <div class="pill"><div class="n">{{ digest.totals['total'] || 0 }}</div><div class="l">cuentas</div></div>
        </div>
      }

      <app-state-block [loading]="loading" [error]="error" [empty]="!loading && !error && !filtered.length"
        [emptyTitle]="emptyTitle" [emptyText]="emptyText">
        @for (it of filtered; track it.company.id) {
          <div class="card acct {{ bandCls(it.company.account_band) }}">
            <div class="bd">
              <div class="acct-head">
                <div class="band-pill {{ bandCls(it.company.account_band) }}">{{ it.company.account_band || '—' }}</div>
                <div style="flex:1; min-width:0">
                  <div>
                    <a [routerLink]="['/companies', it.company.id]" style="font-weight:700; color:inherit; font-size:15px">{{ it.company.name }}</a>
                    <span class="muted small mono" style="margin-left:6px">{{ it.company.domain }}</span>
                    @if (it.band_up) { <span class="badge green" style="margin-left:6px">↑ Subió de banda</span> }
                    @if (it.new_this_week) { <span class="badge blue" style="margin-left:6px">Nueva esta semana</span> }
                  </div>
                  <div class="muted small" style="margin-top:2px">
                    {{ it.company.industry || 'industria s/d' }}
                    · {{ it.company.employee_count !== null ? (it.company.employee_count | number) + ' empl.' : 'tamaño s/d' }}
                    · {{ it.decision_makers }} decisores
                    · score {{ it.company.account_score }}/100
                    @if (it.company.tech_category === 'competitor') { · <span style="color:var(--neg)">usa competencia</span> }
                    @if (it.company.contacted_at) { · <span style="color:var(--pos)">contactada {{ date(it.company.contacted_at) }}</span> }
                  </div>
                </div>
                @if (it.company.contacted_at) {
                  <button class="btn sm" (click)="setContacted(it.company.id, false)" [disabled]="marking === it.company.id"
                    title="Devuélvela a la rotación de prospección">↩ Pendiente</button>
                } @else {
                  <button class="btn sm" (click)="setContacted(it.company.id, true)" [disabled]="marking === it.company.id"
                    title="Sácala de la lista: ya la trabajaste y no debe volver a contarse">
                    @if (marking === it.company.id) { <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> }
                    @else { ✓ Ya la contacté }
                  </button>
                }
                <a class="btn sm primary" [routerLink]="['/companies', it.company.id]">Abrir ficha →</a>
              </div>

              @if (it.company.brief_generated_at) {
                <div class="brief-mini">
                  <div><b>Dolor probable:</b> {{ it.company.pain_hypothesis }}</div>
                  <div style="margin-top:4px"><b>Hipótesis de valor:</b> {{ it.company.value_hypothesis }}</div>
                  @if (it.company.discovery_questions.length) {
                    <div style="margin-top:4px"><b>Preguntas de discovery:</b>
                      <ol style="margin:4px 0 0; padding-left:18px">
                        @for (q of it.company.discovery_questions; track $index) { <li>{{ q }}</li> }
                      </ol>
                    </div>
                  }
                </div>
              } @else {
                <div class="muted small" style="margin-top:8px">Sin brief consultivo aún — ábrela y pulsa "✨ Generar hipótesis" para tener dolor, valor y preguntas listos.</div>
              }
            </div>
          </div>
        }
      </app-state-block>
    </div>
  `,
})
export class PrioritiesPage implements OnInit {
  private api = inject(ApiService);

  items: WeeklyDigestItem[] = [];
  digest: { totals: Record<string, number>; generated_at: string } | null = null;
  loading = true;
  preparing = false;
  discovering = false;
  /** Id de la cuenta que se está marcando (bloquea solo su botón). */
  marking: string | null = null;
  error: string | null = null;
  notice: string | null = null;
  date = fmtDate;

  /** Las ya contactadas salen de la lista; esto permite revisarlas. */
  includeContacted = false;
  contactedHidden = 0;
  /** Guard so the auto-discovery on open fires at most once per visit. */
  private autoDiscovered = false;

  /** Client-side filter: the digest is capped at 50 accounts, so no refetch needed. */
  query = '';

  period = 'all';
  periods = [
    { value: 'all', label: 'Todas' },
    { value: 'week', label: 'Esta semana' },
    { value: '2weeks', label: 'Últimas 2 semanas' },
    { value: 'month', label: 'Este mes' },
  ];

  ngOnInit(): void {
    this.load();
  }

  /** Matches what the row actually shows: name, domain, industry and band. */
  get filtered(): WeeklyDigestItem[] {
    const q = norm(this.query.trim());
    if (!q) return this.items;
    return this.items.filter((it) =>
      [it.company.name, it.company.domain, it.company.industry, it.company.account_band]
        .filter(Boolean)
        .some((v) => norm(v!).includes(q)),
    );
  }

  /**
   * A search that hides every account must say so — an unqualified "Aún sin
   * cuentas" would read as "the pipeline found nothing" when it is just the
   * filter. Built here rather than inline because the copy carries quotes the
   * template expression parser cannot hold.
   */
  get emptyTitle(): string {
    const q = this.query.trim();
    return q ? `Nada coincide con «${q}»` : 'Aún sin cuentas';
  }

  get emptyText(): string {
    if (this.query.trim()) {
      return `Ninguna de tus ${this.items.length} cuentas coincide. Prueba con otro nombre, dominio, industria o banda (A+, A, B, C).`;
    }
    return "Ejecuta el pipeline en 'Empresas calificadas' (o prospecta desde 'Búsqueda inteligente') para poblar tus prioridades.";
  }

  setPeriod(value: string): void {
    if (this.period === value) return;
    this.period = value;
    this.load();
  }

  discover(): void {
    if (this.discovering) return;
    this.discovering = true;
    this.error = null;
    this.notice = null;
    this.api.discoverRegistry().subscribe({
      next: (s) => {
        this.discovering = false;
        this.notice = s.message;
        this.load();
      },
      error: (e) => {
        this.discovering = false;
        this.error = apiError(e);
      },
    });
  }

  prepare(): void {
    this.preparing = true;
    this.error = null;
    this.notice = null;
    this.api.prepareAccounts().subscribe({
      next: (s) => {
        this.preparing = false;
        const up = s.upgrades.length
          ? ` · ${s.upgrades.length} subieron de banda (${s.upgrades.map((u) => u.name).join(', ')})`
          : '';
        this.notice = `Preparé ${s.briefs_generated} briefs de ${s.considered} cuentas${up}.`;
        this.load();
      },
      error: (e) => {
        this.preparing = false;
        this.error = apiError(e);
      },
    });
  }

  load(): void {
    this.loading = true;
    this.error = null;
    this.api.weeklyDigest(50, this.period, this.includeContacted).subscribe({
      next: (d) => {
        this.digest = d;
        this.items = d.items;
        this.contactedHidden = d.totals['contacted'] || 0;
        this.loading = false;
        this.maybeAutoDiscover();
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
      },
    });
  }

  toggleContacted(): void {
    this.includeContacted = !this.includeContacted;
    this.load();
  }

  /**
   * "Ya la contacté" desde la propia lista: la cuenta desaparece de estas
   * prioridades (y del pipeline) sin tener que abrir la ficha.
   */
  setContacted(companyId: string, contacted: boolean): void {
    if (this.marking) return;
    this.marking = companyId;
    this.error = null;
    this.notice = null;
    const req = contacted
      ? this.api.markContacted(companyId)
      : this.api.unmarkContacted(companyId);
    req.subscribe({
      next: (r) => {
        this.marking = null;
        this.notice = r.message;
        this.load();
      },
      error: (e) => {
        this.marking = null;
        this.error = apiError(e);
      },
    });
  }

  /**
   * Keep the weekly list fresh: if opening the page finds NO account discovered
   * this week, surface a new batch from the registry automatically (once), so
   * the AE never lands on last week's accounts with nothing new to work.
   */
  private maybeAutoDiscover(): void {
    if (this.autoDiscovered || this.discovering || this.loading) return;
    if (this.items.some((it) => it.new_this_week)) return;
    this.autoDiscovered = true;
    this.discover();
  }

  bandCls(band: string | null): string {
    const m: Record<string, string> = { 'A+': 'aplus', A: 'a', B: 'b', C: 'c' };
    return m[band || ''] || 'c';
  }
}
