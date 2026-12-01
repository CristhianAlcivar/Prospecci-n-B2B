import { DecimalPipe } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { FormBuilder, FormsModule, ReactiveFormsModule, Validators } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { KnowledgeDoc, KnowledgeDocDetail, KnowledgeHit } from '../core/models';
import { docTypeClass, docTypeIcon, similarityClass } from '../core/tones';
import { ToastService } from '../core/toast.service';
import { apiError, fmtDate } from '../core/util';
import { Icon } from '../shared/icon';
import { KpiCard } from '../shared/kpi-card';
import { StateBlock } from '../shared/state-block';

/** Etiqueta de cada valor de KnowledgeType (el backend manda la clave cruda); el color sale de core/tones.ts. */
const TYPE_LABEL: Record<string, string> = {
  playbook: 'Playbook',
  offer: 'Oferta',
  company: 'Ficha de empresa',
  conversation: 'Conversación',
  profile: 'Perfil',
  lead: 'Lead',
  other: 'Evidencia y notas',
};

/** Orden en que aparecen los chips: primero el criterio comercial, que es lo
 *  que se consulta a diario; las fichas de cuenta son el corpus de fondo. */
const TYPE_ORDER = ['playbook', 'offer', 'company', 'other', 'conversation', 'profile', 'lead'];

interface TypeChip {
  value: string;
  label: string;
  count: number;
}

@Component({
  selector: 'app-knowledge',
  imports: [ReactiveFormsModule, FormsModule, KpiCard, StateBlock, DecimalPipe, Icon],
  styles: [
    `
      /* Resultados de la búsqueda: cada uno es el fragmento exacto que recibiría
         un agente, así que se muestra tal cual y se puede abrir su documento. */
      .hits { display: flex; flex-direction: column; gap: var(--sp-2); margin-top: var(--sp-4); }
      .hit {
        display: flex; gap: var(--sp-3); width: 100%; text-align: left; font: inherit; color: inherit;
        padding: var(--sp-3) var(--sp-4); border: 1px solid var(--border); border-radius: var(--radius-md);
        background: var(--surface); cursor: pointer;
        transition: background var(--dur-fast) var(--ease), border-color var(--dur-fast) var(--ease), box-shadow var(--dur-fast) var(--ease);
      }
      .hit:hover:not(:disabled) { background: var(--ai-soft); border-color: var(--ai-border); box-shadow: var(--shadow-ai); }
      .hit:focus-visible { outline: 2px solid var(--ai); outline-offset: 2px; }
      .hit:disabled { cursor: default; }
      .rank {
        width: 24px; height: 24px; flex-shrink: 0; border-radius: var(--radius-sm); font-size: var(--fs-xs);
        font-family: var(--font-mono); font-weight: 600; background: var(--tone-bg, var(--ai-soft)); color: var(--tone, var(--ai-ink));
        display: grid; place-items: center; font-variant-numeric: tabular-nums;
      }
      .hit-title { flex: 0 1 auto; min-width: 0; }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Base de conocimiento</h1>
        <div class="sub">Lo que los agentes leen antes de calificar, investigar o escribir: playbooks, oferta, ICP y fichas de cuenta.</div>
      </div>
      <div class="actions">
        <button class="btn" (click)="reindex()" [disabled]="reindexing"
          title="Vuelve a generar los vectores de todos los documentos. Hace falta tras cambiar el modelo o la dimensión de embeddings.">
          @if (reindexing) {
            <span class="spinner"></span> Reindexando…
          } @else { <app-icon name="refresh" /> Reindexar }
        </button>
        <button class="btn primary" (click)="openUpload()"><app-icon name="upload" /> Subir documento</button>
      </div>
    </div>

    <div class="page">
      <div class="kpi-grid">
        <app-kpi-card label="Documentos" [value]="docs.length" tone="primary" icon="book" hint="en este workspace" />
        <app-kpi-card label="Fragmentos indexados" [value]="totalChunks" tone="primary" icon="search" hint="vectores buscables" />
        <app-kpi-card label="Criterio comercial" [value]="criterionCount" tone="pos" icon="target" hint="playbooks, ICP y oferta" />
        <app-kpi-card label="Contexto de cuentas" [value]="contextCount" tone="neutral" icon="building" hint="fichas y evidencia" />
      </div>

      <div class="card">
        <div class="hd">
          <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="search" /></span>
          <h3>Probar la recuperación</h3>
          <div class="spacer"></div>
          <span class="sub">Devuelve los mismos fragmentos que recibe un agente</span>
        </div>
        <div class="bd">
          <div class="toolbar flush">
            <input class="input grow" placeholder="Ej.: ¿cuándo descarto una cuenta?"
              [(ngModel)]="query" (keyup.enter)="search()" />
            <select class="select" [(ngModel)]="topK">
              <option [ngValue]="5">5 fragmentos</option>
              <option [ngValue]="10">10 fragmentos</option>
              <option [ngValue]="20">20 fragmentos</option>
            </select>
            <button class="btn ai" (click)="search()" [disabled]="searching || !query.trim()"><app-icon name="search" /> Buscar</button>
            @if (searched) { <button class="btn ghost" (click)="clearSearch()">Limpiar</button> }
          </div>

          @if (searchError) { <div class="alert error sm mt-3">{{ searchError }}</div> }

          @if (searching) {
            <div class="skel-rows mt-3" role="status" aria-label="Buscando…"><div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div></div>
          } @else if (hits.length) {
            <div class="hits">
              @for (h of hits; track $index) {
                <button class="hit {{ simCls(h.score) }}" (click)="openDoc(h.document_id)" [disabled]="!h.document_id"
                  [title]="h.document_id ? 'Abrir el documento completo' : 'Este fragmento no tiene documento asociado'">
                  <div class="rank">{{ $index + 1 }}</div>
                  <div class="grow">
                    <div class="row sm nowrap">
                      <b class="truncate hit-title">{{ h.title || 'Fragmento' }}</b>
                      <span class="badge {{ typeCls(h.doc_type) }}"><app-icon [name]="typeIcon(h.doc_type)" [size]="12" />{{ labelOf(h.doc_type) }}</span>
                      <div class="spacer"></div>
                      <span class="score shrink-0 {{ simCls(h.score) }}">
                        <span class="bar"><i [style.width.%]="pct(h.score)"></i></span>
                        <span class="num small">{{ h.score | number: '1.2-2' }}</span>
                      </span>
                    </div>
                    <div class="muted small mt-1 clamp-3 pre-wrap">{{ h.content }}</div>
                  </div>
                </button>
              }
            </div>
          } @else if (searched) {
            <div class="state sm">
              <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="search" [size]="20" /></span>
              <h4>Sin resultados</h4>
              <div>Ningún fragmento se parece a «{{ lastQuery }}». Prueba con otras palabras o sube el documento que falta.</div>
            </div>
          } @else {
            <div class="help mt-3">
              Escribe la pregunta como se la haría un agente («cómo puntúo una cuenta», «qué digo en la apertura»).
              El orden y la puntuación que veas aquí son exactamente los que se usan al calificar, investigar y redactar.
            </div>
          }
        </div>
      </div>

      <div class="card">
        <div class="hd">
          <span class="tone-chip tone-info" aria-hidden="true"><app-icon name="folder" /></span>
          <h3>Documentos</h3>
          <div class="spacer"></div>
          <span class="sub">Haz clic en una fila para leer el documento completo</span>
        </div>
        <div class="bd">
          <div class="toolbar">
            <input class="input search" placeholder="Filtrar por título, fuente o contenido…" [(ngModel)]="docFilter" />
            <div class="chips">
              @for (c of typeChips; track c.value) {
                <span class="chip" role="button" tabindex="0" [class.on]="typeFilter === c.value" [attr.aria-pressed]="typeFilter === c.value" (click)="typeFilter = c.value" (keydown.enter)="typeFilter = c.value" (keydown.space)="typeFilter = c.value; $event.preventDefault()">{{ c.label }} <b>{{ c.count }}</b></span>
              }
            </div>
            <span class="count">{{ filtered.length }} de {{ docs.length }}</span>
          </div>

          <app-state-block [loading]="loading" [error]="listError" [empty]="!loading && !docs.length" [skeleton]="5"
            emptyArt="folder" emptyTitle="Aún no hay documentos"
            emptyText="Sube el primer playbook u oferta para que los agentes tengan criterio al calificar y escribir."
            ctaLabel="Subir documento" (cta)="openUpload()">
            @if (filtered.length) {
              <div class="table-wrap">
                <table class="tbl">
                  <thead>
                    <tr>
                      <th>Documento</th><th>Tipo</th><th>Fuente</th><th class="num">Frag.</th><th class="num">Creado</th>
                    </tr>
                  </thead>
                  <tbody>
                    @for (d of filtered; track d.id) {
                      <tr (click)="openDoc(d.id)">
                        <td>
                          <div class="cell-name">{{ d.title }}</div>
                          <div class="cell-sub truncate maxw-md">{{ snippet(d.content_preview) }}</div>
                        </td>
                        <td><span class="badge {{ typeCls(d.doc_type) }}"><app-icon [name]="typeIcon(d.doc_type)" [size]="12" />{{ labelOf(d.doc_type) }}</span></td>
                        <td class="muted small mono truncate maxw-xs">{{ d.source || '—' }}</td>
                        <td class="num">{{ d.chunk_count }}</td>
                        <td class="num muted small">{{ date(d.created_at) }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            } @else {
              <div class="state sm">
                <span class="tone-chip tone-primary" aria-hidden="true"><app-icon name="book" [size]="20" /></span>
                <h4>Ningún documento coincide</h4>
                <div>Cambia el filtro de texto o el tipo seleccionado.</div>
              </div>
            }
          </app-state-block>
        </div>
      </div>
    </div>

    @if (docOpen) {
      <div class="drawer-scrim" (click)="closeDoc()"></div>
      <div class="drawer wide">
        @if (docLoading) {
          <div class="p-5" role="status" aria-label="Cargando documento…">
            <div class="skeleton title"></div><div class="skeleton block mt-4"></div><div class="skeleton block mt-4"></div>
          </div>
        } @else if (detail) {
          <div class="dhd">
            <div class="min-0">
              <h2 class="break">{{ detail.title }}</h2>
              <div class="chips mt-2">
                <span class="badge {{ typeCls(detail.doc_type) }}"><app-icon [name]="typeIcon(detail.doc_type)" [size]="12" />{{ labelOf(detail.doc_type) }}</span>
                <span class="badge gray">{{ detail.chunk_count }} fragmento(s)</span>
                <span class="badge gray">{{ date(detail.created_at) }}</span>
              </div>
            </div>
            <button class="close" (click)="closeDoc()" aria-label="Cerrar"><app-icon name="x" /></button>
          </div>
          <div class="dbd">
            @if (detail.source) {
              <div class="section-title">Fuente</div>
              <div class="small mono muted break">{{ detail.source }}</div>
            }
            <div class="section-title">Contenido ({{ detail.content.length | number }} caracteres)</div>
            <pre class="pre">{{ detail.content }}</pre>
          </div>
        } @else if (docError) {
          <div class="dhd">
            <h2>No se pudo abrir</h2>
            <button class="close" (click)="closeDoc()" aria-label="Cerrar"><app-icon name="x" /></button>
          </div>
          <div class="dbd"><div class="alert error">{{ docError }}</div></div>
        }
      </div>
    }

    @if (uploadOpen) {
      <div class="drawer-scrim" (click)="closeUpload()"></div>
      <div class="drawer">
        <div class="dhd">
          <div>
            <h2>Subir documento</h2>
            <div class="muted small mt-1">Se trocea e indexa al guardar; queda disponible para todos los agentes.</div>
          </div>
          <button class="close" (click)="closeUpload()" aria-label="Cerrar"><app-icon name="x" /></button>
        </div>
        <div class="dbd">
          <form [formGroup]="form" (ngSubmit)="upload()">
            <div class="field">
              <label for="k-title">Título <span class="req">*</span></label>
              <input id="k-title" class="input" formControlName="title" placeholder="Ej.: Objeciones frecuentes y respuestas" />
            </div>
            <div class="field">
              <label>Tipo</label>
              <select class="select" formControlName="doc_type">
                <option value="playbook">Playbook — criterio, guiones, reglas</option>
                <option value="offer">Oferta — producto y diferenciadores</option>
                <option value="company">Ficha de empresa</option>
                <option value="other">Evidencia y notas</option>
              </select>
            </div>
            <div class="field">
              <label for="k-content">Contenido <span class="req">*</span></label>
              <textarea id="k-content" class="input tall" rows="14" formControlName="content" placeholder="Pega aquí el texto completo…"></textarea>
            </div>
            @if (uploadError) { <div class="alert error sm">{{ uploadError }}</div> }
            <div class="form-actions">
              <button class="btn primary" type="submit" [disabled]="form.invalid || saving">
                @if (saving) { <span class="spinner"></span> Indexando… } @else { <app-icon name="upload" /> Subir e indexar }
              </button>
              <button class="btn ghost" type="button" (click)="closeUpload()">Cancelar</button>
            </div>
          </form>
        </div>
      </div>
    }
  `,
})
export class KnowledgePage implements OnInit {
  private api = inject(ApiService);
  private fb = inject(FormBuilder);
  private toast = inject(ToastService);

  typeCls = docTypeClass;
  typeIcon = docTypeIcon;
  simCls = similarityClass;

  docs: KnowledgeDoc[] = [];
  loading = true;
  listError: string | null = null;
  date = fmtDate;

  docFilter = '';
  typeFilter = '';

  query = '';
  lastQuery = '';
  topK = 5;
  hits: KnowledgeHit[] = [];
  searching = false;
  searched = false;
  searchError: string | null = null;

  docOpen = false;
  docLoading = false;
  docError: string | null = null;
  detail: KnowledgeDocDetail | null = null;

  uploadOpen = false;
  saving = false;
  uploadError: string | null = null;
  reindexing = false;

  form = this.fb.group({
    title: ['', Validators.required],
    doc_type: ['playbook'],
    content: ['', Validators.required],
  });

  ngOnInit(): void {
    this.load();
  }

  // --- lista -------------------------------------------------------------

  load(): void {
    this.loading = true;
    this.listError = null;
    this.api.listKnowledge().subscribe({
      next: (d) => {
        this.docs = d;
        this.loading = false;
      },
      error: (e) => {
        this.listError = apiError(e);
        this.loading = false;
        this.toast.error(this.listError);
      },
    });
  }

  get totalChunks(): number {
    return this.docs.reduce((n, d) => n + (d.chunk_count || 0), 0);
  }

  get criterionCount(): number {
    return this.docs.filter((d) => d.doc_type === 'playbook' || d.doc_type === 'offer').length;
  }

  get contextCount(): number {
    return this.docs.length - this.criterionCount;
  }

  /** Un chip por tipo presente, en orden de utilidad y con su conteo. */
  get typeChips(): TypeChip[] {
    const counts = new Map<string, number>();
    for (const d of this.docs) counts.set(d.doc_type, (counts.get(d.doc_type) || 0) + 1);
    const present = [...counts.keys()].sort(
      (a, b) => this.typeRank(a) - this.typeRank(b) || a.localeCompare(b),
    );
    return [
      { value: '', label: 'Todos', count: this.docs.length },
      ...present.map((t) => ({ value: t, label: this.labelOf(t), count: counts.get(t) || 0 })),
    ];
  }

  get filtered(): KnowledgeDoc[] {
    const q = this.docFilter.trim().toLowerCase();
    return this.docs.filter((d) => {
      if (this.typeFilter && d.doc_type !== this.typeFilter) return false;
      if (!q) return true;
      return (
        d.title.toLowerCase().includes(q) ||
        (d.source || '').toLowerCase().includes(q) ||
        d.content_preview.toLowerCase().includes(q)
      );
    });
  }

  private typeRank(t: string): number {
    const i = TYPE_ORDER.indexOf(t);
    return i === -1 ? TYPE_ORDER.length : i;
  }

  labelOf(t: string | null): string {
    return (t && TYPE_LABEL[t]) || t || '—';
  }

  /** Todo documento abre con una cabecera en mayúsculas que repite el título y
   *  una línea «Fuente: …» que ya se muestra en su columna; el resumen útil
   *  empieza después. Sin esto las 41 fichas se ven idénticas en la lista. */
  snippet(text: string): string {
    const lines = (text || '')
      .split('\n')
      .map((l) => l.trim())
      .filter(Boolean);
    const body = lines.filter(
      (l, i) => !(i === 0 && l === l.toUpperCase()) && !l.startsWith('Fuente:'),
    );
    return (body.length ? body : lines).join(' · ');
  }

  // --- búsqueda ----------------------------------------------------------

  search(): void {
    const q = this.query.trim();
    if (!q) return;
    this.searching = true;
    this.searchError = null;
    this.api.searchKnowledge({ query: q, top_k: this.topK }).subscribe({
      next: (r) => {
        this.hits = r.hits;
        this.lastQuery = q;
        this.searching = false;
        this.searched = true;
      },
      error: (e) => {
        this.searchError = apiError(e);
        this.searching = false;
        this.toast.error(this.searchError);
      },
    });
  }

  clearSearch(): void {
    this.query = '';
    this.hits = [];
    this.searched = false;
    this.searchError = null;
  }

  pct(score: number): number {
    return Math.max(4, Math.min(100, Math.round((score || 0) * 100)));
  }

  // --- detalle -----------------------------------------------------------

  openDoc(id: string | null): void {
    if (!id) return;
    this.docOpen = true;
    this.docLoading = true;
    this.docError = null;
    this.detail = null;
    this.api.getKnowledge(id).subscribe({
      next: (d) => {
        this.detail = d;
        this.docLoading = false;
      },
      error: (e) => {
        this.docError = apiError(e);
        this.docLoading = false;
        this.toast.error(this.docError);
      },
    });
  }

  closeDoc(): void {
    this.docOpen = false;
    this.detail = null;
    this.docError = null;
  }

  // --- subida y reindexado -----------------------------------------------

  openUpload(): void {
    this.uploadError = null;
    this.uploadOpen = true;
  }

  closeUpload(): void {
    this.uploadOpen = false;
  }

  upload(): void {
    if (this.form.invalid) return;
    this.saving = true;
    this.uploadError = null;
    const v = this.form.getRawValue();
    this.api.uploadKnowledge({ title: v.title!, content: v.content!, doc_type: v.doc_type! }).subscribe({
      next: (d) => {
        this.saving = false;
        this.uploadOpen = false;
        this.toast.success(`«${d.title}» indexado en ${d.chunk_count} fragmento${d.chunk_count === 1 ? '' : 's'}.`);
        this.form.reset({ doc_type: 'playbook' });
        this.load();
      },
      error: (e) => {
        this.saving = false;
        this.uploadError = apiError(e);
        this.toast.error(this.uploadError);
      },
    });
  }

  /** Reindexar borra y regenera todos los vectores: pide confirmación porque
   *  cuesta una llamada de embeddings por fragmento. */
  reindex(): void {
    if (!confirm(`Se regenerarán los vectores de los ${this.docs.length} documentos. ¿Continuar?`)) return;
    this.reindexing = true;
    this.api.reindexKnowledge().subscribe({
      next: (r) => {
        this.reindexing = false;
        const msg = `Reindexado: ${r.documents} documentos, ${r.chunks} fragmentos${r.failed ? `, ${r.failed} con error` : ''}.`;
        if (r.failed) this.toast.error(msg);
        else this.toast.success(msg);
        this.load();
      },
      error: (e) => {
        this.reindexing = false;
        this.toast.error(apiError(e));
      },
    });
  }
}
