import { Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../core/api.service';
import { Flash } from '../core/flash';
import { Client, ClientImportResult } from '../core/models';
import { fmtDay, fmtMoney, stageLabel } from '../core/sales';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';

/**
 * Clientes actuales: cuentas con las que ya trabajamos. Ninguna búsqueda de
 * prospectos las devuelve (chat, catálogo, Apollo/web, prioridades), pero sus
 * proyectos y seguimiento siguen en la cuenta.
 */
@Component({
  selector: 'app-clients',
  imports: [FormsModule, RouterLink, StateBlock, KpiCard, Icon],
  styles: [
    `
      td.num { font-family: var(--font-display); font-variant-numeric: tabular-nums; }
      td b { font-weight: 600; }
      .drop {
        border: 1.5px dashed var(--border-strong, var(--border));
        border-radius: var(--radius, 10px);
        padding: 18px;
        text-align: center;
        cursor: pointer;
        transition: background 0.15s, border-color 0.15s;
      }
      .drop.over, .drop:hover { background: var(--surface-2, rgba(0, 0, 0, 0.03)); border-color: var(--primary); }
      .drop input { display: none; }
      .tabs-inline { display: flex; gap: 6px; margin-bottom: 12px; flex-wrap: wrap; }
      textarea.input { min-height: 120px; font-family: inherit; resize: vertical; }
      .result { margin-top: 12px; }
      .result ul { margin: 6px 0 0; padding-left: 18px; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Clientes</h1>
        <div class="sub">Empresas con las que ya trabajamos. No aparecen en ninguna búsqueda de prospectos ni en las prioridades.</div>
      </div>
      <div class="actions">
        <button class="btn primary" (click)="toggleForm()"><app-icon name="plus" [size]="15" /> Agregar clientes</button>
      </div>
    </div>
    <div class="page">
      <div class="kpi-grid">
        <app-kpi-card label="Clientes" [value]="clients.length" tone="primary" icon="building" hint="excluidos de las búsquedas" />
        <app-kpi-card label="Con proyectos" [value]="withProjects" tone="info" icon="folder" hint="al menos un proyecto" />
        <app-kpi-card label="Ganado" [value]="money(wonTotal)" tone="pos" icon="trophy" hint="proyectos ganados, en ejecución o entregados" />
      </div>

      @if (formOpen) {
        <div class="card">
          <div class="hd"><h3>Agregar clientes</h3></div>
          <div class="bd">
            <div class="tabs-inline" role="tablist">
              <button class="btn sm" [class.primary]="mode === 'one'" [class.ghost]="mode !== 'one'" role="tab" [attr.aria-selected]="mode === 'one'" (click)="mode = 'one'">Uno a uno</button>
              <button class="btn sm" [class.primary]="mode === 'file'" [class.ghost]="mode !== 'file'" role="tab" [attr.aria-selected]="mode === 'file'" (click)="mode = 'file'">Subir archivo</button>
              <button class="btn sm" [class.primary]="mode === 'text'" [class.ghost]="mode !== 'text'" role="tab" [attr.aria-selected]="mode === 'text'" (click)="mode = 'text'">Pegar lista</button>
            </div>

            @switch (mode) {
              @case ('one') {
                <div class="form-grid">
                  <div class="field span-all">
                    <label for="cl-name">Nombre de la empresa</label>
                    <input id="cl-name" class="input" placeholder="Ej: Banco Pichincha" [(ngModel)]="one.name" (keydown.enter)="addOne()" />
                  </div>
                  <div class="field">
                    <label for="cl-ruc">RUC</label>
                    <input id="cl-ruc" class="input" inputmode="numeric" placeholder="13 dígitos (opcional)" [(ngModel)]="one.ruc" />
                    <div class="muted small">Con el RUC completo los datos del registro SuperCías.</div>
                  </div>
                  <div class="field">
                    <label for="cl-dom">Sitio web</label>
                    <input id="cl-dom" class="input" placeholder="empresa.com (opcional)" [(ngModel)]="one.domain" />
                  </div>
                </div>
                <div class="muted small">Si la empresa ya es una de tus cuentas, se marca como cliente sin duplicarla.</div>
              }
              @case ('file') {
                <label class="drop" [class.over]="dragOver" (dragover)="$event.preventDefault(); dragOver = true"
                  (dragleave)="dragOver = false" (drop)="onDrop($event)">
                  <input type="file" accept=".csv,.txt,.xlsx" (change)="onFile($any($event.target))" />
                  <app-icon name="upload" [size]="22" />
                  <div><b>{{ file ? file.name : 'Arrastra tu archivo aquí o haz clic para elegirlo' }}</b></div>
                  <div class="muted small">CSV o Excel (.xlsx). Columnas reconocidas: nombre / razón social, RUC y sitio web. Basta con la columna del nombre.</div>
                </label>
              }
              @case ('text') {
                <div class="field">
                  <label for="cl-text">Una empresa por línea</label>
                  <textarea id="cl-text" class="input" [(ngModel)]="text"
                    placeholder="Banco Pichincha&#10;Corporación Favorita; 1790016919001; corporacionfavorita.com&#10;…"></textarea>
                  <div class="muted small">Puedes pegar directamente desde Excel. RUC y sitio web son opcionales, separados por coma, punto y coma o tabulación.</div>
                </div>
              }
            }

            @if (lastImport) {
              <div class="result alert" [class.warn]="lastImport.errors.length" [class.success]="!lastImport.errors.length">
                <b>{{ lastImport.message }}</b>
                @if (lastImport.errors.length) {
                  <ul>
                    @for (e of lastImport.errors.slice(0, 8); track $index) { <li>{{ e }}</li> }
                  </ul>
                }
              </div>
            }
          </div>
          <div class="ft">
            <div class="spacer"></div>
            <button class="btn ghost" (click)="formOpen = false">Cerrar</button>
            <button class="btn primary" (click)="submit()" [disabled]="saving || !canSubmit">
              {{ saving ? 'Guardando…' : mode === 'one' ? 'Agregar cliente' : 'Cargar clientes' }}
            </button>
          </div>
        </div>
      }

      <div class="row sm">
        <input class="input" style="max-width: 320px" type="search" placeholder="Buscar cliente, RUC o sitio…"
          aria-label="Buscar cliente" [(ngModel)]="search" />
      </div>

      <app-state-block [loading]="loading" [error]="loadError" [empty]="!loading && !filtered.length" [skeleton]="5"
        [emptyTitle]="clients.length ? 'Ningún cliente coincide' : 'Aún no tienes clientes cargados'"
        [emptyText]="clients.length ? 'Prueba con otro texto.' : 'Agrega las empresas con las que ya trabajas para que no vuelvan a salir como prospectos. Una cuenta también pasa a cliente al ganar uno de sus proyectos.'"
        [emptyArt]="clients.length ? 'search' : 'folder'" [ctaLabel]="clients.length ? '' : 'Agregar clientes'" (cta)="formOpen = true">
        <div class="table-wrap">
          <table class="tbl static">
            <thead>
              <tr><th>Cliente</th><th>RUC</th><th>Etapa</th><th class="num">Proyectos</th><th class="num">Ganado</th><th>Cliente desde</th><th class="actions"></th></tr>
            </thead>
            <tbody>
              @for (c of filtered; track c.company_id) {
                <tr [class.flash]="flash.has(c.company_id)">
                  <td style="min-width: 220px">
                    <a [routerLink]="['/companies', c.company_id]"><b>{{ c.name }}</b></a>
                    @if (c.domain) { <div class="muted small">{{ c.domain }}</div> }
                  </td>
                  <td>{{ c.ruc || '—' }}</td>
                  <td>{{ stage(c.sales_stage) }}</td>
                  <td class="num">
                    @if (c.projects) {
                      <a [routerLink]="['/companies', c.company_id]" [queryParams]="{ tab: 'seguimiento' }">{{ c.projects }}</a>
                    } @else { 0 }
                  </td>
                  <td class="num">{{ c.won_amount ? money(c.won_amount) : '—' }}</td>
                  <td>{{ day(c.client_since) }}</td>
                  <td class="actions">
                    <button type="button" class="btn ghost icon sm" title="Nuevo proyecto" aria-label="Nuevo proyecto para {{ c.name }}"
                      (click)="newProject(c)"><app-icon name="folder" [size]="15" /></button>
                    <button type="button" class="btn ghost icon sm" title="Quitar de clientes" aria-label="Quitar {{ c.name }} de clientes"
                      (click)="unmark(c)"><app-icon name="x" [size]="15" /></button>
                  </td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      </app-state-block>
    </div>
  `,
})
export class ClientsPage implements OnInit, OnDestroy {
  private api = inject(ApiService);
  private toast = inject(ToastService);
  private router = inject(Router);
  private alive = true;
  flash = new Flash();

  clients: Client[] = [];
  loading = true;
  loadError: string | null = null;
  search = '';

  formOpen = false;
  mode: 'one' | 'file' | 'text' = 'one';
  one = { name: '', ruc: '', domain: '' };
  file: File | null = null;
  text = '';
  dragOver = false;
  saving = false;
  lastImport: ClientImportResult | null = null;

  money = (n: number) => fmtMoney(n);
  day = fmtDay;
  stage = stageLabel;

  ngOnInit(): void {
    this.load();
  }

  ngOnDestroy(): void {
    this.alive = false;
    this.flash.clear();
  }

  private load(flashIds: string[] = []): void {
    this.api.listClients().subscribe({
      next: (c) => {
        if (!this.alive) return;
        this.clients = c;
        this.loading = false;
        this.flash.mark(...flashIds);
      },
      error: (e) => {
        this.loadError = apiError(e);
        this.loading = false;
      },
    });
  }

  get filtered(): Client[] {
    const q = this.search.trim().toLowerCase();
    if (!q) return this.clients;
    return this.clients.filter((c) => `${c.name} ${c.ruc ?? ''} ${c.domain ?? ''}`.toLowerCase().includes(q));
  }
  get withProjects(): number {
    return this.clients.filter((c) => c.projects > 0).length;
  }
  get wonTotal(): number {
    return this.clients.reduce((n, c) => n + (c.won_amount || 0), 0);
  }
  get canSubmit(): boolean {
    if (this.mode === 'one') return !!(this.one.name.trim() || this.one.ruc.trim() || this.one.domain.trim());
    if (this.mode === 'file') return !!this.file;
    return !!this.text.trim();
  }

  toggleForm(): void {
    this.formOpen = !this.formOpen;
    this.lastImport = null;
  }

  onFile(input: HTMLInputElement): void {
    this.file = input.files?.[0] ?? null;
    this.lastImport = null;
  }
  onDrop(ev: DragEvent): void {
    ev.preventDefault();
    this.dragOver = false;
    this.file = ev.dataTransfer?.files?.[0] ?? null;
    this.lastImport = null;
  }

  submit(): void {
    if (this.mode === 'one') return this.addOne();
    const req = this.mode === 'file' && this.file ? this.api.importClientsFile(this.file) : this.api.importClientsText(this.text);
    this.saving = true;
    req.subscribe({
      next: (r) => {
        this.saving = false;
        this.lastImport = r;
        if (r.created + r.marked > 0) {
          this.toast.success(r.message);
          this.file = null;
          this.text = '';
        } else if (!r.errors.length) {
          this.toast.info(r.message);
        }
        this.load();
      },
      error: (e) => {
        this.saving = false;
        this.toast.error(`No se pudo cargar la lista: ${apiError(e)}`);
      },
    });
  }

  addOne(): void {
    if (!this.canSubmit || this.saving) return;
    this.saving = true;
    this.api
      .addClient({ name: this.one.name.trim(), ruc: this.one.ruc.trim() || null, domain: this.one.domain.trim() || null })
      .subscribe({
        next: (r) => {
          this.saving = false;
          const msg = {
            created: `"${r.client.name}" agregado como cliente`,
            marked: `"${r.client.name}" ya era una cuenta: ahora es cliente`,
            already: `"${r.client.name}" ya estaba en tus clientes`,
          }[r.status];
          this.toast.success(msg);
          this.one = { name: '', ruc: '', domain: '' };
          this.load([r.client.company_id]);
        },
        error: (e) => {
          this.saving = false;
          this.toast.error(`No se pudo agregar el cliente: ${apiError(e)}`);
        },
      });
  }

  newProject(c: Client): void {
    this.router.navigate(['/proyectos'], { queryParams: { cuenta: c.company_id, nombre: c.name } });
  }

  unmark(c: Client): void {
    this.clients = this.clients.filter((x) => x.company_id !== c.company_id);
    this.api.unmarkClient(c.company_id).subscribe({
      next: () =>
        this.toast.success(`"${c.name}" ya no es cliente: vuelve a aparecer en las búsquedas`),
      error: (e) => {
        this.toast.error(`No se pudo quitar "${c.name}": ${apiError(e)}`);
        this.load();
      },
    });
  }
}
