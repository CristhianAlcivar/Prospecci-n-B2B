import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';

import { AuthService } from '../core/auth.service';
import { apiError } from '../core/util';

@Component({
  selector: 'app-login',
  imports: [FormsModule],
  template: `
    <div class="login-wrap">
      <form class="card login-card" (ngSubmit)="submit()">
        <div class="login-brand">
          <div class="logo">T</div>
          <div>
            <b>TIDSEC</b>
            <small>Inicia sesión en tu cuenta</small>
          </div>
        </div>

        @if (error()) {
          <div class="login-error">{{ error() }}</div>
        }

        <div class="field">
          <label for="email">Email</label>
          <input
            id="email"
            class="input"
            type="email"
            name="email"
            [(ngModel)]="email"
            autocomplete="username"
            placeholder="tucorreo@empresa.com"
            required
          />
        </div>

        <div class="field">
          <label for="password">Contraseña</label>
          <input
            id="password"
            class="input"
            type="password"
            name="password"
            [(ngModel)]="password"
            autocomplete="current-password"
            placeholder="••••••••"
            required
          />
        </div>

        <button class="btn primary login-submit" type="submit" [disabled]="loading()">
          {{ loading() ? 'Entrando…' : 'Entrar' }}
        </button>
      </form>
    </div>
  `,
  styles: [
    `
      .login-wrap {
        min-height: 100vh;
        display: grid;
        place-items: center;
        padding: 24px;
        background: var(--bg);
      }
      .login-card {
        width: 100%;
        max-width: 360px;
        padding: 24px;
        display: flex;
        flex-direction: column;
        gap: 14px;
      }
      .login-brand {
        display: flex;
        align-items: center;
        gap: 12px;
        margin-bottom: 6px;
      }
      .login-brand .logo {
        width: 38px;
        height: 38px;
        border-radius: 9px;
        flex-shrink: 0;
        background: linear-gradient(135deg, #6366f1, #22d3ee);
        display: grid;
        place-items: center;
        font-weight: 800;
        color: #fff;
        font-size: 18px;
      }
      .login-brand b {
        font-size: 16px;
      }
      .login-brand small {
        display: block;
        color: var(--muted);
        font-size: 12px;
      }
      .login-card .field {
        margin-bottom: 0;
      }
      .login-error {
        background: var(--neg-bg);
        color: var(--neg);
        border: 1px solid #fecaca;
        border-radius: 8px;
        padding: 9px 11px;
        font-size: 13px;
      }
      .login-submit {
        justify-content: center;
        margin-top: 4px;
      }
    `,
  ],
})
export class LoginPage {
  private auth = inject(AuthService);
  private router = inject(Router);

  email = '';
  password = '';
  loading = signal(false);
  error = signal<string | null>(null);

  submit(): void {
    if (!this.email.trim() || !this.password) return;
    this.loading.set(true);
    this.error.set(null);
    this.auth.login(this.email.trim(), this.password).subscribe({
      next: (res) => {
        this.loading.set(false);
        // Offer to save the password before leaving the form behind. Not
        // awaited: the router navigation is same-document, so the browser's
        // save prompt stays up while the dashboard renders.
        void this.auth.rememberCredential(this.email.trim(), this.password, res.user.full_name);
        void this.router.navigateByUrl('/dashboard');
      },
      error: (e) => {
        this.loading.set(false);
        this.error.set(apiError(e));
      },
    });
  }
}
