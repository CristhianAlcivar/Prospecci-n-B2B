import { ApiService } from './api.service';
import { ProgressStep } from './models';

/**
 * Sigue el paso a paso de UNA petición larga: `start()` devuelve el id con el
 * que hay que enviarla y consulta su progreso cada 1,5 s; `stop()` deja de
 * consultar y devuelve la traza completa (para guardarla junto al resultado).
 */
export class StepsWatch {
  steps: ProgressStep[] = [];
  private id = '';
  private timer: ReturnType<typeof setInterval> | null = null;

  constructor(private api: ApiService) {}

  start(): string {
    this.clear();
    this.steps = [];
    const id = (this.id = crypto.randomUUID());
    this.timer = setInterval(() => {
      this.api.progress(id).subscribe({
        next: (r) => {
          if (this.timer && this.id === id && r.steps.length >= this.steps.length) this.steps = r.steps;
        },
        error: () => {},
      });
    }, 1500);
    return id;
  }

  /** `done` recibe la traza final (los últimos pasos llegan tras la respuesta). */
  stop(done?: (steps: ProgressStep[]) => void): void {
    const { id, steps } = this;
    this.clear();
    this.steps = [];
    if (!done || !id) return;
    done(steps);
    this.api.progress(id).subscribe({
      next: (r) => {
        if (r.steps.length) done(r.steps);
      },
      error: () => {},
    });
  }

  clear(): void {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }
}
