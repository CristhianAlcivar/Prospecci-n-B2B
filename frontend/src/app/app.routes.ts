import { Routes } from '@angular/router';
import { authGuard } from './core/auth.guard';

export const routes: Routes = [
  {
    path: 'login',
    loadComponent: () => import('./pages/login').then((m) => m.LoginPage),
  },
  { path: '', redirectTo: 'buscar', pathMatch: 'full' },
  {
    path: 'dashboard',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/dashboard').then((m) => m.DashboardPage),
  },
  {
    path: 'profiles',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/profiles').then((m) => m.ProfilesPage),
  },
  {
    path: 'prioridades',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/priorities').then((m) => m.PrioritiesPage),
  },
  {
    path: 'investigacion',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/research').then((m) => m.ResearchPage),
  },
  {
    path: 'validacion',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/validation').then((m) => m.ValidationPage),
  },
  {
    path: 'buscar',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/company-search').then((m) => m.CompanySearchPage),
  },
  {
    path: 'buscar/:ruc',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/ec-company-detail').then((m) => m.EcCompanyDetailPage),
  },
  {
    path: 'companies',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/companies').then((m) => m.CompaniesPage),
  },
  {
    path: 'companies/:id',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/company-detail').then((m) => m.CompanyDetailPage),
  },
  {
    path: 'leads',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/leads').then((m) => m.LeadsPage),
  },
  {
    path: 'import',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/import-leads').then((m) => m.ImportLeadsPage),
  },
  {
    path: 'pipeline',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/pipeline').then((m) => m.PipelinePage),
  },
  {
    path: 'messages',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/messages').then((m) => m.MessagesPage),
  },
  {
    path: 'knowledge',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/knowledge').then((m) => m.KnowledgePage),
  },
  {
    path: 'agent-runs',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/agent-runs').then((m) => m.AgentRunsPage),
  },
  {
    path: 'settings',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/settings').then((m) => m.SettingsPage),
  },
  {
    path: 'proceso',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/process').then((m) => m.ProcessPage),
  },
  {
    path: 'seguimiento',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/followup').then((m) => m.FollowupPage),
  },
  {
    path: 'proyectos',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/projects').then((m) => m.ProjectsPage),
  },
  {
    path: 'clientes',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/clients').then((m) => m.ClientsPage),
  },
  {
    path: 'forecast',
    canActivate: [authGuard],
    loadComponent: () => import('./pages/forecast').then((m) => m.ForecastPage),
  },
  { path: '**', redirectTo: 'buscar' },
];
