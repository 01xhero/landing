import { acotar } from './tipos';

/**
 * El scroll del navegador convertido en posición del recorrido, medida en pantallas.
 * Un seguidor amortiguado va detrás: arranca y se detiene con suavidad, cambia de sentido
 * sin tirones y nunca corre más de lo que se puede mirar.
 */
export class Desplazamiento {
  /** Posición suavizada. */
  posicion = 0;
  velocidad = 0;
  /** Segundos desde el último movimiento. */
  quieto = 0;
  bloqueado = false;
  private viaje?: { desde: number; hasta: number; t: number; dura: number; fin: () => void };
  private ultimo = -1;

  constructor(private readonly total: () => number, private readonly alIntervenir: () => void) {
    const parar = () => {
      this.interrumpir();
      this.alIntervenir();
    };
    addEventListener('wheel', parar, { passive: true });
    addEventListener('touchmove', parar, { passive: true });
  }

  private get recorrible(): number {
    return Math.max(1, document.documentElement.scrollHeight - innerHeight);
  }

  /** Adonde apunta la barra de desplazamiento. */
  get destino(): number {
    return acotar(scrollY / this.recorrible, 0, 1) * this.total();
  }

  get viajando(): boolean {
    return !!this.viaje;
  }

  private situar(s: number): void {
    scrollTo({ top: (s / this.total()) * this.recorrible, behavior: 'instant' });
  }

  /** Lleva el recorrido hasta un punto, andando. */
  viajar(hasta: number, segundos: number): Promise<void> {
    this.interrumpir();
    return new Promise((fin) => {
      this.viaje = { desde: this.destino, hasta, t: 0, dura: segundos, fin };
    });
  }

  interrumpir(): void {
    const v = this.viaje;
    this.viaje = undefined;
    v?.fin();
  }

  /** Aparece en un punto sin recorrer el camino. */
  saltar(a: number): void {
    this.interrumpir();
    this.situar(a);
    this.posicion = a;
    this.velocidad = 0;
    this.quieto = 0;
  }

  /** Avanza el tiempo. `libre` dice si el recorrido puede estar en una posición (si ya está cargada). */
  avanzar(dt: number, libre: (s: number) => boolean): void {
    const v = this.viaje;
    if (v) {
      v.t = Math.min(1, v.t + dt / v.dura);
      const e = v.t < 0.5 ? 4 * v.t ** 3 : 1 - (-2 * v.t + 2) ** 3 / 2;
      this.situar(v.desde + (v.hasta - v.desde) * e);
      if (v.t >= 1) this.interrumpir();
    }
    const d = this.bloqueado ? this.posicion : this.destino;
    this.quieto = Math.abs(d - this.ultimo) > 1e-4 ? 0 : this.quieto + dt;
    this.ultimo = d;
    // Muelle con amortiguación crítica, en pasos cortos para que no dependa de los fotogramas por segundo.
    const w = 11;
    const lejos = Math.abs(d - this.posicion);
    const tope = 2.2 + 1.8 * Math.max(0, lejos - 0.7);
    const n = Math.max(1, Math.ceil(dt / 0.008));
    const h = dt / n;
    for (let i = 0; i < n; i++) {
      this.velocidad += (w * w * (d - this.posicion) - 2 * w * this.velocidad) * h;
      this.velocidad = acotar(this.velocidad, -tope, tope);
      const sig = this.posicion + this.velocidad * h;
      if (!libre(sig)) {
        this.velocidad = 0;
        break;
      }
      this.posicion = sig;
    }
    if (lejos < 2e-4 && Math.abs(this.velocidad) < 1e-3) {
      this.posicion = d;
      this.velocidad = 0;
    }
  }
}
