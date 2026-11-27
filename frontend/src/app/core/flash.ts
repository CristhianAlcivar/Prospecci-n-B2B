/** Lo que dura la clase: un poco más que la animación `.flash` de styles.scss (1,2 s). */
export const FLASH_MS = 1300;

/**
 * Destello único sobre lo recién creado o actualizado: la plantilla pone
 * `[class.flash]="flash.has(key)"` y el componente llama a `mark(key)` tras la
 * acción. Con `prefers-reduced-motion` la regla global de styles.scss deja la
 * animación en ~0 ms, así que no hay destello.
 */
export class Flash {
  private on = new Set<string>();
  private timers = new Map<string, ReturnType<typeof setTimeout>>();

  mark(...keys: (string | null | undefined)[]): void {
    for (const key of keys) {
      if (!key) continue;
      const prev = this.timers.get(key);
      if (prev) clearTimeout(prev);
      this.on.add(key);
      this.timers.set(
        key,
        setTimeout(() => {
          this.on.delete(key);
          this.timers.delete(key);
        }, FLASH_MS),
      );
    }
  }

  has(key: string | null | undefined): boolean {
    return !!key && this.on.has(key);
  }

  clear(): void {
    this.timers.forEach((t) => clearTimeout(t));
    this.timers.clear();
    this.on.clear();
  }
}

/** Claves de los elementos nuevos o cambiados entre dos listas (por `id`). */
export function changedIds<T extends { id: string }>(prev: T[], next: T[]): string[] {
  const before = new Map(prev.map((x) => [x.id, JSON.stringify(x)]));
  return next.filter((x) => before.get(x.id) !== JSON.stringify(x)).map((x) => x.id);
}
