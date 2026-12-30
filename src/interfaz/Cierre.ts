import { ALOJAMIENTO } from '../contenido/alojamiento';
import type { Estado } from '../motor/Director';
import { h } from './dom';

/** El final: la cámara se ha sentado en la terraza y queda decidir cuándo venir. */
export class Cierre {
  readonly raiz: HTMLElement;
  private abierto = false;

  constructor(private readonly escena: number, o: { reservar: () => void; volver: () => void }) {
    const { whatsapp, telefono, correo, direccion, mapa } = ALOJAMIENTO.contacto as Record<string, string>;
    const contacto = [
      whatsapp && h('a', { href: `https://wa.me/${whatsapp}`, target: '_blank', rel: 'noopener' }, 'WhatsApp'),
      telefono && h('a', { href: `tel:${telefono.replace(/[^+\d]/g, '')}` }, telefono),
      correo && h('a', { href: `mailto:${correo}` }, correo),
      direccion && (mapa ? h('a', { href: mapa, target: '_blank', rel: 'noopener' }, direccion) : h('span', {}, direccion)),
    ].filter(Boolean) as HTMLElement[];
    this.raiz = h('section', { class: 'cierre', 'aria-label': 'Reservar', hidden: true },
      h('div', { class: 'cierre__dentro' },
        h('h2', {}, 'Quédate unos días'),
        h('ul', { class: 'cierre__datos' }, ...ALOJAMIENTO.datos.map((d) => h('li', {}, d))),
        h('div', { class: 'cierre__acciones' },
          h('button', { type: 'button', class: 'accion', alClick: o.reservar }, 'Pedir fechas'),
          h('button', { type: 'button', class: 'enlace', alClick: o.volver }, 'Volver a entrar')),
        contacto.length > 0 && h('p', { class: 'cierre__contacto' }, ...contacto),
        ALOJAMIENTO.aviso && h('p', { class: 'cierre__aviso' }, ALOJAMIENTO.aviso)));
  }

  /** Cuánto se ve, de 0 a 1. */
  actualizar(e: Estado): number {
    const v = e.escena === this.escena && e.t > 0.3 && e.foco < 0.02;
    if (v !== this.abierto) {
      this.abierto = v;
      if (v) this.raiz.hidden = false;
      requestAnimationFrame(() => this.raiz.classList.toggle('cierre--abierto', this.abierto));
      if (!v) setTimeout(() => (this.raiz.hidden = !this.abierto), 700);
    }
    return v ? 1 : 0;
  }
}
