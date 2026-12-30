import { PLANO } from '../contenido/plano';
import { Curva } from '../motor/Curva';
import type { EscenaRecorrido } from '../motor/tipos';
import { svg } from './dom';

const POR_TRAMO = 90;

/** El esquema de la casa con el camino andado, el lugar de la cámara y hacia dónde mira. */
export class Plano {
  readonly raiz: SVGElement;
  private readonly hecho: SVGPolylineElement;
  private readonly aqui: SVGElement;
  private readonly zonas = new Map<string, SVGElement>();
  private readonly curvas = new Map<string, Curva<'x' | 'y'>>();
  private readonly puntos: { escena: number; u: number; x: number; y: number }[] = [];
  private andado = -1;

  constructor(private readonly escenas: EscenaRecorrido[], clase: string, alElegir: (escena: number) => void) {
    for (const [recurso, nudos] of Object.entries(PLANO.camino)) this.curvas.set(recurso, new Curva(['x', 'y'], nudos));
    escenas.forEach((s, escena) => {
      const [a, b] = s.tramo;
      for (let i = 0; i <= (a === b ? 0 : POR_TRAMO); i++) {
        const u = a + ((b - a) * i) / POR_TRAMO;
        const p = this.lugar(s.recurso, u);
        if (p) this.puntos.push({ escena, u, ...p });
      }
    });
    const trazo = (d: string, c: string) => svg('path', { d, class: c, 'vector-effect': 'non-scaling-stroke' });
    escenas.forEach((s, escena) => {
      const d = PLANO.zonas[s.id];
      if (!d || !s.menu) return;
      const z = svg('path', { d, class: 'plano__zona', 'data-cursor': s.nombre });
      z.addEventListener('click', (e) => {
        e.stopPropagation();
        alElegir(escena);
      });
      this.zonas.set(s.id, z);
    });
    this.hecho = svg('polyline', { class: 'plano__hecho', 'vector-effect': 'non-scaling-stroke' }) as SVGPolylineElement;
    this.aqui = svg('g', { class: 'plano__aqui' }, svg('path', { d: 'M0 0L-10 -17A20 20 0 0 1 10 -17Z', class: 'plano__vista' }), svg('circle', { r: 2.9, class: 'plano__punto' }));
    this.raiz = svg('svg', { viewBox: PLANO.caja.join(' '), class: `plano ${clase}`.trim(), 'aria-hidden': 'true' },
      trazo(PLANO.planta, 'plano__planta'), ...this.zonas.values(), trazo(PLANO.finas, 'plano__finas'), trazo(PLANO.muros, 'plano__muros'), this.hecho, this.aqui);
  }

  /** Lo que no tiene camino en el plano, como un vuelo de dron, no se sitúa. */
  private lugar(recurso: string, u: number): { x: number; y: number } | undefined {
    return this.curvas.get(recurso)?.en(u);
  }

  /** `giro`: hacia dónde mira la cámara, en radianes y positivo hacia la izquierda. */
  situar(escena: number, u: number, giro: number): void {
    const s = this.escenas[escena];
    const p = this.lugar(s.recurso, u);
    this.aqui.style.display = p ? '' : 'none';
    if (!p) return;
    const grados = (PLANO.rumbo[s.recurso] ?? 0) - (giro * 180) / Math.PI;
    this.aqui.setAttribute('transform', `translate(${p.x.toFixed(2)} ${p.y.toFixed(2)}) rotate(${grados.toFixed(1)})`);
    let n = 0;
    while (n < this.puntos.length && (this.puntos[n].escena < escena || (this.puntos[n].escena === escena && this.puntos[n].u <= u))) n++;
    if (n === this.andado) return;
    this.andado = n;
    this.hecho.setAttribute('points', [...this.puntos.slice(0, n), p].map((q) => `${q.x.toFixed(1)},${q.y.toFixed(1)}`).join(' '));
  }

  /** Resalta el lugar de una escena, o ninguno. */
  resaltar(id: string | null): void {
    this.zonas.forEach((z, k) => z.classList.toggle('plano__zona--activa', k === id));
  }
}
