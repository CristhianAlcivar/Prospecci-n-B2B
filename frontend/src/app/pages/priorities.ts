import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { Flash } from '../core/flash';
import { LiveCountsService } from '../core/live-counts.service';
import { WeeklyDigestItem } from '../core/models';
import { ToastService } from '../core/toast.service';
import { apiError, fmtDate } from '../core/util';
import { bandClass } from '../core/tones';
import { Icon } from '../shared/icon';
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
  imports: [FormsModule, RouterLink, StateBlock, DecimalPipe, Icon],
  styles: [
    `
      /* Tarjeta de cuenta: el filete izquierdo y la pastilla codifican la banda (band-* de core/tones.ts). */
      .acct { border-left: 4px solid var(--tone-solid, var(--border-strong)); border-radius: var(--radius); box-shadow: var(--shadow-xs); transition: box-shadow var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease); }
      .acct:hover { box-shadow: var(--shadow-md); }
      .acct-main { flex: 1 1 200px; min-width: 0; }
      .acct-name:hover { color: var(--primary); }
      .band-pill {
        flex-shrink: 0; min-width: 56px; padding: var(--sp-2); text-align: center;
        font-family: var(--font-display); font-size: var(--fs-xl); font-weight: 700; line-height: 1.2; border-radius: var(--radius-md);
        color: var(--tone, var(--muted)); background: var(--tone-bg, var(--surface-3));
        box-shadow: inset 0 0 0 1px var(--tone-border, var(--border));
      }
      .brief { font-size: var(--fs-sm); }
      .acct-name { font-family: var(--font-display); }
      .acct-meta { font-variant-numeric: tabular-nums; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Prioridades de la semana</h1>
        <div class="sub">Tus cuentas con su probabilidad de compra (A+/A/B/C) — las recién descubiertas primero — con decisores e hipótesis para abrir una conversación consultiva.</div>
      </div>
      <div class="actions">
        <button class="btn icon" (click)="load()" [disabled]="loading" title="Recargar" aria-label="Recargar"><app-icon name="refresh" /></button>
        <button class="btn" (click)="discover()" [disabled]="discovering">
          @if (discovering) { <span class="spinner"></span> Buscando… }
          @else { <app-icon name="search" /> Descubrir empresas nuevas }
        </button>
        <button class="btn primary" (click)="prepare()" [disabled]="preparing || loading">
          @if (preparing) { <span class="spinner"></span> Preparando… }
          @else { <app-icon name="settings" /> Preparar cuentas }
        </button>
      </div>
    </div>

    <div class="page">
      @if (digest) {
        <div class="stat-row">
          <div class="stat pos"><div class="n">{{ digest.totals['A+'] || 0 }}</div><div class="l">A+ · listas</div></div>
          <div class="stat primary"><div class="n">{{ digest.totals['A'] || 0 }}</div><div class="l">A · prioritarias</div></div>
          <div class="stat warn"><div class="n">{{ digest.totals['B'] || 0 }}</div><div class="l">B · nutrir</div></div>
          <div class="stat"><div class="n">{{ digest.totals['total'] || 0 }}</div><div class="l">cuentas</div></div>
        </div>
      }

      <div class="toolbar">
        <input class="input search"
          placeholder="Buscar por empresa, dominio, industria o banda…" [(ngModel)]="query" />
        <div class="filter-group">
          <span class="filter-label">Periodo</span>
          <div class="chips">
            @for (f of periods; track f.value) {
              <span class="chip" [class.on]="period === f.value" (click)="setPeriod(f.value)">{{ f.label }}</span>
            }
          </div>
        </div>
        <span class="count">{{ filtered.length }} de {{ items.length }}</span>
      </div>

      <!-- Las cuentas ya contactadas están fuera de la lista por definición:
           esta línea lo dice en voz alta para que nadie las crea perdidas. -->
      @if (contactedHidden || includeContacted) {
        <div class="alert sm">
          <div>
            @if (includeContacted) {
              <span>Mostrando también las {{ contactedHidden }} cuenta(s) ya contactadas.</span>
            } @else {
              <span>{{ contactedHidden }} cuenta(s) ya contactadas quedan fuera de estas prioridades.</span>
            }
          </div>
          <button type="button" class="btn sm" (click)="toggleContacted()">
            {{ includeContacted ? 'Ocultarlas' : 'Verlas' }}
          </button>
        </div>
      }

      <app-state-block [loading]="loading" [error]="error" [empty]="!loading && !error && !filtered.length"
        [emptyTitle]="emptyTitle" [emptyText]="emptyText">
        <div class="stack md">
          @for (it of filtered; track it.company.id) {
            <div class="card acct {{ bandCls(it.company.account_band) }}" [class.flash]="flash.has(it.company.id)">
              <div class="bd">
                <div class="row">
                  <div class="band-pill {{ bandCls(it.company.account_band) }}">{{ it.company.account_band || '—' }}</div>
                  <div class="acct-main">
                    <div class="row sm">
                      <a class="acct-name fw-600 text-md" [routerLink]="['/companies', it.company.id]">{{ it.company.name }}</a>
                      <span class="muted small mono">{{ it.company.domain }}</span>
                      @if (it.band_up) { <span class="badge tone-pos"><app-icon name="arrow-up" [size]="11" />Subió de banda</span> }
                      @if (it.new_this_week) { <span class="badge blue">Nueva esta semana</span> }
                    </div>
                    <div class="muted small mt-1 acct-meta">
                      {{ it.company.industry || 'industria s/d' }}
                      · {{ it.company.employee_count !== null ? (it.company.employee_count | number) + ' empl.' : 'tamaño s/d' }}
                      · {{ it.decision_makers }} decisores
                      · score {{ it.company.account_score }}/100
                      @if (it.company.tech_category === 'competitor') { · <span class="text-neg">usa competencia</span> }
                      @if (it.company.contacted_at) { · <span class="text-pos">contactada {{ date(it.company.contacted_at) }}</span> }
                    </div>
                  </div>
                  <div class="actions">
                    @if (it.company.contacted_at) {
                      <button class="btn sm" (click)="setContacted(it.company.id, false)" [disabled]="marking === it.company.id"
                        title="Devuélvela a la rotación de prospección"><app-icon name="refresh" [size]="14" /> Pendiente</button>
                    } @else {
                      <button class="btn sm" (click)="setContacted(it.company.id, true)" [disabled]="marking === it.company.id"
                        title="Sácala de la lista: ya la trabajaste y no debe volver a contarse">
                        @if (marking === it.company.id) { <span class="spinner"></span> }
                        @else { ✓ Ya la contacté }
                      </button>
                    }
                    <a class="btn sm primary" [routerLink]="['/companies', it.company.id]">Abrir ficha →</a>
                  </div>
                </div>

                @if (it.company.brief_generated_at) {
                  <div class="box ai brief stack sm mt-3">
                    <div class="row xs"><span class="badge ai"><app-icon name="sparkles" [size]="11" />IA</span><span class="muted small">Brief consultivo</span></div>
                    <div><b>Dolor probable:</b> {{ it.company.pain_hypothesis }}</div>
                    <div><b>Hipótesis de valor:</b> {{ it.company.value_hypothesis }}</div>
                    @if (it.company.discovery_questions.length) {
                      <div><b>Preguntas de discovery:</b>
                        <ol class="bullets">
                          @for (q of it.company.discovery_questions; track $index) { <li>{{ q }}</li> }
                        </ol>
                      </div>
                    }
                  </div>
                } @else {
                  <div class="muted small mt-3">Sin brief consultivo aún — ábrela y pulsa "Generar hipótesis" para tener dolor, valor y preguntas listos.</div>
                }
              </div>
            </div>
          }
        </div>
      </app-state-block>
    </div>
  `,
})
export class PrioritiesPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private live = inject(LiveCountsService);
  /** Destello de la cuenta recién cambiada (clave = id de la empresa). */
  flash = new Flash();

  items: WeeklyDigestItem[] = [];
  digest: { totals: Record<string, number>; generated_at: string } | null = null;
  loading = true;
  preparing = false;
  discovering = false;
  /** Id de la cuenta que se está marcando (bloquea solo su botón). */
  marking: string | null = null;
  /** Solo fallos al CARGAR la lista (los de las acciones van en aviso, sin tapar la lista). */
  error: string | null = null;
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

  ngOnDestroy(): void {
    this.flash.clear();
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
    this.api.discoverRegistry().subscribe({
      next: (s) => {
        this.discovering = false;
        if (s.discovered > 0) this.toast.success(s.message);
        else this.toast.info(s.message || 'No hay empresas nuevas que descubrir ahora.');
        this.live.refresh(true);
        this.load();
      },
      error: (e) => {
        this.discovering = false;
        this.toast.error(`No se pudieron descubrir empresas: ${apiError(e)}`);
      },
    });
  }

  prepare(): void {
    this.preparing = true;
    this.api.prepareAccounts().subscribe({
      next: (s) => {
        this.preparing = false;
        const up = s.upgrades.length
          ? ` · ${s.upgrades.length} subieron de banda (${s.upgrades.map((u) => u.name).join(', ')})`
          : '';
        this.toast.success(`Preparé ${s.briefs_generated} briefs de ${s.considered} cuentas${up}.`);
        this.live.refresh(true); // cambian las bandas (contador A+)
        this.load(s.upgrades.map((u) => u.company_id));
      },
      error: (e) => {
        this.preparing = false;
        this.toast.error(`No se pudieron preparar las cuentas: ${apiError(e)}`);
      },
    });
  }

  /** `flashIds`: cuentas que destellan al llegar (las que subieron de banda, la devuelta a pendientes). */
  load(flashIds: string[] = []): void {
    this.loading = true;
    this.error = null;
    this.api.weeklyDigest(50, this.period, this.includeContacted).subscribe({
      next: (d) => {
        this.digest = d;
        this.items = d.items;
        this.contactedHidden = d.totals['contacted'] || 0;
        this.loading = false;
        this.flash.mark(...flashIds);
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
  /**
   * Sin "Deshacer" a propósito: marcar mueve la cuenta a Contacto (con su
   * cambio de etapa en el historial) y desmarcar no la devuelve; desmarcar
   * borra la fecha, el canal y la nota del contacto, que volver a marcar no restaura.
   */
  setContacted(companyId: string, contacted: boolean): void {
    if (this.marking) return;
    this.marking = companyId;
    const name = this.items.find((it) => it.company.id === companyId)?.company.name ?? 'Cuenta';
    const req = contacted
      ? this.api.markContacted(companyId)
      : this.api.unmarkContacted(companyId);
    req.subscribe({
      next: () => {
        this.marking = null;
        this.toast.success(
          contacted ? `${name} marcada como contactada · sale de Prioridades` : `${name} vuelve a pendientes`,
        );
        this.live.refresh(true);
        this.load(contacted ? [] : [companyId]);
      },
      error: (e) => {
        this.marking = null;
        this.toast.error(`No se pudo ${contacted ? 'marcar' : 'desmarcar'} ${name}: ${apiError(e)}`);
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

  /** Color de banda: una sola definición para toda la app (core/tones.ts). */
  bandCls(band: string | null): string {
    return bandClass(band);
  }
}
