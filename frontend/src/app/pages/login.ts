import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';

import { AuthService } from '../core/auth.service';
import { apiError } from '../core/util';
import { Icon } from '../shared/icon';

@Component({
  selector: 'app-login',
  imports: [FormsModule, Icon],
  template: `
    <div class="login-wrap">
      <aside class="login-aside" aria-hidden="true">
        <div class="aside-brand">
          <div class="logo-mark">S</div>
          <b>SETEINFO</b>
        </div>
        <div class="aside-copy">
          <span class="eyebrow">Prospección B2B · Inteligencia comercial</span>
          <h2>Encuentra la cuenta correcta antes que nadie.</h2>
          <p>Empresas calificadas, señales de compra y mensajes listos para tu pipeline.</p>
        </div>
        <!-- vista previa de una cuenta: enseña el sistema de color (banda A+ en lima, etapa, encaje) -->
        <div class="preview" role="presentation">
          <div class="pv-head">
            <span class="avatar round av-calificacion">B</span>
            <div class="min-0">
              <div class="pv-name">Banco Ejemplo S.A.</div>
              <div class="pv-sub">Banca · 1.300 empleados</div>
            </div>
            <span class="badge band-aplus">A+</span>
          </div>
          <div class="pv-row">
            <span class="badge stage-reunion"><span class="dot"></span>Reunión</span>
            <span class="badge tone-pos"><app-icon name="zap" [size]="12" />2 señales de compra</span>
          </div>
          <div class="pv-fit"><span>Encaje</span><span class="meter tone-pos"><i style="width: 86%"></i></span><b>86</b></div>
        </div>
        <ul class="signals">
          <li><app-icon name="check" [size]="14" />Búsqueda conversacional de empresas</li>
          <li><app-icon name="check" [size]="14" />Señales de compra y prioridades semanales</li>
          <li><app-icon name="check" [size]="14" />Agentes de investigación por cuenta</li>
        </ul>
      </aside>

      <main class="login-main">
        <form class="login-card" (ngSubmit)="submit()">
          <div class="login-brand">
            <div class="logo-mark">S</div>
            <b>SETEINFO</b>
          </div>
          <div>
            <h1>Inicia sesión</h1>
            <p class="muted">Accede a tu espacio de prospección.</p>
          </div>
          <span class="accent-bar" aria-hidden="true"></span>

          @if (error()) {
            <div class="alert error" role="alert">{{ error() }}</div>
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

          <button class="btn primary lg block login-submit" type="submit" [disabled]="loading()">
            @if (loading()) {
              <span class="spinner"></span> Entrando…
            } @else {
              Entrar <app-icon name="arrow-right" [size]="16" />
            }
          </button>
        </form>
      </main>
    </div>
  `,
  styles: [
    `
      .login-wrap {
        position: relative;
        min-height: 100vh;
        min-height: 100dvh;
        display: grid;
        grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr);
        background:
          radial-gradient(45% 40% at 12% 8%, color-mix(in srgb, var(--brand) 22%, transparent), transparent 70%),
          radial-gradient(40% 45% at 92% 92%, color-mix(in srgb, var(--ai) 14%, transparent), transparent 70%),
          var(--bg);
      }
      .login-aside {
        position: relative;
        overflow: hidden;
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        gap: var(--sp-6);
        padding: 40px 48px;
        color: var(--text-2);
        border-right: 1px solid var(--border);
        background:
          radial-gradient(60% 50% at 90% 8%, color-mix(in srgb, var(--ai) 16%, transparent), transparent 70%),
          radial-gradient(50% 40% at 0% 100%, color-mix(in srgb, var(--brand) 26%, transparent), transparent 70%),
          linear-gradient(var(--chart-grid) 1px, transparent 1px) 0 0 / 32px 32px,
          linear-gradient(90deg, var(--chart-grid) 1px, transparent 1px) 0 0 / 32px 32px,
          var(--glass);
      }
      .aside-brand,
      .login-brand {
        display: flex;
        align-items: center;
        gap: var(--sp-3);
      }
      .aside-brand b,
      .login-brand b {
        font: 700 var(--fs-md) / 1 var(--font-display);
        letter-spacing: 0.04em;
        color: var(--text);
      }
      .aside-copy {
        max-width: 30rem;
        animation: rise 0.6s var(--ease) both;
      }
      .eyebrow {
        display: inline-flex;
        align-items: center;
        font: 500 var(--fs-xs) / 1.4 var(--font-mono);
        text-transform: uppercase;
        letter-spacing: 0.1em;
        color: var(--ai-ink);
        background: var(--ai-soft);
        border: 1px solid var(--ai-border);
        border-radius: var(--radius-pill);
        padding: 4px 12px;
        margin-bottom: var(--sp-4);
      }
      .aside-copy h2 {
        font-size: clamp(30px, 3.6vw, 46px);
        line-height: 1.05;
        letter-spacing: -0.035em;
        color: var(--text);
        font-weight: 700;
      }
      .aside-copy p {
        margin-top: var(--sp-4);
        font-size: var(--fs-md);
        color: var(--text-2);
        max-width: 26rem;
      }
      .signals {
        list-style: none;
        margin: 0;
        padding: 0;
        display: flex;
        flex-direction: column;
        gap: 10px;
        font-size: var(--fs-sm);
        color: var(--text-2);
      }
      .signals li {
        display: flex;
        align-items: center;
        gap: 10px;
        animation: rise 0.5s var(--ease) both;
      }
      .signals li:nth-child(2) { animation-delay: 0.08s; }
      .signals li:nth-child(3) { animation-delay: 0.16s; }
      .signals .app-icon {
        width: 22px;
        height: 22px;
        justify-content: center;
        align-items: center;
        border-radius: 50%;
        color: var(--brand-ink);
        background: var(--brand);
      }
      .preview {
        max-width: 25rem;
        display: flex;
        flex-direction: column;
        gap: var(--sp-3);
        padding: var(--sp-4);
        border-radius: var(--radius);
        background: var(--surface);
        border: 1px solid var(--border);
        color: var(--text);
        box-shadow: var(--shadow-md);
        animation: rise 0.7s var(--ease) both;
      }
      .pv-head { display: flex; align-items: center; gap: var(--sp-3); }
      .pv-head .badge { margin-left: auto; font-size: var(--fs-sm); padding: 3px 11px; }
      .pv-name { font-weight: 600; font-size: var(--fs-base); }
      .pv-sub { color: var(--muted); font-size: var(--fs-xs); }
      .pv-row { display: flex; gap: var(--sp-2); flex-wrap: wrap; }
      .pv-fit { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: var(--sp-3); font-size: var(--fs-xs); color: var(--muted); }
      .pv-fit b { color: var(--pos); font: 600 var(--fs-sm) var(--font-display); font-variant-numeric: tabular-nums; }
      .accent-bar {
        width: 44px;
        height: 4px;
        border-radius: 2px;
        background: var(--brand);
        box-shadow: 0 0 0 1px var(--brand-border);
      }
      .login-main {
        display: grid;
        place-items: center;
        padding: var(--sp-6) var(--sp-5);
      }
      .login-card {
        width: 100%;
        max-width: 400px;
        display: flex;
        flex-direction: column;
        gap: var(--sp-4);
        padding: 32px 28px;
        background: var(--glass);
        backdrop-filter: saturate(1.6) blur(16px);
        -webkit-backdrop-filter: saturate(1.6) blur(16px);
        border: 1px solid var(--border);
        border-radius: var(--radius-lg);
        box-shadow: var(--shadow-md);
        animation: rise 0.5s var(--ease) both;
      }
      .login-card h1 {
        font-size: var(--fs-2xl);
        letter-spacing: -0.03em;
      }
      .login-card h1 + p {
        margin-top: 6px;
        margin-bottom: 0;
      }
      .login-brand {
        display: none;
      }
      .login-card .field {
        margin-bottom: 0;
      }
      .login-card .input {
        min-height: 42px;
        background: var(--surface);
        transition: border-color var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease);
      }
      .login-submit {
        margin-top: var(--sp-1);
        min-height: 44px;
        transition: background var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease), transform var(--dur-fast) var(--ease);
      }
      .login-submit:disabled {
        cursor: progress;
      }
      @media (max-width: 900px) {
        .login-wrap {
          grid-template-columns: minmax(0, 1fr);
        }
        .login-aside {
          display: none;
        }
        .login-brand {
          display: flex;
        }
      }
      @media (max-width: 480px) {
        .login-main {
          padding: var(--sp-4);
        }
        .login-card {
          padding: 24px 20px;
        }
      }
      @media (prefers-reduced-motion: reduce) {
        .aside-copy,
        .signals li,
        .preview,
        .login-card {
          animation: none;
        }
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
        // save prompt stays up while the agent renders.
        void this.auth.rememberCredential(this.email.trim(), this.password, res.user.full_name);
        void this.router.navigateByUrl('/buscar');
      },
      error: (e) => {
        this.loading.set(false);
        this.error.set(apiError(e));
      },
    });
  }
}
