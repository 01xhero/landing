import type { EscenaRecorrido } from '../motor/tipos';
import { h, letrero, signo } from './dom';
import { Hoja } from './Hoja';
import type { Plano } from './Plano';

/** El tablero de letras de la casa: los espacios, el plano y los ajustes. */
export class Menu {
  readonly hoja: Hoja;
  private readonly filas: { escena: number; e: HTMLButtonElement }[] = [];

  constructor(escenas: EscenaRecorrido[], plano: Plano, o: {
    ir: (escena: number) => void;
    reservar: () => void;
    reducido: () => boolean;
    alReducir: (si: boolean) => void;
    alAbrir: () => void;
    alCerrar: () => void;
  }) {
    this.hoja = new Hoja({ lado: 'izquierda', clase: 'menu', nombre: 'Espacios de la casa', reducido: o.reducido, alAbrir: o.alAbrir, alCerrar: o.alCerrar });
    const lista = h('ul', { class: 'menu__lista' });
    escenas.forEach((s, escena) => {
      if (!s.menu) return;
      const e = h('button', { type: 'button', class: 'menu__fila', alClick: () => { void this.hoja.cerrar(); o.ir(escena); } }, signo(), letrero(s.nombre));
      // Pasar por un espacio enseña qué parte del camino es.
      const ver = () => plano.resaltar(s.id);
      const dejar = () => plano.resaltar(null);
      e.addEventListener('pointerenter', ver);
      e.addEventListener('focus', ver);
      e.addEventListener('pointerleave', dejar);
      e.addEventListener('blur', dejar);
      lista.append(h('li', {}, e));
      this.filas.push({ escena, e });
    });
    const calma = h('input', { type: 'checkbox', checked: o.reducido(), alChange: (e) => o.alReducir((e.target as HTMLInputElement).checked) });
    const teclas = h('p', { class: 'menu__teclas' }, 'Flechas arriba y abajo para andar, izquierda y derecha para mirar, M para este menú.');
    this.hoja.contenido.append(
      h('div', { class: 'menu__cuerpo' }, h('nav', { 'aria-label': 'Espacios' }, lista), h('div', { class: 'menu__plano' }, plano.raiz)),
      h('div', { class: 'menu__pie' },
        h('div', { class: 'menu__ajustes' },
          h('button', { type: 'button', class: 'enlace', alClick: () => { void this.hoja.cerrar(); o.reservar(); } }, 'Reservar'),
          h('label', { class: 'opcion' }, calma, h('span', { class: 'opcion__marca', 'aria-hidden': 'true' }), h('span', {}, 'Sin movimiento de cámara'))),
        teclas));
  }

  marcar(escena: number): void {
    // Las escenas de paso cuentan como la última con nombre propio.
    let actual = -1;
    for (const f of this.filas) if (f.escena <= escena) actual = f.escena;
    for (const f of this.filas) {
      if (f.escena === actual) f.e.setAttribute('aria-current', 'location');
      else f.e.removeAttribute('aria-current');
    }
  }
}
