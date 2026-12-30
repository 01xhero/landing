import gsap from 'gsap';
import { h } from './dom';

/**
 * Una hoja corredera que entra por un lado de la pantalla: menú, ficha y reserva. Es un
 * <dialog>, así que el teclado y los lectores de pantalla se quedan dentro mientras está
 * abierta y Escape la cierra. Se cierra también tirando de su tirador.
 */
export class Hoja {
  readonly raiz: HTMLDialogElement;
  readonly panel: HTMLElement;
  readonly contenido: HTMLElement;
  abierta = false;
  private readonly tirador: HTMLButtonElement;

  constructor(private readonly o: { lado: 'izquierda' | 'derecha'; clase: string; nombre: string; reducido: () => boolean; alAbrir?: () => void; alCerrar?: () => void }) {
    this.contenido = h('div', { class: 'hoja__contenido' });
    this.tirador = h('button', { class: 'hoja__tirador', type: 'button', 'aria-label': 'Cerrar', 'data-cursor': 'Cerrar', alClick: () => void this.cerrar() }, h('i'));
    this.panel = h('div', { class: 'hoja__panel' }, this.contenido, this.tirador);
    this.raiz = h('dialog', { class: `hoja hoja--${o.lado} ${o.clase}`, 'aria-label': o.nombre }, this.panel);
    this.raiz.addEventListener('cancel', (e) => {
      e.preventDefault();
      void this.cerrar();
    });
    // Tocar fuera de la hoja la cierra.
    this.raiz.addEventListener('click', (e) => { if (e.target === this.raiz) void this.cerrar(); });
    this.arrastrable();
    document.body.append(this.raiz);
  }

  /** En un teléfono las hojas suben desde abajo. */
  private get eje(): { prop: 'xPercent' | 'yPercent'; fuera: number } {
    if (innerWidth < innerHeight && innerWidth < 760) return { prop: 'yPercent', fuera: 100 };
    return { prop: 'xPercent', fuera: this.o.lado === 'derecha' ? 100 : -100 };
  }

  async abrir(): Promise<void> {
    if (this.abierta) return;
    this.abierta = true;
    this.o.alAbrir?.();
    this.raiz.showModal();
    this.contenido.scrollTop = 0;
    const { prop, fuera } = this.eje;
    gsap.killTweensOf(this.panel);
    await gsap.fromTo(this.panel, { x: 0, y: 0, xPercent: 0, yPercent: 0, [prop]: fuera }, { [prop]: 0, duration: this.o.reducido() ? 0 : 0.95, ease: 'power3.inOut' });
  }

  async cerrar(): Promise<void> {
    if (!this.abierta) return;
    this.abierta = false;
    this.o.alCerrar?.();
    const { prop, fuera } = this.eje;
    gsap.killTweensOf(this.panel);
    await gsap.to(this.panel, { [prop]: fuera, duration: this.o.reducido() ? 0 : 0.7, ease: 'power3.inOut' });
    if (!this.abierta) this.raiz.close();
  }

  /** El tirador sigue al dedo: si se lleva más allá de un tercio, la hoja se cierra. */
  private arrastrable(): void {
    let inicio: { x: number; y: number } | null = null;
    let parte = 0;
    this.tirador.addEventListener('pointerdown', (e) => {
      inicio = { x: e.clientX, y: e.clientY };
      parte = 0;
      this.tirador.setPointerCapture(e.pointerId);
    });
    this.tirador.addEventListener('pointermove', (e) => {
      if (!inicio) return;
      const { prop, fuera } = this.eje;
      const d = prop === 'xPercent' ? (e.clientX - inicio.x) / this.panel.offsetWidth : (e.clientY - inicio.y) / this.panel.offsetHeight;
      parte = Math.max(0, d * Math.sign(fuera));
      if (parte > 0.01) gsap.set(this.panel, { [prop]: Math.sign(fuera) * parte * 100 });
    });
    const soltar = () => {
      if (!inicio) return;
      inicio = null;
      if (parte > 0.3) void this.cerrar();
      else if (parte > 0.01) gsap.to(this.panel, { [this.eje.prop]: 0, duration: 0.4, ease: 'power3.out' });
    };
    this.tirador.addEventListener('pointerup', soltar);
    this.tirador.addEventListener('pointercancel', soltar);
  }
}
