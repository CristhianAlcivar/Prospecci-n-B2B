import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { IntegrationField, IntegrationGroup, IntegrationTest, Integrations } from '../core/models';
import { ToastService } from '../core/toast.service';
import { apiError, fmtDate } from '../core/util';
import { Icon } from './icon';
import { StateBlock } from './state-block';

/**
 * Integraciones (Apollo, OpenAI, Claude, búsqueda web…) editables desde la
 * vista. Solo admin. Las claves nunca llegan completas al navegador: se ven
 * enmascaradas y se reemplazan escribiendo una nueva. Guardar aplica en
 * caliente; vaciar un campo vuelve al valor del .env.
 */
@Component({
  selector: 'app-integrations-panel',
  imports: [FormsModule, Icon, StateBlock],
  template: `
    <div class="card">
      <div class="hd">
        <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="zap" /></span>
        <h3>Integraciones y claves</h3>
        <div class="spacer"></div>
        @if (dirtyCount) {
          <button class="btn sm ghost" (click)="discard()" [disabled]="saving">Descartar</button>
          <button class="btn sm primary" (click)="save()" [disabled]="saving">
            @if (saving) { <span class="spinner xs"></span> Guardando… } @else { Guardar {{ dirtyCount }} cambio(s) }
          </button>
        }
      </div>
      <div class="bd">
        <div class="help mb-3">
          Lo que guardes aquí manda sobre el archivo <code>.env</code> y se aplica al instante, sin reiniciar.
          Las claves se guardan <b>cifradas</b> y nunca se vuelven a mostrar completas. Deja un campo vacío
          para volver al valor del <code>.env</code>.
        </div>
        <app-state-block [loading]="loading" [error]="error" [skeleton]="4">
          @if (data) {
            <div class="integ-groups">
              @for (g of data.groups; track g.key) {
                <section class="integ-group">
                  <div class="ig-hd">
                    <div>
                      <h4>{{ g.label }}</h4>
                      <div class="small muted">{{ g.description }}</div>
                    </div>
                    @if (g.test) {
                      <button class="btn sm" (click)="test(g)" [disabled]="testing === g.key || !!dirtyIn(g)"
                        [title]="dirtyIn(g) ? 'Guarda los cambios antes de probar' : 'Llamada de solo lectura: no gasta créditos'">
                        @if (testing === g.key) { <span class="spinner xs"></span> Probando… } @else { <app-icon name="check-circle" [size]="13" /> Probar conexión }
                      </button>
                    }
                  </div>
                  @if (tests[g.key]; as t) {
                    <div class="alert {{ t.ok ? 'success' : 'error' }} sm mb-2"><div>{{ t.message }}</div></div>
                  }
                  @for (f of fieldsOf(g); track f.key) {
                    <div class="ig-field">
                      <label [for]="'if-' + f.key">{{ f.label }}
                        <span class="badge {{ sourceTone(f) }}" [title]="sourceTitle(f)">{{ sourceLabel(f) }}</span>
                      </label>
                      @switch (f.kind) {
                        @case ('secret') {
                          @if (editingSecret[f.key]) {
                            <div class="input-row">
                              <input class="input" type="password" autocomplete="new-password" [id]="'if-' + f.key"
                                [placeholder]="f.placeholder || 'Pega la nueva clave'" [(ngModel)]="draft[f.key]" />
                              <button class="btn sm ghost" (click)="cancelSecret(f)">Cancelar</button>
                            </div>
                          } @else {
                            <div class="input-row">
                              <span class="mono secret-val">{{ f.value || 'sin clave' }}</span>
                              <button class="btn sm" (click)="editSecret(f)">{{ f.value ? 'Cambiar' : 'Agregar' }}</button>
                              @if (f.source === 'vista') {
                                <button class="btn sm ghost" (click)="clear(f)" title="Borrar la de la vista y volver a la del .env">Quitar</button>
                              }
                            </div>
                          }
                        }
                        @case ('select') {
                          <select class="select" [id]="'if-' + f.key" [(ngModel)]="draft[f.key]">
                            <option [ngValue]="null">— {{ envLabel(f) }} —</option>
                            @for (o of f.options; track o) { <option [ngValue]="o">{{ o }}</option> }
                          </select>
                        }
                        @case ('bool') {
                          <select class="select" [id]="'if-' + f.key" [(ngModel)]="draft[f.key]">
                            <option [ngValue]="null">— {{ envLabel(f) }} —</option>
                            <option ngValue="true">Sí</option>
                            <option ngValue="false">No</option>
                          </select>
                        }
                        @case ('routes') {
                          <textarea class="input mono" rows="2" [id]="'if-' + f.key" [placeholder]="hint(f)"
                            [(ngModel)]="draft[f.key]"></textarea>
                        }
                        @default {
                          <input class="input" [class.mono]="f.kind === 'url'" [id]="'if-' + f.key"
                            [type]="f.kind === 'url' ? 'url' : f.kind === 'int' ? 'number' : 'text'" [placeholder]="hint(f)" [(ngModel)]="draft[f.key]" />
                        }
                      }
                      @if (f.help) { <div class="small muted mt-1">{{ f.help }}</div> }
                      @if (f.updated_at) { <div class="tiny muted mt-1">Guardado {{ date(f.updated_at) }} por {{ f.updated_by }}</div> }
                    </div>
                  }
                </section>
              }
            </div>
          }
        </app-state-block>
      </div>
    </div>
  `,
  styles: [`
    .integ-groups { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(320px, 100%), 1fr)); gap: var(--sp-4); }
    .integ-group {
      border: 1px solid var(--border); border-radius: var(--radius); padding: var(--sp-4); background: var(--surface);
      box-shadow: var(--shadow-xs); min-width: 0;
      transition: border-color var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease);
    }
    .integ-group:hover, .integ-group:focus-within { border-color: var(--border-strong); box-shadow: var(--shadow); }
    .ig-hd { display: flex; justify-content: space-between; align-items: flex-start; gap: var(--sp-3); margin-bottom: var(--sp-2); flex-wrap: wrap; }
    .ig-hd > div { min-width: 0; flex: 1 1 160px; }
    .ig-hd h4 { margin: 0 0 2px; font: 600 var(--fs-base) var(--font-display); }
    .ig-field { margin-top: var(--sp-3); }
    .ig-field label { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; font-size: var(--fs-sm); font-weight: 500; color: var(--text); margin-bottom: 4px; }
    .ig-field label .badge { font-size: var(--fs-xs); font-weight: 500; }
    .secret-val {
      flex: 1; min-width: 0; overflow-wrap: anywhere; color: var(--text-2); font-size: var(--fs-sm);
      background: var(--surface-2); border: 1px solid var(--border); border-radius: var(--radius-md); padding: 8px 10px;
    }
    .tiny { font-size: var(--fs-xs); }
    .alert.sm { padding: 6px 10px; font-size: var(--fs-sm); }
  `],
})
export class IntegrationsPanel implements OnInit {
  private api = inject(ApiService);
  private toast = inject(ToastService);

  data: Integrations | null = null;
  loading = true;
  error: string | null = null;
  saving = false;
  testing: string | null = null;
  tests: Record<string, IntegrationTest> = {};
  date = fmtDate;

  /** Valor editado por campo; para no secretos parte del valor guardado en la vista. */
  draft: Record<string, string | null> = {};
  private initial: Record<string, string | null> = {};
  editingSecret: Record<string, boolean> = {};
  /** Secretos que el usuario pidió quitar (volver al .env). */
  private cleared = new Set<string>();

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.api.integrations().subscribe({
      next: (d) => this.set(d),
      error: (e) => {
        this.loading = false;
        this.error = apiError(e);
      },
    });
  }

  private set(d: Integrations): void {
    this.data = d;
    this.loading = false;
    this.draft = {};
    this.initial = {};
    this.editingSecret = {};
    this.cleared.clear();
    for (const f of d.fields) {
      // Solo lo que vino de la vista es editable "tal cual"; lo del .env se
      // muestra como placeholder de origen, no se copia al formulario.
      const v = f.kind === 'secret' ? null : f.source === 'vista' ? f.value : null;
      this.draft[f.key] = v;
      this.initial[f.key] = v;
    }
  }

  fieldsOf(g: IntegrationGroup): IntegrationField[] {
    return this.data?.fields.filter((f) => f.group === g.key) ?? [];
  }

  private changes(): Record<string, string | boolean | null> {
    const out: Record<string, string | boolean | null> = {};
    for (const f of this.data?.fields ?? []) {
      if (f.kind === 'secret') {
        if (this.cleared.has(f.key)) out[f.key] = null;
        else if (this.editingSecret[f.key] && (this.draft[f.key] ?? '').trim()) out[f.key] = this.draft[f.key]!.trim();
        continue;
      }
      const now = (this.draft[f.key] ?? '').toString().trim() || null;
      if (now !== (this.initial[f.key] ?? null)) out[f.key] = now;
    }
    return out;
  }

  get dirtyCount(): number {
    return Object.keys(this.changes()).length;
  }
  dirtyIn(g: IntegrationGroup): number {
    const keys = new Set(this.fieldsOf(g).map((f) => f.key));
    return Object.keys(this.changes()).filter((k) => keys.has(k)).length;
  }

  editSecret(f: IntegrationField): void {
    this.cleared.delete(f.key);
    this.editingSecret[f.key] = true;
    this.draft[f.key] = '';
  }
  cancelSecret(f: IntegrationField): void {
    this.editingSecret[f.key] = false;
    this.draft[f.key] = null;
  }
  clear(f: IntegrationField): void {
    this.editingSecret[f.key] = false;
    this.cleared.add(f.key);
    this.save();
  }
  discard(): void {
    if (this.data) this.set(this.data);
  }

  save(): void {
    const values = this.changes();
    if (!Object.keys(values).length || this.saving) return;
    this.saving = true;
    this.api.saveIntegrations(values).subscribe({
      next: (d) => {
        this.saving = false;
        this.set(d);
        this.tests = {};
        this.toast.success('Integraciones guardadas y aplicadas.');
      },
      error: (e) => {
        this.saving = false;
        this.cleared.clear();
        this.toast.error(`No se guardó: ${apiError(e)}`);
      },
    });
  }

  test(g: IntegrationGroup): void {
    if (!g.test) return;
    this.testing = g.key;
    this.api.testIntegration(g.test).subscribe({
      next: (t) => {
        this.testing = null;
        this.tests = { ...this.tests, [g.key]: t };
      },
      error: (e) => {
        this.testing = null;
        this.toast.error(apiError(e));
      },
    });
  }

  sourceLabel(f: IntegrationField): string {
    return f.source === 'vista' ? 'desde la vista' : f.source === 'env' ? '.env / por defecto' : 'sin configurar';
  }
  /** Lo que se usa si el campo queda vacío: el valor del .env (o por defecto). */
  hint(f: IntegrationField): string {
    return f.source === 'env' && f.value ? `${f.value}  (del .env)` : f.placeholder;
  }
  envLabel(f: IntegrationField): string {
    if (f.source !== 'env' || !f.value) return 'valor del .env';
    const v = f.kind === 'bool' ? (f.value === 'true' ? 'Sí' : 'No') : f.value;
    return `valor del .env: ${v}`;
  }
  sourceTone(f: IntegrationField): string {
    return f.source === 'vista' ? 'green' : f.source === 'env' ? 'info' : 'gray';
  }
  sourceTitle(f: IntegrationField): string {
    if (f.source === 'env') return `Valor actual del .env: ${f.value ?? ''}`;
    return f.source === 'vista' ? 'Guardado aquí: manda sobre el .env' : 'Ni la vista ni el .env lo definen';
  }
}
