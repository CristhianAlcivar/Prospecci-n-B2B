import { DecimalPipe } from '@angular/common';
import { Component, OnInit, inject } from '@angular/core';
import { FormBuilder, FormsModule, ReactiveFormsModule, Validators } from '@angular/forms';

import { ApiService } from '../core/api.service';
import { KnowledgeDoc, KnowledgeDocDetail, KnowledgeHit } from '../core/models';
import { apiError, fmtDate } from '../core/util';
import { StateBlock } from '../shared/state-block';

/** Etiqueta y color de cada valor de KnowledgeType (el backend manda la clave cruda). */
const TYPE_META: Record<string, { label: string; badge: string }> = {
  playbook: { label: 'Playbook', badge: 'blue' },
  offer: { label: 'Oferta', badge: 'green' },
  company: { label: 'Ficha de empresa', badge: 'amber' },
  conversation: { label: 'Conversación', badge: 'gray' },
  profile: { label: 'Perfil', badge: 'gray' },
  lead: { label: 'Lead', badge: 'gray' },
  other: { label: 'Evidencia y notas', badge: 'gray' },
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
  imports: [ReactiveFormsModule, FormsModule, StateBlock, DecimalPipe],
  styles: [
    `
      .chips { display: flex; gap: 6px; flex-wrap: wrap; }
      .chip {
        cursor: pointer; border: 1px solid var(--border); background: var(--surface);
        border-radius: 999px; padding: 5px 12px; font-size: 12.5px; color: var(--muted);
      }
      .chip.on { background: var(--primary); color: #fff; border-color: var(--primary); }
      .chip b { font-variant-numeric: tabular-nums; opacity: 0.75; margin-left: 3px; }

      /* Resultados de la búsqueda: cada uno es el fragmento exacto que recibiría
         un agente, así que se muestra tal cual y se puede abrir su documento. */
      .hits { display: flex; flex-direction: column; gap: 8px; margin-top: 14px; }
      .hit {
        display: flex; gap: 12px; width: 100%; text-align: left; font: inherit; color: inherit;
        padding: 11px 13px; border: 1px solid var(--border); border-radius: 10px;
        background: var(--surface); cursor: pointer;
      }
      .hit:hover:not(:disabled) { background: var(--surface-2); border-color: var(--border-strong); }
      .hit:disabled { cursor: default; }
      .rank {
        width: 22px; height: 22px; flex-shrink: 0; border-radius: 6px; font-size: 11.5px;
        font-weight: 700; background: var(--primary-soft); color: var(--primary);
        display: flex; align-items: center; justify-content: center;
      }
      .snippet {
        margin-top: 5px; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
        overflow: hidden; white-space: pre-wrap;
      }
      .hint { margin-top: 12px; color: var(--muted); font-size: 12.5px; }

      .num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
      /* Un documento largo necesita más de los 460px del cajón por defecto. */
      .drawer.wide { width: 660px; }
      .doc-body {
        white-space: pre-wrap; word-break: break-word; margin: 0; padding: 13px;
        font: 12.5px/1.6 ui-monospace, 'SF Mono', Menlo, Consolas, monospace;
        background: var(--surface-2); border: 1px solid var(--border); border-radius: 8px;
      }
    `,
  ],
  template: `
    <div class="topbar">
      <div>
        <h1>Base de conocimiento</h1>
        <div class="sub">Lo que los agentes leen antes de calificar, investigar o escribir: playbooks, oferta, ICP y fichas de cuenta.</div>
      </div>
      <div class="spacer"></div>
      <button class="btn" (click)="reindex()" [disabled]="reindexing"
        title="Vuelve a generar los vectores de todos los documentos. Hace falta tras cambiar el modelo o la dimensión de embeddings.">
        @if (reindexing) {
          <span class="spinner" style="width:12px;height:12px;border-width:2px"></span> Reindexando…
        } @else { ↻ Reindexar }
      </button>
      <button class="btn primary" (click)="openUpload()" style="margin-left:8px">+ Subir documento</button>
    </div>

    <div class="page">
      @if (error) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--neg); background:var(--neg-bg); border:1px solid #fecaca">⚠️ {{ error }}</div>
      }
      @if (notice) {
        <div style="margin-bottom:12px; padding:10px 14px; border-radius:10px; color:var(--pos); background:var(--pos-bg); border:1px solid #bbf7d0">✓ {{ notice }}</div>
      }

      <div class="grid cols-4" style="margin-bottom:16px">
        <div class="kpi">
          <div class="label">Documentos</div>
          <div class="value">{{ docs.length }}</div>
          <div class="delta muted">en este workspace</div>
        </div>
        <div class="kpi">
          <div class="label">Fragmentos indexados</div>
          <div class="value">{{ totalChunks }}</div>
          <div class="delta muted">vectores buscables</div>
        </div>
        <div class="kpi">
          <div class="label">Criterio comercial</div>
          <div class="value">{{ criterionCount }}</div>
          <div class="delta muted">playbooks, ICP y oferta</div>
        </div>
        <div class="kpi">
          <div class="label">Contexto de cuentas</div>
          <div class="value">{{ contextCount }}</div>
          <div class="delta muted">fichas y evidencia</div>
        </div>
      </div>

      <div class="card" style="margin-bottom:16px">
        <div class="hd">
          <h3>Probar la recuperación</h3>
          <div class="spacer"></div>
          <span class="muted small">Devuelve los mismos fragmentos que recibe un agente</span>
        </div>
        <div class="bd">
          <div class="toolbar" style="margin-bottom:0">
            <input class="input" style="flex:1; min-width:240px" placeholder="Ej.: ¿cuándo descarto una cuenta?"
              [(ngModel)]="query" (keyup.enter)="search()" />
            <select class="select" [(ngModel)]="topK">
              <option [ngValue]="5">5 fragmentos</option>
              <option [ngValue]="10">10 fragmentos</option>
              <option [ngValue]="20">20 fragmentos</option>
            </select>
            <button class="btn primary" (click)="search()" [disabled]="searching || !query.trim()">Buscar</button>
            @if (searched) { <button class="btn ghost" (click)="clearSearch()">Limpiar</button> }
          </div>

          @if (searchError) { <div class="err-text" style="margin-top:10px">{{ searchError }}</div> }

          @if (searching) {
            <div class="state"><span class="spinner"></span></div>
          } @else if (hits.length) {
            <div class="hits">
              @for (h of hits; track $index) {
                <button class="hit" (click)="openDoc(h.document_id)" [disabled]="!h.document_id"
                  [title]="h.document_id ? 'Abrir el documento completo' : 'Este fragmento no tiene documento asociado'">
                  <div class="rank">{{ $index + 1 }}</div>
                  <div style="flex:1; min-width:0">
                    <div class="flex" style="gap:8px">
                      <b class="truncate">{{ h.title || 'Fragmento' }}</b>
                      <span class="badge {{ badgeOf(h.doc_type) }}">{{ labelOf(h.doc_type) }}</span>
                      <div class="spacer"></div>
                      <span class="score">
                        <span class="bar"><i [style.width.%]="pct(h.score)" [style.background]="scoreColor(h.score)"></i></span>
                        <span class="num small">{{ h.score | number: '1.2-2' }}</span>
                      </span>
                    </div>
                    <div class="muted small snippet">{{ h.content }}</div>
                  </div>
                </button>
              }
            </div>
          } @else if (searched) {
            <div class="state">
              <div class="ico">🔍</div>
              <h4>Sin resultados</h4>
              <div>Ningún fragmento se parece a «{{ lastQuery }}». Prueba con otras palabras o sube el documento que falta.</div>
            </div>
          } @else {
            <div class="hint">
              Escribe la pregunta como se la haría un agente («cómo puntúo una cuenta», «qué digo en la apertura»).
              El orden y la puntuación que veas aquí son exactamente los que se usan al calificar, investigar y redactar.
            </div>
          }
        </div>
      </div>

      <div class="card">
        <div class="bd">
          <div class="toolbar">
            <input class="input" style="max-width:320px" placeholder="Filtrar por título, fuente o contenido…" [(ngModel)]="docFilter" />
            <div class="chips">
              @for (c of typeChips; track c.value) {
                <span class="chip" [class.on]="typeFilter === c.value" (click)="typeFilter = c.value">{{ c.label }} <b>{{ c.count }}</b></span>
              }
            </div>
            <div class="spacer"></div>
            <span class="muted small">{{ filtered.length }} de {{ docs.length }}</span>
          </div>

          <app-state-block [loading]="loading" [error]="listError" [empty]="!loading && !docs.length"
            emptyTitle="Sin documentos" emptyText="Sube el primer playbook u oferta para que los agentes tengan criterio.">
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
                          <div class="cell-sub truncate" style="max-width:520px">{{ snippet(d.content_preview) }}</div>
                        </td>
                        <td><span class="badge {{ badgeOf(d.doc_type) }}">{{ labelOf(d.doc_type) }}</span></td>
                        <td class="muted small mono truncate" style="max-width:220px">{{ d.source || '—' }}</td>
                        <td class="num">{{ d.chunk_count }}</td>
                        <td class="num muted small">{{ date(d.created_at) }}</td>
                      </tr>
                    }
                  </tbody>
                </table>
              </div>
            } @else {
              <div class="state">
                <div class="ico">🗂️</div>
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
          <div class="state"><span class="spinner"></span></div>
        } @else if (detail) {
          <div class="dhd">
            <div style="min-width:0">
              <h2 style="font-size:17px">{{ detail.title }}</h2>
              <div class="chips" style="margin-top:8px">
                <span class="badge {{ badgeOf(detail.doc_type) }}">{{ labelOf(detail.doc_type) }}</span>
                <span class="badge gray">{{ detail.chunk_count }} fragmento(s)</span>
                <span class="badge gray">{{ date(detail.created_at) }}</span>
              </div>
            </div>
            <button class="close" (click)="closeDoc()">✕</button>
          </div>
          <div class="dbd">
            @if (detail.source) {
              <div class="section-title" style="margin-top:0">Fuente</div>
              <div class="small mono muted" style="word-break:break-word">{{ detail.source }}</div>
            }
            <div class="section-title">Contenido ({{ detail.content.length | number }} caracteres)</div>
            <pre class="doc-body">{{ detail.content }}</pre>
          </div>
        } @else if (docError) {
          <div class="dhd">
            <h2 style="font-size:17px">No se pudo abrir</h2>
            <button class="close" (click)="closeDoc()">✕</button>
          </div>
          <div class="dbd"><div class="err-text">{{ docError }}</div></div>
        }
      </div>
    }

    @if (uploadOpen) {
      <div class="drawer-scrim" (click)="closeUpload()"></div>
      <div class="drawer">
        <div class="dhd">
          <div>
            <h2 style="font-size:17px">Subir documento</h2>
            <div class="muted small">Se trocea e indexa al guardar; queda disponible para todos los agentes.</div>
          </div>
          <button class="close" (click)="closeUpload()">✕</button>
        </div>
        <div class="dbd">
          <form [formGroup]="form" (ngSubmit)="upload()">
            <div class="field">
              <label>Título *</label>
              <input class="input" formControlName="title" placeholder="Ej.: Objeciones frecuentes y respuestas" />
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
              <label>Contenido *</label>
              <textarea class="input" rows="14" formControlName="content" placeholder="Pega aquí el texto completo…"></textarea>
            </div>
            @if (uploadError) { <div class="err-text" style="margin-bottom:8px">{{ uploadError }}</div> }
            <div class="flex">
              <button class="btn primary" type="submit" [disabled]="form.invalid || saving">
                {{ saving ? 'Indexando…' : 'Subir e indexar' }}
              </button>
              <button class="btn" type="button" (click)="closeUpload()">Cancelar</button>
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

  docs: KnowledgeDoc[] = [];
  loading = true;
  listError: string | null = null;
  error: string | null = null;
  notice: string | null = null;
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
    return (t && TYPE_META[t]?.label) || t || '—';
  }

  badgeOf(t: string | null): string {
    return (t && TYPE_META[t]?.badge) || 'gray';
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

  scoreColor(score: number): string {
    if (score >= 0.55) return 'var(--pos)';
    if (score >= 0.4) return 'var(--warm)';
    return 'var(--muted-2)';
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
        this.notice = `«${d.title}» indexado en ${d.chunk_count} fragmento(s).`;
        this.form.reset({ doc_type: 'playbook' });
        this.load();
      },
      error: (e) => {
        this.saving = false;
        this.uploadError = apiError(e);
      },
    });
  }

  /** Reindexar borra y regenera todos los vectores: pide confirmación porque
   *  cuesta una llamada de embeddings por fragmento. */
  reindex(): void {
    if (!confirm(`Se regenerarán los vectores de los ${this.docs.length} documentos. ¿Continuar?`)) return;
    this.reindexing = true;
    this.error = null;
    this.notice = null;
    this.api.reindexKnowledge().subscribe({
      next: (r) => {
        this.reindexing = false;
        this.notice = `Reindexado: ${r.documents} documentos, ${r.chunks} fragmentos${r.failed ? `, ${r.failed} con error` : ''}.`;
        this.load();
      },
      error: (e) => {
        this.reindexing = false;
        this.error = apiError(e);
      },
    });
  }
}
