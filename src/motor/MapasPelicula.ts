import * as THREE from 'three';
import type { Lienzo } from './Lienzo';
import type { PeticionPliego, RespuestaPliego } from './mapas.worker';
import type { DatosPelicula } from './tipos';

export type Lugar = [number, number];

interface Pliego {
  textura: THREE.Texture;
  valores: Uint8Array;
}

/** Hacia dónde se mueve cada punto de un fotograma en los vecinos, y a qué distancia está. */
export class MapasPelicula {
  readonly vacio = new THREE.DataTexture(new Uint8Array(1), 1, 1, THREE.RedFormat);
  readonly columnas: number;
  readonly ancho: number;
  readonly alto: number;
  private readonly d: NonNullable<DatosPelicula['mapas']>;
  private readonly pliegos: (Pliego | undefined)[];
  private readonly pedidos = new Map<number, number>();
  private taller?: Worker;

  constructor(private readonly lienzo: Lienzo, private readonly carpeta: string, datos: DatosPelicula) {
    this.d = datos.mapas!;
    this.columnas = this.d.pliego;
    [this.ancho, this.alto] = this.d.tamano;
    this.pliegos = new Array(Math.ceil(datos.fotogramas / this.d.pliego)).fill(undefined);
    this.vacio.needsUpdate = true;
  }

  get completos(): boolean {
    return this.pliegos.every(Boolean);
  }

  /** Pide los pliegos por cercanía al fotograma `k`, de dos en dos. */
  atender(k: number): void {
    if (this.completos) {
      this.taller?.terminate();
      this.taller = undefined;
      return;
    }
    const aqui = Math.floor(k / this.columnas);
    const ahora = performance.now();
    const faltan = this.pliegos.map((_, n) => n).filter((n) => !this.pliegos[n]).sort((a, b) => Math.abs(a - aqui) - Math.abs(b - aqui));
    for (const n of faltan.slice(0, 2)) {
      if (ahora < (this.pedidos.get(n) ?? 0)) continue;
      // Si falla o no contesta, se vuelve a pedir pasado un rato.
      this.pedidos.set(n, ahora + 20000);
      this.taller ??= this.abrir();
      this.taller.postMessage({ n, url: new URL(`${this.carpeta}/mapas/${String(n + 1).padStart(2, '0')}.webp`, location.href).href } satisfies PeticionPliego);
    }
  }

  private abrir(): Worker {
    const t = new Worker(new URL('./mapas.worker.ts', import.meta.url), { type: 'module' });
    t.onmessage = async (e: MessageEvent<RespuestaPliego>) => {
      const r = e.data;
      if ('error' in r) {
        console.warn('No se pudo abrir un pliego de mapas', r.error);
        this.pedidos.set(r.n, performance.now() + 4000);
        return;
      }
      const textura = new THREE.Texture(r.imagen, THREE.UVMapping, THREE.ClampToEdgeWrapping, THREE.ClampToEdgeWrapping, THREE.LinearFilter, THREE.LinearFilter, THREE.RedFormat);
      textura.colorSpace = THREE.NoColorSpace;
      textura.generateMipmaps = false;
      textura.flipY = false;
      textura.needsUpdate = true;
      await this.lienzo.subidas.subir(textura);
      this.pliegos[r.n] = { textura, valores: r.valores };
    };
    return t;
  }

  textura(k: number): THREE.Texture | undefined {
    return this.pliegos[Math.floor(k / this.columnas)]?.textura;
  }

  private lee(k: number, fila: number, [x, y]: Lugar): number | null {
    const v = this.pliegos[Math.floor(k / this.columnas)]?.valores;
    if (!v) return null;
    const { ancho, alto } = this;
    const px = Math.max(0, Math.min(ancho - 1.001, x * ancho - 0.5));
    const py = Math.max(0, Math.min(alto - 1.001, y * alto - 0.5));
    const [i, j] = [Math.floor(px), Math.floor(py)];
    const o = (fila * alto + j) * ancho * this.columnas + (k % this.columnas) * ancho + i;
    const s = ancho * this.columnas;
    const [fx, fy] = [px - i, py - j];
    return ((v[o] * (1 - fx) + v[o + 1] * fx) * (1 - fy) + (v[o + s] * (1 - fx) + v[o + s + 1] * fx) * fy) / 255;
  }

  /** Dónde está en el fotograma siguiente (o en el anterior) lo que en `k` se ve en `p`. */
  mueve(k: number, p: Lugar, sentido: 1 | -1): Lugar | null {
    const f = sentido > 0 ? 0 : 2;
    const [a, b, c, d, e, g, x0, y0, ax, ay] = (sentido > 0 ? this.d.sigue : this.d.viene)[k];
    const [rx, ry] = [this.lee(k, f, p), this.lee(k, f + 1, p)];
    if (rx === null || ry === null) return null;
    return [p[0] + a * p[0] + b * p[1] + c + x0 + rx * ax, p[1] + d * p[0] + e * p[1] + g + y0 + ry * ay];
  }

  /** Distancia inversa de lo que se ve en `p`. */
  cerca(k: number, p: Lugar): number {
    const [min, alcance] = this.d.cerca[k];
    return min + (this.lee(k, 4, p) ?? 0.5) * alcance;
  }

  /** Valores para el sombreador: movimiento de `a` al siguiente, de `b` al anterior, y distancias de ambos. */
  poner(u: Record<string, THREE.IUniform>, a: number, b: number): boolean {
    const [ta, tb] = [this.textura(a), this.textura(b)];
    const hay = !!ta && !!tb;
    u.uMapaA.value = ta ?? this.vacio;
    u.uMapaB.value = tb ?? this.vacio;
    (u.uColumna.value as THREE.Vector2).set(a % this.columnas, b % this.columnas);
    const [s, v] = [this.d.sigue[a], this.d.viene[b]];
    [s, v].forEach((m, i) => {
      (u.uTendencia.value as THREE.Vector3[])[i * 2].set(m[0], m[1], m[2]);
      (u.uTendencia.value as THREE.Vector3[])[i * 2 + 1].set(m[3], m[4], m[5]);
      (u.uResto.value as THREE.Vector4[])[i].set(m[6], m[7], m[8], m[9]);
    });
    (u.uCerca.value as THREE.Vector4).set(...this.d.cerca[a], ...this.d.cerca[b]);
    return hay;
  }
}
