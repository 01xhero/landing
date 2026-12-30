import * as THREE from 'three';

/** Puntos de imagen que se copian de una vez: entre 1 y 2 ms en un equipo medio. */
const FRANJA = 640_000;

/**
 * Pasa las imágenes a la gráfica por franjas, unas pocas en cada fotograma. Así, cargar
 * la habitación siguiente no frena la que se está viendo.
 */
export class Subidas {
  private readonly cola: { paso: () => boolean; fin: () => void }[] = [];

  constructor(private readonly renderer: THREE.WebGLRenderer) {}

  /** Se cumple cuando la textura está entera en la gráfica. */
  subir(t: THREE.Texture): Promise<void> {
    const paso = t.image instanceof ImageBitmap ? this.porFranjas(t, t.image) : () => (this.renderer.initTexture(t), true);
    return new Promise((fin) => this.cola.push({ paso, fin }));
  }

  /** Copia lo que quepa en `ms` milisegundos, y al menos una franja si hay algo pendiente. */
  avanzar(ms: number): void {
    const limite = performance.now() + ms;
    while (this.cola.length) {
      if (this.cola[0].paso()) this.cola.shift()!.fin();
      if (performance.now() >= limite) return;
    }
  }

  private porFranjas(t: THREE.Texture, imagen: ImageBitmap): () => boolean {
    const { renderer: r } = this;
    const gl = r.getContext() as WebGL2RenderingContext;
    const { width: ancho, height: alto } = imagen;
    const filas = Math.max(1, Math.ceil(FRANJA / ancho));
    const formato = t.format === THREE.RedFormat ? gl.RED : gl.RGBA;
    let y = -1;
    return () => {
      if (y < 0) {
        // Reserva la memoria sin copiar nada todavía.
        t.source.dataReady = false;
        r.initTexture(t);
        y = 0;
        return false;
      }
      const { __webglTexture: gpu } = r.properties.get(t) as { __webglTexture?: WebGLTexture };
      if (gpu) {
        const n = Math.min(filas, alto - y);
        r.state.bindTexture(gl.TEXTURE_2D, gpu);
        r.state.pixelStorei(gl.UNPACK_SKIP_ROWS, y);
        gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, y, ancho, n, formato, gl.UNSIGNED_BYTE, imagen);
        r.state.pixelStorei(gl.UNPACK_SKIP_ROWS, 0);
        y += n;
        if (y >= alto && t.generateMipmaps) gl.generateMipmap(gl.TEXTURE_2D);
        r.state.unbindTexture();
        if (y < alto) return false;
      }
      // Entera, o desechada antes de terminar.
      t.source.dataReady = true;
      imagen.close();
      return true;
    };
  }
}
