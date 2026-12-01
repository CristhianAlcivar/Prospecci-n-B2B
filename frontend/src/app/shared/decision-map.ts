import { Component, EventEmitter, Input, OnChanges, Output, SimpleChanges, inject } from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { ToastService } from '../core/toast.service';
import { BuyingCommittee, CommitteeMember, CommitteeRole, ProductInfo } from '../core/models';
import { apiError } from '../core/util';
import { Icon } from './icon';
import { StateBlock } from './state-block';

const ROLE_TONE: Record<CommitteeRole, string> = {
  problem_owner: 'pos',
  economic_buyer: 'purple',
  technical_buyer: 'info',
  influencer: 'warn',
  procurement: 'neu',
  other: 'gray',
};

/**
 * Mapa de decisores de una cuenta: organigrama ESTIMADO (dirección arriba,
 * un grupo por área ordenado por nivel) y comité de compra por rol, para el
 * producto elegido. Solo muestra personas que existen en la plantilla; los
 * huecos se rellenan con una búsqueda dirigida en Apollo (sin revelar datos).
 */
@Component({
  selector: 'app-decision-map',
  imports: [FormsModule, NgTemplateOutlet, Icon, StateBlock],
  template: `
    <div class="card">
      <div class="hd dm-hd">
        <h3>Mapa de decisores</h3>
        <span class="badge warn" title="Ningún proveedor entrega líneas de reporte: la jerarquía se deduce del cargo.">organigrama estimado</span>
        <div class="spacer"></div>
        <label class="small muted" for="dm-product">Producto</label>
        <select id="dm-product" class="select sm" [(ngModel)]="product" (ngModelChange)="load()">
          @for (p of products; track p.key) { <option [value]="p.key">{{ p.name }}</option> }
        </select>
        <div class="segmented seg" role="group" aria-label="Vista del mapa">
          <button type="button" [class.on]="view === 'org'" [attr.aria-pressed]="view === 'org'" (click)="view = 'org'">Organigrama</button>
          <button type="button" [class.on]="view === 'committee'" [attr.aria-pressed]="view === 'committee'" (click)="view = 'committee'">Comité</button>
        </div>
      </div>
      <div class="bd">
        <app-state-block [loading]="loading" [error]="error" [empty]="!loading && !!data && !data.members.length && !data.gaps.length"
          emptyTitle="Sin personas" emptyText="Trae la plantilla con «Enriquecer datos» o busca los cargos que faltan.">
          @if (data) {
            @if (first; as f) {
              <div class="dm-first mb-3">
                <div><span class="dm-first-t">Primer contacto sugerido: {{ f.name }}</span>
                  {{ f.title || 'sin cargo' }} · {{ f.role_label }}. {{ data.first_contact_reason }}
                  <div class="small muted mt-1">Ángulo: {{ f.angle }}</div>
                </div>
              </div>
            }
            @if (data.gaps.length) {
              <div class="alert warn mb-3 dm-gaps">
                <div class="grow">
                  <span class="alert-title">Faltan {{ data.gaps.length }} rol(es) del comité</span>
                  <ul class="dm-gap-list">
                    @for (g of data.gaps; track g.role) { <li>{{ g.message }}</li> }
                  </ul>
                </div>
                <button class="btn sm" (click)="fillGaps()" [disabled]="filling"
                  title="Busca en Apollo solo esos cargos en el dominio de la empresa. No revela correos ni teléfonos.">
                  @if (filling) { <span class="spinner xs"></span> buscando… } @else { <app-icon name="search" [size]="13" /> Buscar lo que falta }
                </button>
              </div>
            }

            @if (view === 'org') {
              <div class="org">
                <div class="org-top">
                  @if (topMembers.length) {
                    @for (m of topMembers; track m.person_id) {
                      <ng-container *ngTemplateOutlet="node; context: { $implicit: m }"></ng-container>
                    }
                  } @else {
                    <div class="org-node empty">Máxima autoridad no identificada</div>
                  }
                </div>
                @if (data.org_areas.length) {
                  <div class="org-stem" aria-hidden="true"></div>
                  <div class="org-areas">
                    @for (a of data.org_areas; track a.key) {
                      <div class="org-area">
                        <div class="org-area-hd">{{ a.label }} <span class="n">{{ a.member_ids.length }}</span></div>
                        @for (id of a.member_ids; track id; let i = $index) {
                          @if (byId[id]; as m) {
                            <div class="org-child" [class.sub]="i > 0 && m.seniority_rank < byId[a.member_ids[0]].seniority_rank">
                              <ng-container *ngTemplateOutlet="node; context: { $implicit: m }"></ng-container>
                            </div>
                          }
                        }
                      </div>
                    }
                  </div>
                }
              </div>
            } @else {
              <div class="committee">
                @for (r of roleColumns; track r) {
                  @if (membersOf(r).length || isGap(r)) {
                    <div class="role-col">
                      <div class="role-hd"><span class="badge {{ tone(r) }}">{{ roleLabel(r) }}</span>
                        <span class="n">{{ membersOf(r).length }}</span></div>
                      @for (m of membersOf(r); track m.person_id) {
                        <ng-container *ngTemplateOutlet="node; context: { $implicit: m }"></ng-container>
                      }
                      @if (isGap(r)) { <div class="org-node empty">Sin identificar</div> }
                    </div>
                  }
                }
              </div>
            }
            <div class="legend small muted mt-3">
              @for (r of roleColumns; track r) { <span class="badge {{ tone(r) }}">{{ roleLabel(r) }}</span> }
              <span>· Jerarquía deducida del cargo; las personas son reales salvo las marcadas como demo.</span>
            </div>
          }
        </app-state-block>
      </div>
    </div>

    <ng-template #node let-m>
      <div class="org-node" [class.first]="m.person_id === data?.first_contact_id" [class.demo]="m.is_demo"
        [title]="m.reason + ' · Confianza ' + m.confidence">
        <div class="on-row">
          <span class="dot-role {{ tone(m.role) }}"></span>
          <span class="on-name">{{ m.name }}</span>
          @if (m.is_demo) { <span class="badge red">demo</span> }
        </div>
        <div class="on-title">{{ m.title || 'sin cargo' }}</div>
        <div class="on-meta">
          <span class="badge {{ tone(m.role) }}">{{ m.role_label }}</span>
          @if (m.has_email) { <span title="Tiene correo"><app-icon name="mail" [size]="12" /></span> }
          @if (m.has_phone) { <span title="Tiene teléfono"><app-icon name="phone" [size]="12" /></span> }
          @if (m.linkedin_url) { <a [href]="m.linkedin_url" target="_blank" rel="noopener" class="link mono small">in ↗</a> }
          @if (m.confidence !== 'alta') { <span class="muted small">conf. {{ m.confidence }}</span> }
        </div>
        @if (!m.is_demo && m.role !== 'other') {
          <div class="on-actions">
            <button class="linklike small" (click)="write.emit({ personId: m.person_id, product: product })" title="Mensaje de primer contacto con el ángulo de su rol">
              <app-icon name="mail" [size]="12" /> escribirle
            </button>
            @if (!m.has_email && (m.role === 'problem_owner' || m.role === 'economic_buyer' || m.role === 'technical_buyer')) {
              <button class="linklike small" (click)="reveal.emit(m.person_id)" title="Revela el correo verificado (gasta 1 crédito de Apollo)">
                <app-icon name="zap" [size]="12" /> revelar contacto
              </button>
            }
          </div>
        }
      </div>
    </ng-template>
  `,
  styles: [`
    .dm-hd { flex-wrap: wrap; gap: 8px; }
    .dm-first { border: 1px solid var(--ai-border); background: var(--ai-soft); border-radius: var(--radius-md); padding: var(--sp-3) var(--sp-4); font-size: var(--fs-sm); }
    .dm-first-t { display: block; font-weight: 600; color: var(--ai-ink); }
    .dm-gaps { display: flex; gap: 12px; align-items: flex-start; }
    .dm-gap-list { margin: 4px 0 0 18px; padding: 0; }
    .org { overflow-x: auto; padding-bottom: 6px; }
    .org-top { display: flex; justify-content: center; gap: 12px; flex-wrap: wrap; }
    .org-stem { width: 2px; height: 18px; background: var(--border-strong); margin: 0 auto; }
    .org-areas { display: flex; gap: 12px; align-items: flex-start; border-top: 2px solid var(--border-strong); padding-top: 14px; min-width: min-content; }
    .org-area { flex: 1 0 200px; max-width: 260px; display: flex; flex-direction: column; gap: 8px; }
    .org-area-hd { font-size: var(--fs-xs); font-weight: 600; color: var(--text-2); text-transform: uppercase; letter-spacing: .03em; }
    .org-child.sub { margin-left: 14px; border-left: 2px dashed var(--border-strong); padding-left: 8px; }
    .org-node { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius-md); padding: var(--sp-2) 10px; min-width: 180px; box-shadow: var(--shadow-xs); }
    .org-node.first { border-color: var(--ai-border); box-shadow: 0 0 0 2px var(--ai-soft); }
    .org-node.demo { border-color: var(--neg-border); background: var(--neg-bg); }
    .org-node.empty { border-style: dashed; color: var(--muted); text-align: center; background: var(--surface-2); }
    .on-row { display: flex; align-items: center; gap: 6px; }
    .on-name { font-weight: 500; font-size: var(--fs-sm); }
    .on-title { font-size: var(--fs-xs); color: var(--text-2); margin: 2px 0 4px; }
    .on-meta { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: var(--fs-xs); }
    .on-meta .badge { font-size: var(--fs-xs); padding: 1px 6px; }
    .on-actions { display: flex; gap: 10px; margin-top: 4px; }
    .dot-role { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; background: var(--muted); }
    .dot-role.pos { background: var(--pos); } .dot-role.purple { background: var(--purple); }
    .dot-role.info { background: var(--info); } .dot-role.warn { background: var(--warn); }
    .dot-role.neu { background: var(--neu); }
    .committee { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 12px; }
    .role-col { display: flex; flex-direction: column; gap: 8px; }
    .role-hd { display: flex; align-items: center; gap: 6px; }
    .n { color: var(--muted); font-size: var(--fs-xs); font-weight: 500; font-variant-numeric: tabular-nums; }
    .legend { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
    @media (max-width: 640px) {
      .dm-gaps { flex-direction: column; }
      .org-areas { flex-direction: column; border-top: 0; padding-top: 0; }
      .org-area { max-width: none; flex-basis: auto; }
      .org-stem { display: none; }
    }
  `],
})
export class DecisionMap implements OnChanges {
  private api = inject(ApiService);
  private toast = inject(ToastService);

  @Input({ required: true }) companyId!: string;
  /** Sube cuando cambia la plantilla (enriquecer, revelar) para recalcular. */
  @Input() refreshKey = 0;
  /** Pide al padre revelar el contacto de una persona (reutiliza su flujo). */
  @Output() reveal = new EventEmitter<string>();
  /** Pide al padre un primer contacto dirigido a esta persona. */
  @Output() write = new EventEmitter<{ personId: string; product: string }>();
  /** Avisa al padre de que la plantilla cambió (nuevas personas). */
  @Output() rosterChanged = new EventEmitter<void>();

  products: ProductInfo[] = [];
  product = 'genesys_cloud_cx';
  view: 'org' | 'committee' = 'org';
  data: BuyingCommittee | null = null;
  byId: Record<string, CommitteeMember> = {};
  loading = false;
  filling = false;
  error: string | null = null;

  roleColumns: CommitteeRole[] = ['problem_owner', 'economic_buyer', 'technical_buyer', 'influencer', 'procurement', 'other'];
  private labels: Partial<Record<CommitteeRole, string>> = {
    problem_owner: 'Dueño del problema', economic_buyer: 'Decisor económico', technical_buyer: 'Decisor técnico',
    influencer: 'Influenciador', procurement: 'Compras / legal', other: 'Otros',
  };

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['companyId'] && !this.products.length) {
      this.api.products().subscribe({
        next: (c) => (this.products = c.products),
        error: () => (this.products = [{ key: 'genesys_cloud_cx', name: 'Genesys Cloud CX' }]),
      });
    }
    if (changes['companyId'] || changes['refreshKey']) this.load();
  }

  load(): void {
    if (!this.companyId) return;
    this.loading = !this.data;
    this.error = null;
    this.api.getBuyingCommittee(this.companyId, this.product).subscribe({
      next: (d) => this.set(d),
      error: (e) => {
        this.loading = false;
        this.error = apiError(e);
      },
    });
  }

  fillGaps(): void {
    if (this.filling) return;
    this.filling = true;
    this.api.fillCommitteeGaps(this.companyId, this.product).subscribe({
      next: (r) => {
        this.filling = false;
        this.set(r.committee);
        if (r.added || r.merged) {
          this.toast.success(r.message);
          this.rosterChanged.emit();
        } else {
          this.toast.info(r.message);
        }
      },
      error: (e) => {
        this.filling = false;
        this.toast.error(`No se pudo buscar: ${apiError(e)}`);
      },
    });
  }

  private set(d: BuyingCommittee): void {
    this.data = d;
    this.byId = Object.fromEntries(d.members.map((m) => [m.person_id, m]));
    this.loading = false;
  }

  get first(): CommitteeMember | null {
    return this.data?.first_contact_id ? this.byId[this.data.first_contact_id] ?? null : null;
  }
  get topMembers(): CommitteeMember[] {
    return (this.data?.org_top_ids ?? []).map((id) => this.byId[id]).filter(Boolean);
  }
  membersOf(role: CommitteeRole): CommitteeMember[] {
    return this.data?.members.filter((m) => m.role === role) ?? [];
  }
  isGap(role: CommitteeRole): boolean {
    return !!this.data?.gaps.some((g) => g.role === role);
  }
  tone(role: CommitteeRole): string {
    return ROLE_TONE[role] ?? 'gray';
  }
  roleLabel(role: CommitteeRole): string {
    return this.labels[role] ?? role;
  }
}
