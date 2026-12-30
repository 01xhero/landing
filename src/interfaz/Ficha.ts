import medidas from '../contenido/fotos.json';
import type { Director } from '../motor/Director';
import type { PuntoInteres } from '../motor/tipos';
import { h } from './dom';
import { Hoja } from './Hoja';

/** La hoja que enseña la foto real de lo que se está mirando, con la cámara acercada a ello. */
export class Ficha {
  readonly hoja: Hoja;

  constructor(private readonly director: Director, reducido: () => boolean) {
    this.hoja = new Hoja({ lado: 'derecha', clase: 'ficha', nombre: 'Detalle', reducido, alCerrar: () => director.soltar() });
    director.alSoltar.add(() => void this.hoja.cerrar());
  }

  abrir(p: PuntoInteres): void {
    const fotos = (p.fotos ?? []).map((n, i) => {
      const [ancho, alto] = (medidas as unknown as Record<string, [number, number]>)[n] ?? [3, 4];
      const img = h('img', { src: `media/fotos/${n}.webp`, width: ancho, height: alto, alt: `Foto real: ${p.titulo.toLowerCase()}`, decoding: 'async', loading: i ? 'lazy' : 'eager' });
      const marco = h('figure', { class: 'ficha__foto', style: `aspect-ratio:${ancho}/${alto}` }, img);
      img.addEventListener('error', () => marco.replaceChildren(h('p', { class: 'ficha__falta' }, 'Esta foto no se ha podido cargar.')));
      return marco;
    });
    this.hoja.raiz.setAttribute('aria-label', p.titulo);
    this.hoja.contenido.replaceChildren(
      ...fotos.slice(0, 1),
      h('div', { class: 'ficha__texto' }, h('h2', {}, p.titulo), p.texto && h('p', {}, p.texto)),
      ...fotos.slice(1),
      h('p', { class: 'ficha__nota' }, fotos.length > 1 ? 'Fotos reales de la casa.' : 'Foto real de la casa.'),
    );
    const vertical = innerWidth < innerHeight && innerWidth < 760;
    // El objeto queda en el hueco que deja libre la hoja.
    this.director.enfocar(p.ancla, vertical ? 0 : -0.42, vertical ? 0.52 : 0.05);
    void this.hoja.abrir();
  }
}
