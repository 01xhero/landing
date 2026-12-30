/** Cuánto detalle puede mover este equipo. */
export interface Perfil {
  /** Dispositivo táctil de pantalla pequeña. */
  movil: boolean;
  /** Tope de píxeles por punto de pantalla. */
  densidad: number;
  /** Píxeles que se dibujan como mucho por fotograma. */
  tope: number;
  /** Muestras del obturador al moverse. */
  muestras: number;
  /** Fotogramas listos en la gráfica y descargas a la vez. */
  memoria: number;
  simultaneas: number;
  /** Imágenes grandes. */
  grande: boolean;
  /** Conexión lenta o con datos contados: no se descarga lo que quizá no se vea. */
  ahorro: boolean;
}

export function perfilar(): Perfil {
  const tactil = matchMedia('(pointer: coarse)').matches;
  const corto = Math.min(screen.width, screen.height);
  const movil = tactil && corto < 820;
  const n = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean; effectiveType?: string } };
  const memoria = n.deviceMemory ?? (movil ? 4 : 8);
  const nucleos = n.hardwareConcurrency ?? 4;
  const lento = !!n.connection?.saveData || /2g|3g/.test(n.connection?.effectiveType ?? '');
  const flojo = memoria <= 4 || nucleos <= 4;
  return {
    movil,
    densidad: movil ? 2 : flojo ? 1.25 : 2,
    tope: movil ? (flojo ? 1.3e6 : 2.2e6) : flojo ? 2.1e6 : 5.2e6,
    muestras: movil || flojo ? 6 : 10,
    memoria: movil || flojo ? 14 : 26,
    simultaneas: lento ? 1 : movil ? 2 : 3,
    grande: !movil && !flojo && !lento,
    ahorro: lento,
  };
}

/**
 * Ajusta la resolución de dibujo para mantener la fluidez. Baja pronto y sube despacio,
 * y no insiste en un nivel que ya se demostró demasiado alto.
 */
export class Calidad {
  escala = 1;
  private readonly tiempos: number[] = [];
  private techo = 1;
  private estable = 0;
  private pausa = 0;

  constructor(private readonly alCambiar: () => void, private readonly minimo = 0.5) {}

  /** Olvida lo medido: tras cambiar de tamaño, cargar algo o volver a la pestaña. */
  reiniciar(segundos = 0.8): void {
    this.tiempos.length = 0;
    this.pausa = segundos;
  }

  medir(dt: number): void {
    if (this.pausa > 0) {
      this.pausa -= dt;
      return;
    }
    if (dt > 0.25) return this.reiniciar();
    this.tiempos.push(dt);
    if (this.tiempos.length < 45) return;
    const t = [...this.tiempos].sort((a, b) => a - b);
    const medio = t[22];
    const alto = t[38];
    this.tiempos.length = 0;
    if (medio > 1 / 50 || alto > 1 / 34) {
      this.estable = 0;
      if (this.escala <= this.minimo) return;
      this.techo = this.escala;
      this.cambiar(Math.max(this.minimo, this.escala * (medio > 1 / 30 ? 0.72 : 0.85)));
    } else if (this.escala < 1 && ++this.estable > 12) {
      const sube = Math.min(1, this.escala * 1.12);
      // Un nivel que ya falló solo se vuelve a probar tras mucho tiempo sin problemas.
      if (sube < this.techo * 0.99 || this.estable > 60) {
        this.estable = 0;
        this.cambiar(sube);
      }
    }
  }

  private cambiar(v: number): void {
    this.escala = v;
    this.reiniciar(0.6);
    this.alCambiar();
  }
}
