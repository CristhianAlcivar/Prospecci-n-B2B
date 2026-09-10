import { Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { AuthService, AuthUser } from '../core/auth.service';
import { Health, WhatsAppStatus } from '../core/models';
import { apiError } from '../core/util';
import { StateBlock } from '../shared/state-block';

@Component({
  selector: 'app-settings',
  imports: [StateBlock, FormsModule],
  template: `
    <div class="topbar">
      <div>
        <h1>Configuración</h1>
        <div class="sub">Proveedores, conectores y contexto comercial (CAG)</div>
      </div>
    </div>

    <div class="page">
      <app-state-block [loading]="loading" [error]="error">
        <div class="grid cols-2">
          <div class="card">
            <div class="hd"><h3>Proveedores (runtime)</h3></div>
            <div class="bd">
              <dl class="dl">
                <dt>Entorno</dt><dd><span class="badge blue">{{ health?.environment }}</span></dd>
                <dt>LLM</dt><dd><span class="badge gray">{{ health?.llm_provider }}</span></dd>
                <dt>Vector store</dt><dd><span class="badge gray">{{ health?.vector_store }}</span></dd>
                <dt>Crawler</dt><dd><span class="badge gray">{{ health?.crawler_provider }}</span></dd>
                <dt>Estado API</dt><dd><span class="badge green">{{ health?.status }}</span></dd>
              </dl>
              <div class="muted small" style="margin-top:12px">
                Los proveedores son adapters reemplazables: cámbialos por variables de entorno
                (<code class="mono">LLM_PROVIDER</code>, <code class="mono">CRAWLER_PROVIDER</code>, …) sin tocar la lógica de negocio.
              </div>
            </div>
          </div>

          <div class="card">
            <div class="hd"><h3>WhatsApp <span class="badge amber">experimental</span></h3></div>
            <div class="bd">
              @if (wa) {
                <dl class="dl">
                  <dt>Habilitado</dt><dd>@if (wa.enabled) { <span class="badge green">Sí</span> } @else { <span class="badge gray">No</span> }</dd>
                  <dt>Conectado</dt><dd>@if (wa.connected) { <span class="badge green">Sí</span> } @else { <span class="badge gray">No</span> }</dd>
                  <dt>Proveedor</dt><dd>{{ wa.provider }}</dd>
                </dl>
                <div class="muted small" style="margin:10px 0">{{ wa.detail }}</div>
                <button class="btn" (click)="pair()" [disabled]="pairing">Emparejar (QR)</button>
                @if (waMessage) { <div class="small" style="margin-top:8px" [class.err-text]="waError">{{ waMessage }}</div> }
              }
              <div class="muted small" style="margin-top:12px">
                Opt-in, sesión/QR propios del usuario y <b>aprobación humana</b> antes de enviar.
                El agente solo sugiere; nunca envía en masa.
              </div>
            </div>
          </div>
        </div>

        @if (isAdmin) {
          <div class="card" style="margin-top:16px">
            <div class="hd"><h3>Usuarios del equipo</h3></div>
            <div class="bd">
              <p class="muted small" style="margin-top:0">
                Da de alta y administra a los comerciales de tu empresa. Comparten los mismos
                leads, perfiles y base de conocimiento. Solo un administrador puede gestionarlos.
              </p>

              @if (users.length) {
                <div class="table-wrap" style="margin-bottom:16px">
                  <table class="tbl">
                    <thead>
                      <tr><th>Nombre</th><th>Email</th><th>Rol</th><th>Estado</th><th></th></tr>
                    </thead>
                    <tbody>
                      @for (u of users; track u.id) {
                        <tr>
                          <td class="cell-name">{{ u.full_name }}</td>
                          <td class="cell-sub">{{ u.email }}</td>
                          <td>
                            <span class="badge" [class.blue]="u.role === 'admin'" [class.gray]="u.role !== 'admin'">
                              {{ u.role === 'admin' ? 'Administrador' : 'Comercial' }}
                            </span>
                          </td>
                          <td>
                            <span class="badge" [class.green]="u.is_active" [class.gray]="!u.is_active">
                              {{ u.is_active ? 'Activo' : 'Inactivo' }}
                            </span>
                          </td>
                          <td style="text-align:right">
                            <button class="btn sm" type="button" (click)="startEdit(u)">Editar</button>
                          </td>
                        </tr>
                      }
                    </tbody>
                  </table>
                </div>
              }

              @if (editing) {
                <form
                  (ngSubmit)="saveEdit()"
                  style="border:1px solid var(--primary); border-radius:var(--radius); padding:14px; margin-bottom:16px; background:var(--primary-soft)"
                >
                  <div class="flex" style="margin-bottom:10px">
                    <b>Editar usuario</b>
                    <span class="muted small">{{ editing.email }}</span>
                  </div>
                  <div class="grid cols-2">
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
                  @if (editError) { <div class="err-text" style="margin-bottom:10px">{{ editError }}</div> }
                  <div class="flex" style="gap:8px">
                    <button class="btn primary" type="submit" [disabled]="savingEdit">
                      {{ savingEdit ? 'Guardando…' : 'Guardar cambios' }}
                    </button>
                    <button class="btn" type="button" (click)="cancelEdit()" [disabled]="savingEdit">Cancelar</button>
                  </div>
                </form>
              }

              <form (ngSubmit)="createUser()">
                <div class="section-title">Añadir usuario</div>
                <div class="grid cols-2">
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
                @if (formError) { <div class="err-text" style="margin-bottom:10px">{{ formError }}</div> }
                @if (formSuccess) { <div class="small" style="color:var(--pos); margin-bottom:10px">{{ formSuccess }}</div> }
                <button class="btn primary" type="submit" [disabled]="creating">
                  {{ creating ? 'Creando…' : 'Crear usuario' }}
                </button>
              </form>
            </div>
          </div>
        }

        <div class="card" style="margin-top:16px">
          <div class="hd"><h3>Contexto comercial (CAG)</h3></div>
          <div class="bd">
            <p class="muted small" style="margin-top:0">
              El contexto pequeño y estable (tono de marca, ICP, oferta, restricciones y reglas de
              scoring) se cachea desde <code class="mono">backend/app/config/commercial_context.yaml</code>
              y se inyecta en los prompts. Edítalo para adaptarlo a tu empresa.
            </p>
            <div class="chips">
              <span class="badge gray">tono de marca</span>
              <span class="badge gray">ICP</span>
              <span class="badge gray">oferta</span>
              <span class="badge gray">restricciones</span>
              <span class="badge gray">reglas de scoring</span>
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

  health?: Health;
  wa?: WhatsAppStatus;
  loading = true;
  error: string | null = null;
  pairing = false;
  waMessage: string | null = null;
  waError = false;

  // --- user management (admin only) ---
  readonly isAdmin = this.auth.isAdmin();
  users: AuthUser[] = [];
  form = { full_name: '', email: '', password: '', role: 'sales' };
  creating = false;
  formError: string | null = null;
  formSuccess: string | null = null;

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
    this.waMessage = null;
    this.api.whatsappPair().subscribe({
      next: (w) => {
        this.wa = w;
        this.pairing = false;
        this.waError = false;
        this.waMessage = 'Sesión emparejada (simulada).';
      },
      error: (e) => {
        this.pairing = false;
        this.waError = true;
        this.waMessage = apiError(e);
      },
    });
  }

  loadUsers(): void {
    this.auth.listUsers().subscribe({
      next: (us) => (this.users = us),
      error: (e) => (this.formError = apiError(e)),
    });
  }

  createUser(): void {
    if (!this.form.email.trim() || !this.form.full_name.trim() || !this.form.password) return;
    this.creating = true;
    this.formError = null;
    this.formSuccess = null;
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
          this.formSuccess = `Usuario ${u.email} creado.`;
          this.form = { full_name: '', email: '', password: '', role: 'sales' };
          this.loadUsers();
        },
        error: (e) => {
          this.creating = false;
          this.formError = apiError(e);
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
      },
      error: (e) => {
        this.savingEdit = false;
        this.editError = apiError(e);
      },
    });
  }
}
