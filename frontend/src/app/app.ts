import { Component, ElementRef, HostListener, afterNextRender, computed, effect, inject, signal, viewChild } from '@angular/core';
import { NavigationEnd, Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { filter } from 'rxjs';

import { AuthService } from './core/auth.service';
import { LiveCountsService } from './core/live-counts.service';
import { CommandPalette, PaletteLink } from './shared/command-palette';
import { ToastHost } from './shared/toast-host';

interface NavItem {
  path: string;
  label: string;
  icon: string;
}

const COLLAPSED_KEY = 'nav-collapsed';

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === '1';
  } catch {
    return false;
  }
}

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, RouterLink, RouterLinkActive, ToastHost, CommandPalette],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  private auth = inject(AuthService);
  private router = inject(Router);

  /** Reactive current user; null hides the shell and shows the login outlet. */
  readonly user = this.auth.user;

  /** Contadores vivos del menú (píldoras) y su pulso al cambiar. */
  private live = inject(LiveCountsService);
  readonly badges = this.live.badges;
  readonly pulses = this.live.pulses;

  /** Buscador global (Ctrl/Cmd+K o botón del menú). */
  readonly paletteOpen = signal(false);
  readonly isMac = typeof navigator !== 'undefined' && /Mac|iPhone|iPad/i.test(navigator.platform || navigator.userAgent);
  readonly paletteLinks = computed<PaletteLink[]>(() =>
    this.groups.flatMap((g) => g.items.map((i) => ({ path: i.path, label: i.label, group: g.title }))),
  );

  /** Menú contraído a una franja de iconos (solo escritorio); se recuerda por navegador. */
  readonly collapsed = signal(readCollapsed());

  toggleCollapsed(): void {
    this.collapsed.update((c) => !c);
    try {
      localStorage.setItem(COLLAPSED_KEY, this.collapsed() ? '1' : '0');
    } catch {
      /* almacenamiento no disponible: el estado vive solo en esta sesión */
    }
  }

  private nav = viewChild<ElementRef<HTMLElement>>('nav');
  private navigated = signal(0);

  constructor() {
    this.router.events
      .pipe(filter((e) => e instanceof NavigationEnd))
      .subscribe(() => this.navigated.update((n) => n + 1));
    // Lleva el ítem activo a la vista dentro de la lista (al cargar y al navegar).
    effect(() => {
      this.navigated();
      const nav = this.nav();
      if (!nav) return;
      setTimeout(() => this.revealActive(nav.nativeElement));
    });
    afterNextRender(() => {
      const nav = this.nav();
      if (nav) this.revealActive(nav.nativeElement);
    });
  }

  @HostListener('document:keydown', ['$event'])
  onKeydown(e: KeyboardEvent): void {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k' && this.user()) {
      e.preventDefault();
      this.paletteOpen.update((o) => !o);
    }
  }

  openPalette(): void {
    this.paletteOpen.set(true);
  }

  /** Desplaza SOLO la lista del menú (no la página) para que se vea el ítem activo y su título de grupo. */
  private revealActive(nav: HTMLElement): void {
    const a = nav.querySelector<HTMLElement>('a.active');
    if (!a) return;
    const n = nav.getBoundingClientRect();
    const r = a.getBoundingClientRect();
    const pad = 36; // deja ver el título del grupo encima
    if (r.top < n.top + pad) nav.scrollTop += r.top - n.top - pad;
    else if (r.bottom > n.bottom - 12) nav.scrollTop += r.bottom - n.bottom + 12;
  }

  logout(): void {
    this.auth.logout();
    void this.router.navigateByUrl('/login');
  }

  // Six task-oriented groups reading as a workflow: prospectar (find),
  // mi pipeline (work qualified accounts/contacts), proceso comercial (stages,
  // follow-up and projects), inteligencia (research), operación (bulk/automation
  // actions), and análisis y sistema (metrics/config). Each group holds at most
  // four items. See .kiro/specs/nav-menu-reorganization.
  groups: { title: string; items: NavItem[] }[] = [
    {
      title: 'Prospectar',
      items: [
        { path: '/buscar', label: 'Buscar empresas', icon: '🔍' },
        { path: '/profiles', label: 'Buscar empleados', icon: '👥' },
      ],
    },
    {
      title: 'Mi pipeline',
      items: [
        { path: '/prioridades', label: 'Prioridades de la semana', icon: '★' },
        { path: '/companies', label: 'Empresas calificadas', icon: '🏢' },
        { path: '/leads', label: 'Contactos (leads)', icon: '👤' },
        { path: '/messages', label: 'Mensajes sugeridos', icon: '✉' },
      ],
    },
    {
      title: 'Proceso comercial',
      items: [
        { path: '/proceso', label: 'Proceso comercial', icon: '◫' },
        { path: '/seguimiento', label: 'Seguimiento', icon: '☑' },
        { path: '/proyectos', label: 'Proyectos', icon: '▣' },
        { path: '/clientes', label: 'Clientes', icon: '✔' },
        { path: '/forecast', label: 'Forecast y metas', icon: '◎' },
      ],
    },
    {
      title: 'Inteligencia',
      items: [
        { path: '/investigacion', label: 'Panel de investigación', icon: '🔬' },
        { path: '/knowledge', label: 'Base de conocimiento', icon: '◰' },
      ],
    },
    {
      title: 'Operación',
      items: [
        { path: '/import', label: 'Importar contactos', icon: '↥' },
        { path: '/pipeline', label: 'Ejecutar pipeline', icon: '▦' },
        { path: '/agent-runs', label: 'Ejecuciones del agente', icon: '⟳' },
      ],
    },
    {
      title: 'Análisis y sistema',
      items: [
        { path: '/dashboard', label: 'Métricas', icon: '▤' },
        { path: '/settings', label: 'Configuración', icon: '⚙' },
      ],
    },
  ];
}
