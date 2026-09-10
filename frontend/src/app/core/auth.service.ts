import { HttpClient } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable, tap } from 'rxjs';

import { environment } from '../../environments/environment';

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: string;
  workspace_id: string;
  is_active: boolean;
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: AuthUser;
}

const TOKEN_KEY = 'pb2b.token';
const USER_KEY = 'pb2b.user';

/**
 * Chromium-only constructor (not in TypeScript's DOM lib). Declared locally so
 * the code compiles everywhere and degrades to a no-op where it is missing.
 */
type PasswordCredentialCtor = new (data: {
  id: string;
  password: string;
  name?: string;
}) => Credential;

@Injectable({ providedIn: 'root' })
export class AuthService {
  private http = inject(HttpClient);
  private base = environment.apiUrl;

  /** Current user (null = logged out). Reactive — drives the app shell. */
  private _user = signal<AuthUser | null>(this.readUser());
  readonly user = this._user.asReadonly();

  get token(): string | null {
    try {
      return localStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  }

  isAuthenticated(): boolean {
    return !!this.token && this._user() !== null;
  }

  isAdmin(): boolean {
    return this._user()?.role === 'admin';
  }

  login(email: string, password: string): Observable<LoginResponse> {
    return this.http
      .post<LoginResponse>(`${this.base}/auth/login`, { email, password })
      .pipe(tap((res) => this.persist(res)));
  }

  /** Admin only: list the users of the current company. */
  listUsers(): Observable<AuthUser[]> {
    return this.http.get<AuthUser[]>(`${this.base}/auth/users`);
  }

  /** Admin only: create a user inside the current company. */
  createUser(body: {
    email: string;
    full_name: string;
    password: string;
    role: string;
  }): Observable<AuthUser> {
    return this.http.post<AuthUser>(`${this.base}/auth/users`, body);
  }

  /** Admin only: update a user in the current company. */
  updateUser(
    id: string,
    body: Partial<{
      full_name: string;
      email: string;
      role: string;
      is_active: boolean;
      password: string;
    }>,
  ): Observable<AuthUser> {
    return this.http.patch<AuthUser>(`${this.base}/auth/users/${id}`, body);
  }

  /**
   * Ask the browser's password manager to store the credential.
   *
   * The login form never triggers a real navigation (Angular cancels the
   * submit and we log in over XHR), so Chrome's "did the user just log in?"
   * heuristic usually misses it and the "Save password?" bubble never shows.
   * The Credential Management API asks for it explicitly. Best effort: unknown
   * in Firefox/Safari (they detect the submit on their own) and the user may
   * decline, so failures are silent.
   */
  async rememberCredential(email: string, password: string, fullName?: string): Promise<void> {
    const ctor = (window as unknown as { PasswordCredential?: PasswordCredentialCtor })
      .PasswordCredential;
    if (!ctor || !navigator.credentials?.store) return;
    try {
      await navigator.credentials.store(new ctor({ id: email, password, name: fullName }));
    } catch {
      /* declined, insecure context, or unsupported — ignore */
    }
  }

  logout(): void {
    try {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
    } catch {
      /* localStorage unavailable — ignore */
    }
    // Don't let a stored credential silently sign the user back in.
    void navigator.credentials?.preventSilentAccess?.().catch(() => undefined);
    this._user.set(null);
  }

  private persist(res: LoginResponse): void {
    try {
      localStorage.setItem(TOKEN_KEY, res.access_token);
      localStorage.setItem(USER_KEY, JSON.stringify(res.user));
    } catch {
      /* localStorage unavailable — ignore */
    }
    this._user.set(res.user);
  }

  private readUser(): AuthUser | null {
    try {
      const raw = localStorage.getItem(USER_KEY);
      return raw ? (JSON.parse(raw) as AuthUser) : null;
    } catch {
      return null;
    }
  }
}
