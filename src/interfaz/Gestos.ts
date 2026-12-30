import type { Director } from '../motor/Director';
import type { Cursor } from './Cursor';

/** Ratón, dedo y teclado sobre la vista. El scroll vertical lo lleva el navegador. */
export function gestos(vista: HTMLElement, director: Director, cursor: Cursor, o: { menu: () => void; libre: () => boolean }): void {
  let previo: { x: number; y: number; t: number } | null = null;

  window.addEventListener('pointermove', (e) => {
    if (e.pointerType === 'mouse') director.apuntar((e.clientX / innerWidth) * 2 - 1, (e.clientY / innerHeight) * 2 - 1);
  }, { passive: true });
  document.documentElement.addEventListener('pointerleave', () => director.apuntar(0, 0));

  vista.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    previo = { x: e.clientX, y: e.clientY, t: e.timeStamp };
    vista.setPointerCapture(e.pointerId);
    director.coger();
    if (e.pointerType === 'mouse') cursor.agarrar(true);
  });
  vista.addEventListener('pointermove', (e) => {
    if (!previo) return;
    const dt = Math.max(1, e.timeStamp - previo.t) / 1000;
    // Con el dedo, arriba y abajo es andar: solo se gira a los lados.
    director.arrastrar((e.clientX - previo.x) / innerWidth, e.pointerType === 'mouse' ? (e.clientY - previo.y) / innerWidth : 0, dt);
    previo = { x: e.clientX, y: e.clientY, t: e.timeStamp };
  });
  const soltar = () => {
    if (!previo) return;
    previo = null;
    director.dejar();
    cursor.agarrar(false);
  };
  vista.addEventListener('pointerup', soltar);
  vista.addEventListener('pointercancel', soltar);

  window.addEventListener('keydown', (e) => {
    if (!o.libre() || e.ctrlKey || e.metaKey || e.altKey) return;
    if ((e.target as Element).closest?.('input, textarea, select')) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      director.girar(e.key === 'ArrowLeft' ? 1 : -1);
      e.preventDefault();
    } else if (e.key === 'm' || e.key === 'M') o.menu();
  });
}
