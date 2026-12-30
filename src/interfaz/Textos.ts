import type { Estado } from '../motor/Director';
import { pared, type EscenaRecorrido } from '../motor/tipos';
import { h } from './dom';

/**
 * Los textos se descubren con el scroll: una hoja vertical los destapa de izquierda a
 * derecha y, más adelante, los vuelve a tapar. Hacia atrás ocurre lo mismo al revés.
 */
export class Textos {
  readonly raiz = h('div', { class: 'textos', 'aria-hidden': 'true' });
  private readonly piezas: { escena: number; desde: number; hasta: number; e: HTMLElement; visto: number }[] = [];
  /** Cuánto se ve ahora el texto más visible, de 0 a 1. */
  presencia = 0;

  constructor(escenas: EscenaRecorrido[]) {
    escenas.forEach((s, escena) => {
      for (const t of s.textos) {
        const e = h('p', { class: 'texto' }, h('span', { class: 'texto__tapa' }, h('span', { class: 'texto__cuerpo' }, t.titulo && h('strong', {}, `${t.titulo}. `), t.cuerpo)), h('i', { class: 'texto__hoja' }));
        this.raiz.append(e);
        this.piezas.push({ escena, desde: t.desde, hasta: t.hasta, e, visto: -1 });
      }
    });
  }

  actualizar(e: Estado, largos: number[]): void {
    this.presencia = 0;
    for (const p of this.piezas) {
      // La entrada y la salida duran siempre lo mismo en pantallas de scroll.
      const largo = largos[p.escena];
      const t = (e.escena - p.escena + (e.escena === p.escena ? e.t : e.escena > p.escena ? 1 : 0)) * largo;
      const lejos = Math.abs(e.escena - p.escena) > 1;
      const entra = lejos ? 0 : pared(e.escena > p.escena ? largo : t, p.desde * largo, p.desde * largo + 0.2);
      const sale = lejos ? 1 : pared(e.escena > p.escena ? largo + 9 : t, p.hasta * largo - 0.16, p.hasta * largo);
      const visto = e.foco > 0.02 ? 0 : entra * (1 - sale);
      this.presencia = Math.max(this.presencia, visto);
      const clave = entra * 10 + sale + (e.foco > 0.02 ? 100 : 0);
      if (clave === p.visto) continue;
      p.visto = clave;
      p.e.hidden = visto <= 0;
      if (visto <= 0) continue;
      p.e.style.setProperty('--a', sale.toFixed(4));
      p.e.style.setProperty('--b', entra.toFixed(4));
      // La hoja va en el borde de lo que se destapa, y se aparta cuando ya se puede leer.
      p.e.style.setProperty('--x', (sale > 0 ? sale : entra).toFixed(4));
      p.e.style.setProperty('--o', Math.max(1 - pared(entra, 0.9, 1), pared(sale, 0, 0.08)).toFixed(3));
    }
  }
}
