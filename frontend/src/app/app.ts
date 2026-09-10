import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';

import { AuthService } from './core/auth.service';

interface NavItem {
  path: string;
  label: string;
  icon: string;
}

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  private auth = inject(AuthService);
  private router = inject(Router);

  /** Reactive current user; null hides the shell and shows the login outlet. */
  readonly user = this.auth.user;

  logout(): void {
    this.auth.logout();
    void this.router.navigateByUrl('/login');
  }

  groups: { title: string; items: NavItem[] }[] = [
    {
      // The AE's day, in order: empieza por prioridades, encuentra cuentas,
      // entra a la ficha, y trabaja sus contactos y mensajes.
      // The app has exactly TWO search surfaces and they sit together here:
      // "Buscar empresas" (the company chat at /buscar) and "Buscar empleados"
      // (/profiles). Keeping them adjacent avoids the old "searches scattered
      // everywhere" confusion.
      title: 'Mi trabajo',
      items: [
        { path: '/prioridades', label: 'Prioridades de la semana', icon: '★' },
        { path: '/buscar', label: 'Buscar empresas', icon: '🔍' },
        { path: '/profiles', label: 'Buscar empleados', icon: '👥' },
        { path: '/companies', label: 'Empresas calificadas', icon: '🏢' },
        { path: '/leads', label: 'Contactos (leads)', icon: '👤' },
        { path: '/messages', label: 'Mensajes sugeridos', icon: '✉' },
      ],
    },
    {
      title: 'Herramientas',
      items: [
        { path: '/analyze', label: 'Analizar tecnología', icon: '⌖' },
        { path: '/import', label: 'Importar contactos', icon: '↥' },
        { path: '/pipeline', label: 'Ejecutar pipeline', icon: '▦' },
      ],
    },
    {
      title: 'Inteligencia',
      items: [
        { path: '/investigacion', label: 'Panel de investigación', icon: '🔬' },
        { path: '/dashboard', label: 'Métricas', icon: '▤' },
        { path: '/knowledge', label: 'Base de conocimiento', icon: '◰' },
        { path: '/agent-runs', label: 'Ejecuciones del agente', icon: '⟳' },
      ],
    },
    {
      title: 'Sistema',
      items: [{ path: '/settings', label: 'Configuración', icon: '⚙' }],
    },
  ];
}
