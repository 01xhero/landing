import gsap from 'gsap';
import { h, letrero } from './dom';

/**
 * La puerta corredera de la casa. Está cerrada mientras se carga lo imprescindible, se
 * abre para empezar y vuelve a cerrarse un momento cuando se salta a un lugar lejano.
 */
export class Puerta {
  private readonly raiz: HTMLElement;
  private readonly hojas: HTMLElement[];
  private readonly carril: HTMLElement;
  private readonly estado: HTMLElement;
  private readonly cifra: HTMLElement;
  private visto = 0;
  private marcha?: gsap.core.Timeline;

  constructor(nombre: string, private readonly reducido: () => boolean) {
    const hoja = (lado: string) => h('div', { class: `puerta__hoja puerta__hoja--${lado}` }, h('i', { class: 'puerta__tirador' }));
    this.hojas = [hoja('izq'), hoja('der')];
    this.carril = h('div', { class: 'puerta__carril' });
    this.cifra = h('span', { class: 'puerta__cifra' }, '0 %');
    this.estado = h('div', { class: 'puerta__estado', role: 'status' }, letrero(nombre), h('span', { class: 'puerta__linea' }, h('span', { class: 'puerta__que' }, 'Abriendo la casa'), this.cifra));
    this.raiz = h('div', { class: 'puerta' }, ...this.hojas, this.carril, this.estado);
    document.body.append(this.raiz);
  }

  /** Espera a que termine la carga enseñando cuánto falta. */
  async esperar(tarea: Promise<unknown>, parte: () => number): Promise<void> {
    let acabada = false;
    const fin = tarea.then(() => (acabada = true));
    const inicio = performance.now();
    await new Promise<void>((ok, mal) => {
      fin.catch(mal);
      const paso = () => {
        const meta = acabada ? 1 : Math.min(0.97, parte());
        this.visto += (meta - this.visto) * 0.24;
        if (acabada && this.visto > 0.985) this.visto = 1;
        this.carril.style.transform = `scaleX(${this.visto.toFixed(4)})`;
        this.cifra.textContent = `${Math.round(this.visto * 100)} %`;
        if (performance.now() - inicio > 15000 && !acabada) this.raiz.querySelector('.puerta__que')!.textContent = 'La conexión va lenta, seguimos cargando';
        if (this.visto < 1) requestAnimationFrame(paso);
        else ok();
      };
      paso();
    });
  }

  async abrir(primera = false): Promise<void> {
    if (this.reducido()) {
      this.raiz.hidden = true;
      return;
    }
    this.marcha?.kill();
    const t = (this.marcha = gsap.timeline());
    if (primera) t.to(this.estado, { autoAlpha: 0, duration: 0.2 }).to(this.carril, { autoAlpha: 0, duration: 0.2 }, '<');
    t.to(this.hojas, { xPercent: (i: number) => (i ? 101 : -101), duration: primera ? 1.3 : 0.8, ease: primera ? 'power3.inOut' : 'power2.inOut' }, primera ? '-=0.1' : 0);
    t.set(this.raiz, { attr: { hidden: '' } });
    await t;
  }

  async cerrar(): Promise<void> {
    if (this.reducido()) return;
    this.marcha?.kill();
    this.estado.hidden = this.carril.hidden = true;
    this.raiz.hidden = false;
    await (this.marcha = gsap.timeline().to(this.hojas, { xPercent: 0, duration: 0.5, ease: 'power2.inOut' }));
  }

  /** No se ha podido empezar: se explica y se ofrece repetir. */
  fallo(mensaje: string): void {
    this.estado.replaceChildren(h('p', {}, mensaje), h('button', { type: 'button', class: 'enlace', alClick: () => location.reload() }, 'Volver a intentarlo'));
  }
}
