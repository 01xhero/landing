import type { Director, Estado } from '../motor/Director';
import type { EscenaRecorrido, PuntoInteres } from '../motor/tipos';
import { h } from './dom';

interface Marca {
  p: PuntoInteres;
  recurso: string;
  e: HTMLButtonElement;
  visible: boolean;
}

/** Las marcas que acompañan a los objetos de la casa y a sus puertas. */
export class Puntos {
  readonly raiz = h('div', { class: 'puntos' });
  private readonly marcas: Marca[] = [];
  activos = false;

  constructor(private readonly director: Director, private readonly vista: HTMLElement, escenas: EscenaRecorrido[], alElegir: (p: PuntoInteres, boton: HTMLElement) => void) {
    for (const s of escenas) {
      for (const p of s.puntos) {
        const e = h('button', { type: 'button', class: `punto punto--${p.tipo}`, hidden: true, alClick: () => alElegir(p, e) },
          h('span', { class: 'punto__signo' }, h('i'), h('span', { class: 'punto__hueco' }, h('span', { class: 'punto__titulo' }, p.titulo)), h('i')));
        this.raiz.append(e);
        this.marcas.push({ p, recurso: s.recurso, e, visible: false });
      }
    }
  }

  actualizar(e: Estado, recurso: string, menos: boolean): void {
    for (const m of this.marcas) {
      const n = m.p.ancla.toma;
      const [a, b] = m.p.tramo ?? [n - 2, n + 2];
      const toca = this.activos && !menos && m.recurso === recurso && e.u >= a && e.u <= b;
      const v = toca ? this.director.proyectar(m.p.ancla) : null;
      const visible = !!v?.visible;
      if (visible !== m.visible) {
        m.visible = visible;
        if (visible) m.e.hidden = false;
        // Un fotograma de margen para que la entrada se anime.
        requestAnimationFrame(() => m.e.classList.toggle('punto--visible', m.visible));
        if (!visible) setTimeout(() => (m.e.hidden = !m.visible), 380);
      }
      if (v) m.e.style.transform = `translate3d(${(v.x * this.vista.clientWidth).toFixed(1)}px, ${(v.y * this.vista.clientHeight).toFixed(1)}px, 0)`;
    }
  }
}
