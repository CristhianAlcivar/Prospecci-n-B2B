import {
  AfterViewInit,
  Component,
  ElementRef,
  EventEmitter,
  Input,
  OnDestroy,
  Output,
  ViewChild,
} from '@angular/core';
import { RouterLink } from '@angular/router';

import { AccountCard } from '../../core/models';
import { stageBadge, stageLabel } from '../../core/sales';
import { AccountSalesPanel } from '../../shared/account-sales-panel';

/**
 * Panel lateral sobre el tablero con el seguimiento completo de UNA cuenta.
 * Gestiona el foco: lo toma al abrir, lo encierra mientras está abierto y lo
 * devuelve al elemento que lo abrió al cerrarse. Escape lo cierra el padre.
 */
@Component({
  selector: 'app-account-drawer',
  imports: [RouterLink, AccountSalesPanel],
  template: `
    <div class="drawer-scrim" (click)="close.emit()"></div>
    <aside #panel class="drawer wide acc-drawer" role="dialog" aria-modal="true" aria-labelledby="acc-drawer-title"
      tabindex="-1" (keydown)="trap($event)">
      <div class="dhd">
        <div class="min-0 grow">
          <h2 id="acc-drawer-title" class="break">{{ card?.name || 'Cuenta' }}</h2>
          @if (card; as c) {
            <div class="row sm mt-1">
              <span class="badge {{ badge(c.sales_stage) }}"><span class="dot" aria-hidden="true"></span>{{ label(c.sales_stage) }}</span>
              <span class="muted small truncate">{{ c.industry || c.domain }}</span>
            </div>
          }
          <a class="link small mt-2 inline" [routerLink]="['/companies', companyId]" [queryParams]="{ tab: 'seguimiento' }">
            Abrir ficha completa →</a>
        </div>
        <button #closeBtn type="button" class="close" aria-label="Cerrar panel" title="Cerrar (Esc)" (click)="close.emit()">×</button>
      </div>
      <div class="dbd">
        <app-account-sales-panel [companyId]="companyId" [compact]="true" [focusRequest]="focusRequest"
          (accountChange)="accountChange.emit($event)" />
      </div>
    </aside>
  `,
  styles: [
    `
      .acc-drawer { width: min(720px, 94vw); background: var(--bg); }
      .acc-drawer h2 { font-family: var(--font-display); font-weight: 700; font-size: var(--fs-lg); }
      .acc-drawer .dhd { background: var(--surface); }
      .acc-drawer:focus { outline: none; }
      .inline { display: inline-block; }
      @media (max-width: 900px) {
        .acc-drawer { width: 100vw; max-width: 100vw; }
        .acc-drawer .dbd { padding: 14px; }
        .acc-drawer .dhd { padding: 14px; }
      }
    `,
  ],
})
export class AccountDrawer implements AfterViewInit, OnDestroy {
  @Input({ required: true }) companyId = '';
  @Input() card: AccountCard | null = null;
  @Input() focusRequest: { target: 'actividad' | 'paso' } | null = null;

  @Output() close = new EventEmitter<void>();
  @Output() accountChange = new EventEmitter<AccountCard>();

  @ViewChild('panel') panelEl!: ElementRef<HTMLElement>;
  @ViewChild('closeBtn') closeBtn!: ElementRef<HTMLButtonElement>;
  @ViewChild(AccountSalesPanel) sales?: AccountSalesPanel;

  label = stageLabel;
  badge = stageBadge;
  private opener: HTMLElement | null =
    typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null;

  ngAfterViewInit(): void {
    // Sin petición de foco concreta, el foco va al botón de cerrar (primer control).
    if (!this.focusRequest) setTimeout(() => this.closeBtn?.nativeElement.focus());
  }

  ngOnDestroy(): void {
    const el = this.opener;
    if (el && el !== document.body && el.isConnected) el.focus({ preventScroll: true });
  }

  /** Refresca el panel (p. ej. tras completar un paso o mover la etapa desde el tablero). */
  refresh(): void {
    this.sales?.load(true);
  }

  /** Mantiene el Tab dentro del panel mientras está abierto. */
  trap(ev: KeyboardEvent): void {
    if (ev.key !== 'Tab') return;
    const root = this.panelEl.nativeElement;
    const items = Array.from(
      root.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ),
    ).filter((e) => e.offsetParent !== null);
    if (!items.length) return;
    const first = items[0];
    const last = items[items.length - 1];
    const active = document.activeElement;
    if (ev.shiftKey && (active === first || active === root)) {
      ev.preventDefault();
      last.focus();
    } else if (!ev.shiftKey && active === last) {
      ev.preventDefault();
      first.focus();
    }
  }
}
