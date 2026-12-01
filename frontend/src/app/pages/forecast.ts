import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { AuthService } from '../core/auth.service';
import { Forecast, ForecastLine, SalesProject } from '../core/models';
import { fmtDay, fmtMoney, projectBadge, projectStatusLabel } from '../core/sales';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';

const MONTHS = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'];
type Kind = 'month' | 'quarter' | 'year';

/** Clave del período que contiene `day` (YYYY-MM-DD) para cada vista. */
function periodOf(kind: Kind, day: string): string {
  const [y, m] = day.split('-').map(Number);
  if (kind === 'year') return String(y);
  if (kind === 'quarter') return `${y}-Q${Math.floor((m - 1) / 3) + 1}`;
  return `${y}-${String(m).padStart(2, '0')}`;
}

/**
 * Forecast y metas: cuánto se ha ganado frente a la meta del período y cuánto
 * se espera cerrar (pipeline ponderado por probabilidad), por responsable y por mes.
 * Las metas son mensuales y solo las edita un administrador, en la vista de mes.
 */
@Component({
  selector: 'app-forecast',
  imports: [FormsModule, RouterLink, KpiCard, StateBlock],
  styles: [
    `
      .period { display: inline-flex; align-items: center; gap: 6px; }
      .period b { font-family: var(--font-display); font-weight: 600; min-width: 150px; text-align: center; text-transform: capitalize; }
      .bars { display: grid; gap: 10px; }
      .bars .lbl { display: flex; justify-content: space-between; font-size: var(--fs-xs); margin-bottom: 4px; }
      .bars .lbl b, .bars .lbl span:last-child { font-family: var(--font-display); font-variant-numeric: tabular-nums; }
      .target-input { width: 120px; text-align: right; }
      td .meter { min-width: 90px; }
      .pct { font-variant-numeric: tabular-nums; font-family: var(--font-display); font-size: var(--fs-xs); }
      .meter { height: 8px; background: var(--chart-grid); }
      td.num, th.num { font-family: var(--font-display); font-variant-numeric: tabular-nums; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Forecast y metas</h1>
        <div class="sub">
          Ganado frente a la meta y lo que se espera cerrar: cada oportunidad abierta pesa según su probabilidad
          ({{ probHint }}).
        </div>
      </div>
      <div class="actions">
        <div class="segmented" role="group" aria-label="Tipo de período">
          @for (k of kinds; track k.key) {
            <button type="button" [class.on]="kind === k.key" (click)="setKind(k.key)">{{ k.label }}</button>
          }
        </div>
        <span class="period">
          <button type="button" class="btn ghost sm" aria-label="Período anterior" [disabled]="!data" (click)="go(data!.period.previous)">‹</button>
          <b>{{ label }}</b>
          <button type="button" class="btn ghost sm" aria-label="Período siguiente" [disabled]="!data" (click)="go(data!.period.next)">›</button>
        </span>
      </div>
    </div>

    <div class="page">
      <app-state-block [loading]="loading && !data" [error]="loadError" [empty]="false" [skeleton]="4">
        @if (data; as f) {
          <div class="kpi-grid">
            <app-kpi-card label="Meta" [value]="money(f.team.target)" tone="primary" icon="target"
              [hint]="f.team.target ? 'suma de metas mensuales' : 'sin metas en el período'" />
            <app-kpi-card label="Ganado" [value]="money(f.team.won)" tone="pos" icon="trophy"
              [trend]="pct(f.team.attainment)" trendTone="pos" [hint]="f.team.won_count + ' cerrados'" />
            <app-kpi-card label="Pronóstico" [value]="money(f.team.forecast)" tone="info" icon="trend-up"
              [trend]="pct(f.team.forecast_attainment)" trendTone="info" hint="ganado + ponderado" />
            <app-kpi-card label="Brecha" [value]="money(f.team.gap)" [tone]="f.team.gap > 0 ? 'warn' : 'pos'" icon="zap"
              [hint]="f.team.target ? 'falta ganar para la meta' : '—'" />
            <app-kpi-card label="Tasa de cierre" [value]="pct(f.team.win_rate) || '—'" tone="neutral" icon="check-circle"
              [hint]="f.team.won_count + ' ganados · ' + f.team.lost_count + ' perdidos'" />
          </div>

          @if (f.team.target > 0) {
            <div class="card pad bars">
              <div>
                <div class="lbl"><span>Ganado</span><span class="pct">{{ money(f.team.won) }} de {{ money(f.team.target) }} · {{ pct(f.team.attainment) }}</span></div>
                <div class="meter pos"><i [style.width.%]="bar(f.team.attainment)"></i></div>
              </div>
              <div>
                <div class="lbl"><span>Pronóstico</span><span class="pct">{{ money(f.team.forecast) }} · {{ pct(f.team.forecast_attainment) }}</span></div>
                <div class="meter {{ tone(f.team.forecast_attainment) }}"><i [style.width.%]="bar(f.team.forecast_attainment)"></i></div>
              </div>
              <div>
                <div class="lbl"><span>Mejor caso (todo lo abierto se gana)</span><span class="pct">{{ money(f.team.best_case) }}</span></div>
                <div class="meter"><i [style.width.%]="bar(f.team.target ? f.team.best_case / f.team.target : null)"></i></div>
              </div>
            </div>
          }

          @if (f.slipped.length || f.undated_count) {
            <div class="alert">
              <div>
                @if (f.slipped.length) {
                  <b>{{ f.slipped.length }} oportunidad{{ f.slipped.length === 1 ? '' : 'es' }} con el cierre estimado vencido</b>
                  ({{ money(sum(f.slipped)) }}): actualiza su fecha para que el forecast de los próximos meses sea realista.
                }
                @if (f.undated_count) {
                  {{ f.slipped.length ? ' Además, ' : '' }}<b>{{ f.undated_count }} sin fecha de cierre</b> ({{ money(f.undated_amount) }}) quedan fuera del forecast.
                }
                <a routerLink="/proyectos">Revisar proyectos</a>
              </div>
            </div>
          }

          <div class="card">
            <div class="hd">
              <h3>Por responsable</h3>
              <span class="sub">
                @if (canEdit) { Escribe la meta y pulsa Enter (vacío o 0 la borra). }
                @else if (isAdmin) { Las metas se editan en la vista de mes. }
                @else { Solo un administrador puede fijar metas. }
              </span>
            </div>
            <div class="table-wrap">
              <table class="tbl static">
                <thead>
                  <tr>
                    <th>Responsable</th><th class="num">Meta</th><th class="num">Ganado</th><th class="num">Ponderado</th>
                    <th class="num">Pronóstico</th><th>Cumplimiento</th><th class="num">Brecha</th><th class="num">Abiertas</th>
                  </tr>
                </thead>
                <tbody>
                  @for (o of f.owners; track o.owner) {
                    <tr>
                      <td><b>{{ o.owner || 'Sin responsable' }}</b></td>
                      <td class="num">
                        @if (canEdit && o.owner) {
                          <input class="input sm target-input" type="number" min="0" step="any" [attr.aria-label]="'Meta de ' + o.owner"
                            [value]="o.target || ''" [disabled]="savingOwner === o.owner"
                            (keydown.enter)="$any($event.target).blur()" (change)="saveTarget(o, $any($event.target))" />
                        } @else {
                          {{ o.target ? money(o.target) : '—' }}
                        }
                      </td>
                      <td class="num">{{ money(o.won) }}</td>
                      <td class="num">{{ money(o.weighted) }}</td>
                      <td class="num"><b>{{ money(o.forecast) }}</b></td>
                      <td>
                        @if (o.target) {
                          <div class="meter {{ tone(o.forecast_attainment) }}" [title]="'Pronóstico ' + pct(o.forecast_attainment)">
                            <i [style.width.%]="bar(o.attainment)"></i>
                          </div>
                          <span class="pct muted">{{ pct(o.attainment) }} ganado · {{ pct(o.forecast_attainment) }} prev.</span>
                        } @else { <span class="muted small">sin meta</span> }
                      </td>
                      <td class="num">{{ o.target ? money(o.gap) : '—' }}</td>
                      <td class="num">{{ o.open_count }}</td>
                    </tr>
                  } @empty {
                    <tr><td colspan="8" class="muted">Nada en este período.</td></tr>
                  }
                </tbody>
              </table>
            </div>
          </div>

          @if (f.months.length > 1) {
            <div class="card">
              <div class="hd"><h3>Por mes</h3></div>
              <div class="table-wrap">
                <table class="tbl static">
                  <thead><tr><th>Mes</th><th class="num">Meta</th><th class="num">Ganado</th><th class="num">Ponderado</th><th>Avance</th></tr></thead>
                  <tbody>
                    @for (m of f.months; track m.month) {
                      <tr>
                        <td style="text-transform: capitalize">
                          <a href="" (click)="$event.preventDefault(); kind = 'month'; go(m.year + '-' + pad(m.month))">{{ monthName(m.month) }}</a>
                        </td>
                        <td class="num">{{ m.target ? money(m.target) : '—' }}</td>
                        <td class="num">{{ money(m.won) }}</td>
                        <td class="num">{{ money(m.weighted) }}</td>
                        <td>
                          @if (m.target) {
                            <div class="meter {{ tone((m.won + m.weighted) / m.target) }}"><i [style.width.%]="bar(m.won / m.target)"></i></div>
                          }
                        </td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            </div>
          }

          <div class="card">
            <div class="hd"><h3>Oportunidades que cierran en el período</h3><span class="sub">ordenadas por monto ponderado</span></div>
            <div class="table-wrap">
              <table class="tbl static">
                <thead>
                  <tr><th>Proyecto</th><th>Cuenta</th><th>Responsable</th><th>Estado</th><th class="num">Monto</th><th class="num">Prob.</th><th class="num">Ponderado</th><th>Cierre</th></tr>
                </thead>
                <tbody>
                  @for (p of f.deals; track p.id) {
                    <tr class="tone-stripe {{ badge(p.status) }}">
                      <td><b>{{ p.name }}</b></td>
                      <td><a [routerLink]="['/companies', p.company_id]" [queryParams]="{ tab: 'seguimiento' }">{{ p.company_name }}</a></td>
                      <td>{{ p.owner || '—' }}</td>
                      <td>{{ statusLabel(p.status) }}</td>
                      <td class="num">{{ money(p.amount, p.currency) }}</td>
                      <td class="num" [title]="p.probability === null ? 'Probabilidad por defecto del estado' : 'Probabilidad ajustada'">
                        {{ p.win_probability }}%{{ p.probability === null ? '' : '*' }}
                      </td>
                      <td class="num">{{ money(((p.amount ?? 0) * p.win_probability) / 100, p.currency) }}</td>
                      <td>{{ day(p.expected_close_date) }}</td>
                    </tr>
                  } @empty {
                    <tr><td colspan="8" class="muted">Ninguna oportunidad abierta tiene su cierre estimado en este período.</td></tr>
                  }
                </tbody>
              </table>
            </div>
          </div>

          @if (f.slipped.length) {
            <div class="card">
              <div class="hd"><h3>Cierres vencidos</h3><span class="sub">abiertas con la fecha estimada ya pasada</span></div>
              <div class="table-wrap">
                <table class="tbl static">
                  <thead><tr><th>Proyecto</th><th>Cuenta</th><th>Responsable</th><th>Estado</th><th class="num">Monto</th><th>Cierre estimado</th></tr></thead>
                  <tbody>
                    @for (p of f.slipped; track p.id) {
                      <tr class="tone-stripe warn">
                        <td><b>{{ p.name }}</b></td>
                        <td><a [routerLink]="['/companies', p.company_id]" [queryParams]="{ tab: 'seguimiento' }">{{ p.company_name }}</a></td>
                        <td>{{ p.owner || '—' }}</td>
                        <td>{{ statusLabel(p.status) }}</td>
                        <td class="num">{{ money(p.amount, p.currency) }}</td>
                        <td>{{ day(p.expected_close_date) }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            </div>
          }

          <div class="muted small">
            Ticket medio ganado: {{ f.avg_won_deal === null ? '—' : money(f.avg_won_deal) }} ·
            Ciclo medio de venta: {{ f.avg_cycle_days === null ? '—' : round(f.avg_cycle_days) + ' días' }} ·
            Los montos se suman sin conversión de moneda.
          </div>
        }
      </app-state-block>
    </div>
  `,
})
export class ForecastPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private auth = inject(AuthService);
  private toast = inject(ToastService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private alive = true;

  kinds: { key: Kind; label: string }[] = [
    { key: 'month', label: 'Mes' },
    { key: 'quarter', label: 'Trimestre' },
    { key: 'year', label: 'Año' },
  ];
  kind: Kind = 'month';
  data: Forecast | null = null;
  loading = true;
  loadError: string | null = null;
  savingOwner: string | null = null;

  readonly isAdmin = this.auth.isAdmin();
  money = fmtMoney;
  day = fmtDay;
  badge = projectBadge;
  statusLabel = projectStatusLabel;

  get canEdit(): boolean {
    return this.isAdmin && this.data?.period.kind === 'month';
  }

  get probHint(): string {
    const d = this.data?.default_probabilities ?? { oportunidad: 10, propuesta: 40, negociacion: 70 };
    return `por defecto: oportunidad ${d['oportunidad']} %, propuesta ${d['propuesta']} %, negociación ${d['negociacion']} %; se ajusta en cada proyecto`;
  }

  get label(): string {
    const p = this.data?.period;
    if (!p) return '…';
    const [y, rest] = p.key.split('-');
    if (p.kind === 'year') return y;
    if (p.kind === 'quarter') return `${rest} ${y}`;
    return `${MONTHS[Number(rest) - 1]} ${y}`;
  }

  ngOnInit(): void {
    const period = this.route.snapshot.queryParamMap.get('period') ?? '';
    if (/^\d{4}$/.test(period)) this.kind = 'year';
    else if (/Q/i.test(period)) this.kind = 'quarter';
    this.load(period || undefined);
  }

  ngOnDestroy(): void {
    this.alive = false;
  }

  setKind(kind: Kind): void {
    if (kind === this.kind) return;
    this.kind = kind;
    // Mantiene el punto de referencia: el inicio del período visible (o hoy).
    this.go(periodOf(kind, this.data?.period.start ?? new Date().toISOString().slice(0, 10)));
  }

  go(period: string): void {
    void this.router.navigate([], { queryParams: { period }, replaceUrl: true });
    this.load(period);
  }

  private load(period?: string): void {
    this.loading = true;
    this.api.salesForecast(period).subscribe({
      next: (f) => {
        if (!this.alive) return;
        this.data = f;
        this.kind = f.period.kind;
        this.loading = false;
        this.loadError = null;
      },
      error: (e) => {
        this.loading = false;
        this.loadError = apiError(e);
      },
    });
  }

  saveTarget(o: ForecastLine, el: HTMLInputElement): void {
    const p = this.data?.period;
    if (!p || p.kind !== 'month') return;
    const raw = el.value.trim();
    const amount = raw === '' ? null : Number(raw);
    if (amount !== null && (!isFinite(amount) || amount < 0)) {
      this.toast.error('La meta debe ser un número positivo.');
      el.value = o.target ? String(o.target) : '';
      return;
    }
    if ((amount ?? 0) === o.target) return;
    const [year, month] = p.key.split('-').map(Number);
    this.savingOwner = o.owner;
    this.api.setSalesTarget({ owner: o.owner, year, month, amount }).subscribe({
      next: () => {
        this.savingOwner = null;
        this.toast.success(amount ? `Meta de ${o.owner}: ${fmtMoney(amount)}` : `Meta de ${o.owner} eliminada`);
        this.load(p.key);
      },
      error: (e) => {
        this.savingOwner = null;
        el.value = o.target ? String(o.target) : '';
        this.toast.error(`No se pudo guardar la meta: ${apiError(e)}`);
      },
    });
  }

  // --- formato --------------------------------------------------------
  pct(ratio: number | null | undefined): string {
    return ratio === null || ratio === undefined ? '' : `${Math.round(ratio * 100)} %`;
  }
  bar(ratio: number | null | undefined): number {
    return ratio ? Math.max(0, Math.min(100, ratio * 100)) : 0;
  }
  /** Color según cuánto de la meta cubre el pronóstico. */
  tone(ratio: number | null | undefined): string {
    if (ratio === null || ratio === undefined) return '';
    return ratio >= 1 ? 'pos' : ratio >= 0.7 ? 'warn' : 'neg';
  }
  sum(list: SalesProject[]): number {
    return list.reduce((n, p) => n + (p.amount ?? 0), 0);
  }
  monthName(m: number): string {
    return MONTHS[m - 1];
  }
  round(n: number): number {
    return Math.round(n);
  }
  pad(m: number): string {
    return String(m).padStart(2, '0');
  }
}
