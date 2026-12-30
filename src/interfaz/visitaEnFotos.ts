import { ALOJAMIENTO } from '../contenido/alojamiento';
import { h } from './dom';
import { Reserva } from './Reserva';

/** Visita sin 3D, para equipos que no pueden dibujar el recorrido. Las imágenes ya están en el HTML. */
export function visitaEnFotos(): void {
  const reserva = new Reserva({ reducido: () => true, alAbrir: () => {}, alCerrar: () => {} });
  document.querySelector('#vista')?.remove();
  document.querySelectorAll<HTMLTemplateElement>('#camino template[data-imagen]').forEach((t, i) => {
    t.replaceWith(h('img', { src: t.dataset.imagen!, alt: '', loading: i ? 'lazy' : 'eager', decoding: 'async' }));
  });
  const enlaces = [...document.querySelectorAll<HTMLElement>('#camino > section[data-menu]')].map((s) => h('a', { class: 'enlace', href: `#${s.id}` }, s.dataset.menu!));
  document.body.prepend(h('header', { class: 'barra' },
    h('span', { class: 'barra__marca' }, ALOJAMIENTO.nombre),
    h('nav', { class: 'barra__enlaces', 'aria-label': 'Principal' }, ...enlaces, h('button', { type: 'button', class: 'enlace', alClick: () => reserva.abrir() }, 'Reservar'))));
  document.querySelector('#camino')!.append(h('section', { class: 'cierre-fotos' },
    h('h2', {}, 'Quédate unos días'), h('button', { type: 'button', class: 'accion', alClick: () => reserva.abrir() }, 'Pedir fechas'), h('p', {}, ALOJAMIENTO.aviso)));
}
