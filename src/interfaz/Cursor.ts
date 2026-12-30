import { h } from './dom';

/**
 * El cursor son las dos hojas de la puerta: juntas al pasear, separadas al agarrar la
 * vista para girar, y abiertas con una palabra dentro cuando hay algo que hacer.
 */
export class Cursor {
  private readonly raiz: HTMLElement;
  private readonly palabra: HTMLElement;
  private x = -100;
  private y = -100;
  private pendiente = false;
  private agarrado = false;
  private nota = '';

  constructor() {
    this.palabra = h('span', { class: 'cursor__palabra' });
    this.raiz = h('div', { class: 'cursor', 'aria-hidden': 'true' }, h('i'), h('span', { class: 'cursor__hueco' }, this.palabra), h('i'));
    this.raiz.dataset.modo = 'fuera';
    document.body.append(this.raiz);
    const fino = matchMedia('(hover: hover) and (pointer: fine)');
    const ajustar = () => document.documentElement.classList.toggle('con-cursor', fino.matches);
    fino.addEventListener('change', ajustar);
    ajustar();
    window.addEventListener('pointermove', (e) => {
      if (e.pointerType === 'touch') return;
      this.x = e.clientX;
      this.y = e.clientY;
      this.mirar(e.target as Element);
      if (!this.pendiente) {
        this.pendiente = true;
        requestAnimationFrame(() => {
          this.pendiente = false;
          this.raiz.style.translate = `${this.x}px ${this.y}px`;
        });
      }
    }, { passive: true });
    document.addEventListener('pointerleave', () => this.poner('fuera', ''));
  }

  /** El diálogo abierto está por encima de todo: el cursor se muda a él. */
  mudar(a: HTMLElement | null): void {
    (a ?? document.body).append(this.raiz);
  }

  agarrar(si: boolean): void {
    this.agarrado = si;
    this.poner(si ? 'agarra' : 'libre', '');
  }

  /** Una indicación breve junto al cursor. */
  avisar(texto: string, segundos: number): void {
    if (this.x < 0) return;
    this.nota = texto;
    this.poner('dice', texto);
    setTimeout(() => {
      if (this.nota !== texto) return;
      this.nota = '';
      this.poner('libre', '');
    }, segundos * 1000);
  }

  private mirar(e: Element | null): void {
    if (this.agarrado) return;
    const con = e?.closest?.('[data-cursor]') as HTMLElement | null;
    const boton = e?.closest?.('a, button, input, textarea, select, label');
    if (con && con.dataset.cursor) this.poner('dice', con.dataset.cursor);
    else if (boton?.matches('input, textarea, select')) this.poner('escribe', '');
    else if (boton) this.poner(boton.classList.contains('punto') ? 'oculto' : 'toca', '');
    else if (this.nota) this.poner('dice', this.nota);
    else this.poner('libre', '');
  }

  private poner(modo: string, texto: string): void {
    if (this.raiz.dataset.modo !== modo) this.raiz.dataset.modo = modo;
    if (texto && this.palabra.textContent !== texto) this.palabra.textContent = texto;
  }
}
