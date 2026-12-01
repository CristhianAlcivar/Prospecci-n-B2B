import {
  AfterViewInit,
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  OnDestroy,
  computed,
  inject,
  input,
  output,
  signal,
  viewChild,
} from '@angular/core';
import { toObservable, takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Router } from '@angular/router';
import { catchError, debounceTime, distinctUntilChanged, map, of, startWith, switchMap } from 'rxjs';

import { ApiService } from '../core/api.service';
import { EcCompany, TargetCompany } from '../core/models';

export interface PaletteLink {
  path: string;
  label: string;
  group: string;
}

type RowKind = 'page' | 'own' | 'registry';

interface Row {
  id: string;
  kind: RowKind;
  title: string;
  hint: string;
  link: string[];
}

interface Section {
  key: RowKind;
  title: string;
  rows: Row[];
}

const MIN_CHARS = 2;
const DEBOUNCE_MS = 250;

/** Minúsculas sin acentos, para comparar "investigacion" con "Investigación". */
export function normalize(s: string): string {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
}

/** Accesos directos que contienen todas las palabras de la consulta (nombre o grupo). */
export function filterPages(pages: PaletteLink[], query: string): PaletteLink[] {
  const words = normalize(query).split(/\s+/).filter(Boolean);
  if (!words.length) return pages;
  return pages.filter((p) => {
    const hay = normalize(`${p.label} ${p.group}`);
    return words.every((w) => hay.includes(w));
  });
}

type Fetched<T> = { loading: boolean; items: T[]; failed: boolean };
const idle = { loading: false, items: [], failed: false };

/**
 * Buscador global (Ctrl/Cmd+K). Diálogo modal con foco atrapado: busca con debounce en
 * cuentas propias y en el registro de Ecuador (peticiones obsoletas canceladas con
 * switchMap) y filtra los accesos directos a páginas. Teclado: flechas, Inicio/Fin,
 * Enter, Escape. Al cerrar devuelve el foco a quien lo tenía.
 */
@Component({
  selector: 'app-command-palette',
  changeDetection: ChangeDetectionStrategy.OnPush,
  host: { '(document:keydown.escape)': 'close()' },
  template: `
    <div class="cp-backdrop" (mousedown)="close()"></div>
    <div
      #dialog
      class="cp-dialog"
      role="dialog"
      aria-modal="true"
      aria-label="Buscador global"
      (keydown)="onDialogKey($event)"
    >
      <div class="cp-field">
        <svg class="cp-ico" viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
        <input
          #field
          class="cp-input"
          type="text"
          role="combobox"
          autocomplete="off"
          spellcheck="false"
          placeholder="Buscar cuentas, empresas del registro o páginas…"
          aria-label="Buscar"
          aria-autocomplete="list"
          aria-controls="cp-list"
          [attr.aria-expanded]="rows().length > 0"
          [attr.aria-activedescendant]="activeId()"
          [value]="query()"
          (input)="onInput($any($event.target).value)"
          (keydown)="onInputKey($event)"
        />
        <kbd class="cp-kbd" aria-hidden="true">Esc</kbd>
      </div>

      <div class="cp-body">
        <div id="cp-list" role="listbox" aria-label="Resultados">
          @for (sec of sections(); track sec.key) {
            <div role="group" [attr.aria-labelledby]="'cp-h-' + sec.key">
              <div class="cp-head" [id]="'cp-h-' + sec.key">{{ sec.title }}</div>
              @for (r of sec.rows; track r.id) {
                <div
                  class="cp-row"
                  role="option"
                  [id]="r.id"
                  [class.active]="r.id === activeId()"
                  [attr.aria-selected]="r.id === activeId()"
                  (mousemove)="hover(r.id)"
                  (click)="go(r)"
                >
                  <span class="cp-title">{{ r.title }}</span>
                  <span class="cp-hint">{{ r.hint }}</span>
                  <span class="cp-tag" [attr.data-kind]="r.kind">{{ tag(r.kind) }}</span>
                </div>
              }
            </div>
          }
        </div>

        @if (searching()) {
          <div class="cp-state"><span class="cp-spin" aria-hidden="true"></span>Buscando{{ slowRegistry() ? ' en el registro de Ecuador (puede tardar unos segundos)' : '' }}…</div>
        }
        @if (!searching() && short()) {
          <div class="cp-state">Escribe al menos {{ min }} letras para buscar cuentas y empresas.</div>
        }
        @if (empty()) {
          <div class="cp-state">Sin resultados para «{{ query().trim() }}».</div>
        }
        @if (failedNote()) {
          <div class="cp-state cp-warn">{{ failedNote() }}</div>
        }
      </div>

      <div class="cp-foot" aria-hidden="true">
        <span><kbd class="cp-kbd">↑</kbd><kbd class="cp-kbd">↓</kbd> moverse</span>
        <span><kbd class="cp-kbd">Enter</kbd> abrir</span>
        <span><kbd class="cp-kbd">Esc</kbd> cerrar</span>
      </div>
      <div class="cp-sr" role="status" aria-live="polite">{{ announce() }}</div>
    </div>
  `,
  styles: `
    :host {
      position: fixed;
      inset: 0;
      z-index: 90;
      display: grid;
      justify-items: center;
      align-items: start;
      padding: 12vh 16px 16px;
    }
    .cp-backdrop {
      position: absolute;
      inset: 0;
      background: color-mix(in srgb, var(--text) 32%, transparent);
      backdrop-filter: blur(4px);
      -webkit-backdrop-filter: blur(4px);
      animation: cp-fade var(--dur-fast) var(--ease) both;
    }
    .cp-dialog {
      position: relative;
      width: min(640px, 100%);
      max-height: min(560px, 76vh);
      display: flex;
      flex-direction: column;
      background: var(--glass);
      backdrop-filter: saturate(1.6) blur(20px);
      -webkit-backdrop-filter: saturate(1.6) blur(20px);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      box-shadow: var(--shadow-lg);
      overflow: hidden;
      animation: cp-pop var(--dur-in) var(--ease-out) both;
    }
    .cp-field {
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 0 18px;
      border-bottom: 1px solid var(--border);
    }
    .cp-ico {
      width: 20px;
      height: 20px;
      flex-shrink: 0;
      fill: none;
      stroke: var(--ai-ink);
      stroke-width: 1.8;
      stroke-linecap: round;
    }
    .cp-input {
      flex: 1;
      min-width: 0;
      height: 60px;
      border: 0;
      background: transparent;
      color: var(--text);
      font: 500 var(--fs-lg) var(--font);
      outline: none;
    }
    .cp-input::placeholder {
      color: var(--muted-2);
    }
    .cp-field:focus-within {
      box-shadow: inset 0 -2px 0 var(--ai);
    }
    .cp-kbd {
      display: inline-block;
      min-width: 20px;
      padding: 1px 6px;
      margin-right: 4px;
      text-align: center;
      font: 500 var(--fs-xs) / 1.6 var(--font-mono);
      color: var(--muted);
      background: var(--surface-2);
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
    }
    .cp-body {
      overflow-y: auto;
      padding: 6px 8px 8px;
      min-height: 0;
    }
    .cp-head {
      padding: 10px 8px 4px;
      font: 500 var(--fs-xs) / 1.4 var(--font-mono);
      text-transform: uppercase;
      letter-spacing: 0.1em;
      color: var(--muted);
    }
    .cp-row {
      display: flex;
      align-items: baseline;
      gap: 10px;
      padding: 8px 10px;
      border-radius: var(--radius-md);
      cursor: pointer;
      transition: background var(--dur-fast) var(--ease);
    }
    .cp-row.active {
      background: var(--brand-soft);
      box-shadow: inset 0 0 0 1px var(--brand-border);
    }
    .cp-title {
      font-weight: 500;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .cp-hint {
      flex: 1;
      min-width: 0;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      color: var(--muted);
      font-size: var(--fs-sm);
    }
    .cp-tag {
      flex-shrink: 0;
      padding: 1px 7px;
      border-radius: var(--radius-pill);
      font: 500 var(--fs-xs) / 1.6 var(--font-mono);
      letter-spacing: 0.04em;
      color: var(--muted);
      background: var(--surface-3);
    }
    .cp-tag[data-kind='own'] {
      color: var(--ai-ink);
      background: var(--ai-soft);
    }
    .cp-tag[data-kind='registry'] {
      color: var(--pos);
      background: color-mix(in srgb, var(--pos) 12%, transparent);
    }
    .cp-state {
      display: flex;
      align-items: center;
      gap: 8px;
      padding: 12px 10px;
      color: var(--muted);
      font-size: var(--fs-sm);
    }
    .cp-warn {
      color: var(--warn);
    }
    .cp-spin {
      width: 14px;
      height: 14px;
      border-radius: 50%;
      border: 2px solid var(--border-strong);
      border-top-color: var(--ai);
      animation: cp-rot 0.7s linear infinite;
    }
    .cp-foot {
      display: flex;
      gap: 16px;
      padding: 8px 14px;
      border-top: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--muted);
      font-size: var(--fs-xs);
    }
    .cp-sr {
      position: absolute;
      width: 1px;
      height: 1px;
      overflow: hidden;
      clip-path: inset(50%);
      white-space: nowrap;
    }
    @keyframes cp-fade {
      from { opacity: 0; }
    }
    @keyframes cp-pop {
      from { opacity: 0; transform: translateY(-6px) scale(0.985); }
    }
    @keyframes cp-rot {
      to { transform: rotate(360deg); }
    }
    @media (max-width: 640px) {
      :host { padding-top: 56px; }
      .cp-foot { display: none; }
    }
    @media (prefers-reduced-motion: reduce) {
      .cp-backdrop, .cp-dialog { animation: none; }
      .cp-spin { animation-duration: 1.6s; }
    }
  `,
})
export class CommandPalette implements AfterViewInit, OnDestroy {
  private api = inject(ApiService);
  private router = inject(Router);

  /** Páginas del menú, para los accesos directos. */
  readonly pages = input.required<PaletteLink[]>();
  readonly closed = output<void>();

  protected readonly min = MIN_CHARS;
  protected query = signal('');
  private activeKey = signal<string | null>(null);

  private field = viewChild.required<ElementRef<HTMLInputElement>>('field');
  private dialog = viewChild.required<ElementRef<HTMLElement>>('dialog');
  private opener = typeof document !== 'undefined' ? (document.activeElement as HTMLElement | null) : null;

  private term$ = toObservable(this.query).pipe(
    map((q) => q.trim()),
    debounceTime(DEBOUNCE_MS),
    distinctUntilChanged(),
  );

  private own = signal<Fetched<TargetCompany>>(idle);
  private registry = signal<Fetched<EcCompany>>(idle);

  constructor() {
    this.term$
      .pipe(
        switchMap((q) =>
          q.length < MIN_CHARS
            ? of<Fetched<TargetCompany>>(idle)
            : this.api.listCompanies({ search: q, limit: 5 }).pipe(
                map((items) => ({ loading: false, items, failed: false })),
                catchError(() => of<Fetched<TargetCompany>>({ loading: false, items: [], failed: true })),
                startWith<Fetched<TargetCompany>>({ loading: true, items: [], failed: false }),
              ),
        ),
        takeUntilDestroyed(),
      )
      .subscribe((v) => this.own.set(v));

    this.term$
      .pipe(
        switchMap((q) =>
          q.length < MIN_CHARS
            ? of<Fetched<EcCompany>>(idle)
            : this.api.listEcCompanies({ q, limit: 6 }).pipe(
                map((r) => ({ loading: false, items: r.items, failed: false })),
                catchError(() => of<Fetched<EcCompany>>({ loading: false, items: [], failed: true })),
                startWith<Fetched<EcCompany>>({ loading: true, items: [], failed: false }),
              ),
        ),
        takeUntilDestroyed(),
      )
      .subscribe((v) => this.registry.set(v));
  }

  protected sections = computed<Section[]>(() => {
    const q = this.query().trim();
    const out: Section[] = [];
    const pages = filterPages(this.pages(), q).slice(0, q ? 6 : 99);
    if (pages.length) {
      out.push({
        key: 'page',
        title: 'Ir a',
        rows: pages.map((p, i) => ({
          id: `cp-page-${i}`,
          kind: 'page',
          title: p.label,
          hint: p.group,
          link: [p.path],
        })),
      });
    }
    const own = this.own().items;
    if (q.length >= MIN_CHARS && own.length) {
      out.push({
        key: 'own',
        title: 'Mis cuentas',
        rows: own.map((c) => ({
          id: `cp-own-${c.id}`,
          kind: 'own',
          title: c.name,
          hint: [c.domain, c.industry].filter(Boolean).join(' · '),
          link: ['/companies', c.id],
        })),
      });
    }
    const reg = this.registry().items;
    if (q.length >= MIN_CHARS && reg.length) {
      out.push({
        key: 'registry',
        title: 'Registro de Ecuador',
        rows: reg.map((c) => ({
          id: `cp-reg-${c.ruc}`,
          kind: 'registry',
          title: c.name,
          hint: [c.ruc, c.province].filter(Boolean).join(' · '),
          link: ['/buscar', c.ruc],
        })),
      });
    }
    return out;
  });

  protected rows = computed(() => this.sections().flatMap((s) => s.rows));
  protected activeId = computed(() => {
    const rows = this.rows();
    const k = this.activeKey();
    return (rows.find((r) => r.id === k) ?? rows[0])?.id ?? null;
  });

  private typing = computed(() => this.query().trim() !== '' && this.query().trim().length >= MIN_CHARS);
  protected searching = computed(() => this.typing() && (this.own().loading || this.registry().loading || this.pendingDebounce()));
  protected slowRegistry = computed(() => this.registry().loading);
  protected short = computed(() => {
    const n = this.query().trim().length;
    return n > 0 && n < MIN_CHARS;
  });
  protected empty = computed(() => this.typing() && !this.searching() && this.rows().length === 0);
  protected failedNote = computed(() => {
    if (!this.typing() || this.searching()) return '';
    const o = this.own().failed;
    const r = this.registry().failed;
    if (o && r) return 'No se pudo consultar el servidor. Revisa tu conexión.';
    if (r) return 'El registro de Ecuador no respondió; se muestran solo tus cuentas.';
    if (o) return 'No se pudieron consultar tus cuentas; se muestra solo el registro.';
    return '';
  });
  protected announce = computed(() => {
    if (this.searching()) return 'Buscando';
    if (!this.query().trim()) return '';
    const n = this.rows().length;
    return n === 0 ? 'Sin resultados' : `${n} ${n === 1 ? 'resultado' : 'resultados'}`;
  });

  // Entre teclear y que salte el debounce todavía no hay "loading": se cubre con este flag.
  private pending = signal(false);
  private pendingDebounce = this.pending.asReadonly();
  private pendingTimer: ReturnType<typeof setTimeout> | null = null;

  ngAfterViewInit(): void {
    this.field().nativeElement.focus();
  }

  ngOnDestroy(): void {
    if (this.pendingTimer) clearTimeout(this.pendingTimer);
    // Devuelve el foco a quien abrió la paleta (si sigue en el documento).
    const o = this.opener;
    if (o && o.isConnected && typeof o.focus === 'function') o.focus();
  }

  protected tag(kind: RowKind): string {
    return kind === 'page' ? 'PÁGINA' : kind === 'own' ? 'CUENTA' : 'REGISTRO';
  }

  protected onInput(value: string): void {
    this.query.set(value);
    this.activeKey.set(null);
    this.pending.set(value.trim().length >= MIN_CHARS);
    if (this.pendingTimer) clearTimeout(this.pendingTimer);
    this.pendingTimer = setTimeout(() => this.pending.set(false), DEBOUNCE_MS + 20);
  }

  protected hover(id: string): void {
    if (this.activeKey() !== id) this.activeKey.set(id);
  }

  protected onInputKey(e: KeyboardEvent): void {
    const rows = this.rows();
    if (!rows.length && e.key !== 'Escape') return;
    const i = Math.max(0, rows.findIndex((r) => r.id === this.activeId()));
    let next = -1;
    if (e.key === 'ArrowDown') next = (i + 1) % rows.length;
    else if (e.key === 'ArrowUp') next = (i - 1 + rows.length) % rows.length;
    else if (e.key === 'Home' && e.ctrlKey) next = 0;
    else if (e.key === 'End' && e.ctrlKey) next = rows.length - 1;
    else if (e.key === 'Enter') {
      e.preventDefault();
      this.go(rows[i]);
      return;
    }
    if (next >= 0) {
      e.preventDefault();
      this.activeKey.set(rows[next].id);
      queueMicrotask(() => document.getElementById(rows[next].id)?.scrollIntoView({ block: 'nearest' }));
    }
  }

  /** Foco atrapado: Tab cicla dentro del diálogo (aquí solo hay el campo como foco real). */
  protected onDialogKey(e: KeyboardEvent): void {
    if (e.key !== 'Tab') return;
    const f = this.dialog().nativeElement.querySelectorAll<HTMLElement>('input, button, [tabindex="0"]');
    if (!f.length) return;
    const first = f[0];
    const last = f[f.length - 1];
    const cur = document.activeElement;
    if (e.shiftKey && cur === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (cur === last || !this.dialog().nativeElement.contains(cur))) {
      e.preventDefault();
      first.focus();
    }
  }

  protected go(row: Row | undefined): void {
    if (!row) return;
    this.opener = null; // la navegación decide el foco; no lo devolvemos al botón
    void this.router.navigate(row.link);
    this.closed.emit();
  }

  close(): void {
    this.closed.emit();
  }
}
