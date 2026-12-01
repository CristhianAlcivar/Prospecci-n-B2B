import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { AuthService, AuthUser } from '../core/auth.service';
import { Health, WhatsAppStatus } from '../core/models';
import { avatarClass } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError } from '../core/util';
import { Icon } from '../shared/icon';
import { StateBlock } from '../shared/state-block';
import { IntegrationsPanel } from '../shared/integrations-panel';

@Component({
  selector: 'app-settings',
  imports: [StateBlock, FormsModule, Icon, IntegrationsPanel],
  template: `
    <div class="topbar">
      <div>
        <h1>Configuración</h1>
        <div class="sub">Proveedores e integraciones, WhatsApp, usuarios del equipo y contexto comercial.</div>
      </div>
    </div>

    <div class="page medium">
      <app-state-block [loading]="loading" [error]="error" [skeleton]="5">
        <div class="stack">
          <div class="grid cols-2">
            <div class="card">
              <div class="hd"><span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="settings" /></span><h3>Proveedores</h3></div>
              <div class="bd stack md">
                <dl class="dl">
                  <dt>Entorno</dt><dd><span class="badge tone-primary">{{ health?.environment }}</span></dd>
                  <dt>Modelo de lenguaje</dt><dd><span class="badge ai">{{ health?.llm_provider }}</span></dd>
                  <dt>Vector store</dt><dd><span class="tag">{{ health?.vector_store }}</span></dd>
                  <dt>Crawler</dt><dd><span class="tag">{{ health?.crawler_provider }}</span></dd>
                  <dt>Estado de la API</dt><dd><span class="badge {{ health?.status === 'ok' ? 'tone-pos' : 'tone-warn' }}"><span class="dot"></span>{{ health?.status === 'ok' ? 'Operativa' : health?.status }}</span></dd>
                </dl>
                <div class="help">
                  Los proveedores son adapters reemplazables. Las claves y modelos de Apollo, OpenAI, Claude
                  y la búsqueda web se configuran en <b>Integraciones y claves</b> (administradores) o en el <code>.env</code>.
                </div>
              </div>
            </div>

            <div class="card">
              <div class="hd"><span class="tone-chip stage-contacto" aria-hidden="true"><app-icon name="message" /></span><h3>WhatsApp <span class="badge tone-warn">experimental</span></h3></div>
              <div class="bd stack md">
                @if (wa) {
                  <dl class="dl">
                    <dt>Habilitado</dt><dd>@if (wa.enabled) { <span class="badge tone-pos"><app-icon name="check" [size]="12" />Sí</span> } @else { <span class="badge tone-neutral">No</span> }</dd>
                    <dt>Conectado</dt><dd>@if (wa.connected) { <span class="badge tone-pos"><app-icon name="check" [size]="12" />Sí</span> } @else { <span class="badge tone-neutral">No</span> }</dd>
                    <dt>Proveedor</dt><dd>{{ wa.provider }}</dd>
                  </dl>
                  <div class="muted small">{{ wa.detail }}</div>
                  <div class="row sm">
                    <button class="btn" (click)="pair()" [disabled]="pairing">
                      @if (pairing) { <span class="spinner"></span> Emparejando… } @else { <app-icon name="refresh" /> Emparejar (QR) }
                    </button>
                  </div>
                }
                <div class="help">
                  Opt-in, sesión/QR propios del usuario y <b>aprobación humana</b> antes de enviar.
                  El agente solo sugiere; nunca envía en masa.
                </div>
              </div>
            </div>
          </div>

          @if (isAdmin) {
            <app-integrations-panel />
          }

          @if (isAdmin) {
            <div class="card">
              <div class="hd">
                <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="users" /></span>
                <h3>Usuarios del equipo @if (users.length) { <span class="badge gray">{{ users.length }}</span> }</h3>
              </div>
              <div class="bd">
                <div class="stack">
                  <p class="muted small m-0">
                    Da de alta y administra a los comerciales de tu empresa. Comparten los mismos
                    leads, perfiles y base de conocimiento. Solo un administrador puede gestionarlos.
                  </p>

                  @if (users.length) {
                    <div class="table-wrap">
                      <table class="tbl static">
                        <thead>
                          <tr><th>Nombre</th><th>Email</th><th>Rol</th><th>Estado</th><th class="actions"></th></tr>
                        </thead>
                        <tbody>
                          @for (u of users; track u.id) {
                            <tr [class.selected]="editing === u">
                              <td>
                                <div class="row sm nowrap">
                                  <span class="avatar sm round {{ avatar(u.full_name) }}" aria-hidden="true">{{ u.full_name.slice(0, 1) }}</span>
                                  <span class="cell-name">{{ u.full_name }}</span>
                                </div>
                              </td>
                              <td class="cell-sub">{{ u.email }}</td>
                              <td>
                                <span class="badge {{ u.role === 'admin' ? 'tone-primary' : 'tone-info' }}">
                                  {{ u.role === 'admin' ? 'Administrador' : 'Comercial' }}
                                </span>
                              </td>
                              <td>
                                <span class="badge {{ u.is_active ? 'tone-pos' : 'tone-neutral' }}"><span class="dot"></span>
                                  {{ u.is_active ? 'Activo' : 'Inactivo' }}
                                </span>
                              </td>
                              <td class="actions">
                                <button class="btn sm" type="button" (click)="startEdit(u)"><app-icon name="edit" [size]="13" /> Editar</button>
                              </td>
                            </tr>
                          }
                        </tbody>
                      </table>
                    </div>
                  }

                  @if (editing) {
                    <form class="box accent" (ngSubmit)="saveEdit()">
                      <div class="row sm baseline mb-3">
                        <b>Editar usuario</b>
                        <span class="muted small break">{{ editing.email }}</span>
                      </div>
                      <div class="form-grid">
                        <div class="field">
                          <label for="e-name">Nombre completo</label>
                          <input id="e-name" class="input" name="e_full_name" [(ngModel)]="editForm.full_name" required />
                        </div>
                        <div class="field">
                          <label for="e-email">Email</label>
                          <input id="e-email" class="input" type="email" name="e_email" [(ngModel)]="editForm.email" required />
                        </div>
                        <div class="field">
                          <label for="e-role">Rol</label>
                          <select id="e-role" class="select" name="e_role" [(ngModel)]="editForm.role">
                            <option value="sales">Comercial</option>
                            <option value="admin">Administrador</option>
                          </select>
                        </div>
                        <div class="field">
                          <label for="e-active">Estado</label>
                          <select id="e-active" class="select" name="e_active" [(ngModel)]="editForm.is_active">
                            <option [ngValue]="true">Activo</option>
                            <option [ngValue]="false">Inactivo</option>
                          </select>
                        </div>
                        <div class="field">
                          <label for="e-pass">Nueva contraseña (opcional)</label>
                          <input id="e-pass" class="input" type="password" name="e_password" [(ngModel)]="editForm.password" placeholder="Dejar en blanco para no cambiar" autocomplete="new-password" />
                        </div>
                      </div>
                      @if (editError) { <div class="alert error sm mt-3">{{ editError }}</div> }
                      <div class="form-actions">
                        <button class="btn primary" type="submit" [disabled]="savingEdit">
                          @if (savingEdit) { <span class="spinner"></span> Guardando… } @else { <app-icon name="check" /> Guardar cambios }
                        </button>
                        <button class="btn ghost" type="button" (click)="cancelEdit()" [disabled]="savingEdit">Cancelar</button>
                      </div>
                    </form>
                  }

                  <form class="box tint" (ngSubmit)="createUser()">
                    <div class="section-title">Añadir usuario</div>
                    <div class="form-grid">
                      <div class="field">
                        <label for="u-name">Nombre completo</label>
                        <input id="u-name" class="input" name="full_name" [(ngModel)]="form.full_name" placeholder="Juan Pérez" required />
                      </div>
                      <div class="field">
                        <label for="u-email">Email</label>
                        <input id="u-email" class="input" type="email" name="email" [(ngModel)]="form.email" placeholder="juan@empresa.com" required />
                      </div>
                      <div class="field">
                        <label for="u-pass">Contraseña</label>
                        <input id="u-pass" class="input" type="password" name="password" [(ngModel)]="form.password" placeholder="Mínimo 8 caracteres" autocomplete="new-password" required />
                      </div>
                      <div class="field">
                        <label for="u-role">Rol</label>
                        <select id="u-role" class="select" name="role" [(ngModel)]="form.role">
                          <option value="sales">Comercial</option>
                          <option value="admin">Administrador</option>
                        </select>
                      </div>
                    </div>
                    @if (formError) { <div class="alert error sm mt-3">{{ formError }}</div> }
                    <div class="form-actions">
                      <button class="btn primary" type="submit" [disabled]="creating">
                        @if (creating) { <span class="spinner"></span> Creando… } @else { <app-icon name="plus" /> Crear usuario }
                      </button>
                    </div>
                  </form>
                </div>
              </div>
            </div>
          }

          <div class="card">
            <div class="hd"><span class="tone-chip tone-signal" aria-hidden="true"><app-icon name="book" /></span><h3>Contexto comercial</h3></div>
            <div class="bd">
              <p class="muted small">
                El contexto pequeño y estable (tono de marca, ICP, oferta, restricciones y reglas de
                scoring) se cachea desde <code>backend/app/config/commercial_context.yaml</code>
                y se inyecta en los prompts. Edítalo para adaptarlo a tu empresa.
              </p>
              <div class="chips">
                @for (t of contextParts; track t) { <span class="tag">{{ t }}</span> }
              </div>
            </div>
          </div>
        </div>
      </app-state-block>
    </div>
  `,
})
export class SettingsPage implements OnInit {
  private api = inject(ApiService);
  private auth = inject(AuthService);
  private toast = inject(ToastService);

  avatar = avatarClass;
  contextParts = ['tono de marca', 'ICP', 'oferta', 'restricciones', 'reglas de scoring'];

  health?: Health;
  wa?: WhatsAppStatus;
  loading = true;
  error: string | null = null;
  pairing = false;

  // --- user management (admin only) ---
  readonly isAdmin = this.auth.isAdmin();
  users: AuthUser[] = [];
  form = { full_name: '', email: '', password: '', role: 'sales' };
  creating = false;
  formError: string | null = null;

  editing: AuthUser | null = null;
  editForm = { full_name: '', email: '', role: 'sales', is_active: true, password: '' };
  savingEdit = false;
  editError: string | null = null;

  ngOnInit(): void {
    this.api.health().subscribe({
      next: (h) => {
        this.health = h;
        this.loading = false;
      },
      error: (e) => {
        this.error = apiError(e);
        this.loading = false;
      },
    });
    this.api.whatsappStatus().subscribe({ next: (w) => (this.wa = w) });
    if (this.isAdmin) this.loadUsers();
  }

  pair(): void {
    this.pairing = true;
    this.api.whatsappPair().subscribe({
      next: (w) => {
        this.wa = w;
        this.pairing = false;
        this.toast.success('Sesión de WhatsApp emparejada (simulada).');
      },
      error: (e) => {
        this.pairing = false;
        this.toast.error(apiError(e));
      },
    });
  }

  loadUsers(): void {
    this.auth.listUsers().subscribe({
      next: (us) => (this.users = us),
      error: (e) => this.toast.error(apiError(e)),
    });
  }

  createUser(): void {
    if (!this.form.email.trim() || !this.form.full_name.trim() || !this.form.password) return;
    this.creating = true;
    this.formError = null;
    this.auth
      .createUser({
        email: this.form.email.trim(),
        full_name: this.form.full_name.trim(),
        password: this.form.password,
        role: this.form.role,
      })
      .subscribe({
        next: (u) => {
          this.creating = false;
          this.toast.success(`Usuario ${u.email} creado.`);
          this.form = { full_name: '', email: '', password: '', role: 'sales' };
          this.loadUsers();
        },
        error: (e) => {
          this.creating = false;
          this.formError = apiError(e);
          this.toast.error(this.formError);
        },
      });
  }

  startEdit(u: AuthUser): void {
    this.editing = u;
    this.editForm = {
      full_name: u.full_name,
      email: u.email,
      role: u.role,
      is_active: u.is_active,
      password: '',
    };
    this.editError = null;
  }

  cancelEdit(): void {
    this.editing = null;
    this.editError = null;
  }

  saveEdit(): void {
    if (!this.editing) return;
    if (!this.editForm.full_name.trim() || !this.editForm.email.trim()) return;
    this.savingEdit = true;
    this.editError = null;
    const target = this.editing;
    const before = { full_name: target.full_name, email: target.email, role: target.role, is_active: target.is_active };
    const body: Partial<{
      full_name: string;
      email: string;
      role: string;
      is_active: boolean;
      password: string;
    }> = {
      full_name: this.editForm.full_name.trim(),
      email: this.editForm.email.trim(),
      role: this.editForm.role,
      is_active: this.editForm.is_active,
    };
    if (this.editForm.password) body.password = this.editForm.password;
    this.auth.updateUser(this.editing.id, body).subscribe({
      next: () => {
        this.savingEdit = false;
        this.editing = null;
        this.loadUsers();
        this.toast.success(`Usuario ${body.email} actualizado.`, {
          action: { label: 'Deshacer', run: () => this.undoEdit(target.id, before) },
        });
      },
      error: (e) => {
        this.savingEdit = false;
        this.editError = apiError(e);
        this.toast.error(this.editError);
      },
    });
  }

  /** Inversa de "Guardar cambios": restaura nombre, email, rol y estado anteriores (no la contraseña). */
  private undoEdit(
    id: string,
    before: { full_name: string; email: string; role: string; is_active: boolean },
  ): void {
    this.auth.updateUser(id, before).subscribe({
      next: () => {
        this.loadUsers();
        this.toast.info('Cambios del usuario deshechos.');
      },
      error: (e) => this.toast.error(apiError(e)),
    });
  }
}
