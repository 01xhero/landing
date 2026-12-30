/** Pendientes acotadas: la curva no se pasa de largo entre tramos muy desiguales. */
function pendientes(t: number[], v: number[]): number[] {
  return v.map((_, i) => {
    if (i === 0 || i === v.length - 1) return 0;
    const ha = t[i] - t[i - 1];
    const hb = t[i + 1] - t[i];
    const a = (v[i] - v[i - 1]) / ha;
    const b = (v[i + 1] - v[i]) / hb;
    if (a * b <= 0) return 0;
    const m = (a * hb + b * ha) / (ha + hb);
    return Math.sign(m) * Math.min(Math.abs(m), 2.2 * Math.min(Math.abs(a), Math.abs(b)));
  });
}

/** Curva suave por una lista de valores con nombre. Sirve para la cámara y para cualquier otro parámetro. */
export class Curva<E extends string> {
  private readonly t: number[];
  private readonly v = {} as Record<E, number[]>;
  private readonly m = {} as Record<E, number[]>;

  constructor(private readonly ejes: readonly E[], nudos: ({ en: number } & Record<E, number>)[]) {
    this.t = nudos.map((n) => n.en);
    for (const e of ejes) {
      this.v[e] = nudos.map((n) => n[e]);
      this.m[e] = pendientes(this.t, this.v[e]);
    }
  }

  en(x: number, s = {} as Record<E, number>): Record<E, number> {
    const { t } = this;
    let i = 0;
    while (i < t.length - 2 && t[i + 1] <= x) i++;
    const h = t[i + 1] - t[i];
    const u = Math.max(0, Math.min(1, (x - t[i]) / h));
    const u2 = u * u;
    const u3 = u2 * u;
    for (const e of this.ejes) {
      const v = this.v[e];
      const m = this.m[e];
      s[e] = (2 * u3 - 3 * u2 + 1) * v[i] + (u3 - 2 * u2 + u) * h * m[i] + (3 * u2 - 2 * u3) * v[i + 1] + (u3 - u2) * h * m[i + 1];
    }
    return s;
  }
}
