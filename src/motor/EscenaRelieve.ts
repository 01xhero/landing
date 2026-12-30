import * as THREE from 'three';
import { imagen, json } from './descargas';
import type { Lienzo } from './Lienzo';
import type { PeticionRelieve, RespuestaRelieve } from './relieve.worker';
import { FRAG_RELIEVE } from './sombreadores/relieve';
import { Curva } from './Curva';
import { acotar, type Ancla, type EnPantalla, type EscenaRender, type Fotograma } from './tipos';

/** Dónde está la cámara en un momento de la escena. */
export interface VistaRelieve {
  /** Momento de la escena, de 0 a 1. */
  en: number;
  /** Desplazamiento respecto a quien hizo la foto, en metros: derecha, arriba y adelante. */
  x: number;
  y: number;
  z: number;
  /** Punto de la foto que queda en el centro, de 0 a 1. */
  miraX: number;
  miraY: number;
  /** Ángulo que abarca la pantalla a lo ancho, en grados. */
  campo: number;
}

export interface OpcionesRelieve {
  /** Carpeta que escribe tools/medios/relieve.py. */
  carpeta: string;
  /** Variante de color para la pantalla: «color» o «color_m». */
  color: string;
  apaisado: VistaRelieve[];
  vertical: VistaRelieve[];
  viento: boolean;
}

interface DatosRelieve {
  ancho: number;
  alto: number;
  relieve: [number, number];
  focal: number;
  cercania: number;
  /** Hacia abajo, en los ejes de la foto: permite enderezar una foto inclinada. */
  plomada: [number, number, number];
}

const EJES = ['x', 'y', 'z', 'miraX', 'miraY', 'campo'] as const;
type Vista = Record<(typeof EJES)[number], number>;

/** Una fotografía por la que se puede mover la cámara, porque se conoce la distancia de cada punto. */
export class EscenaRelieve implements EscenaRender {
  private readonly material: THREE.RawShaderMaterial;
  private readonly curvas: { apaisado: Curva<(typeof EJES)[number]>; vertical: Curva<(typeof EJES)[number]> };
  private datos?: DatosRelieve;
  private relieve?: Uint16Array;
  private texturas: THREE.Texture[] = [];
  private fase: 'nada' | 'cargando' | 'lista' = 'nada';
  private parte = 0;
  private espera = 0;
  private intentos = 0;
  private hayPrevia = false;
  /** Ejes de la foto ya enderezados. */
  private readonly ejes = new THREE.Matrix4();
  private readonly giro = new THREE.Matrix4();
  private readonly pos = new THREE.Vector3();
  private readonly tan = new THREE.Vector2();

  constructor(private readonly lienzo: Lienzo, private readonly o: OpcionesRelieve) {
    const v2 = () => ({ value: new THREE.Vector2() });
    this.material = lienzo.material(FRAG_RELIEVE, {
      uColor: { value: null }, uFondo: { value: null }, uRelieve: { value: null }, uGiro: { value: new THREE.Matrix3() }, uGiroPrevio: { value: new THREE.Matrix3() },
      uPos: { value: this.pos }, uPosPrevia: { value: new THREE.Vector3() }, uTan: { value: this.tan }, uTanPrevia: v2(), uLente: v2(), uRes: v2(),
      uCerca: { value: 1 }, uTiempo: { value: 0 }, uViento: { value: o.viento ? 1 : 0 },
    });
    this.curvas = { apaisado: new Curva(EJES, o.apaisado), vertical: new Curva(EJES, o.vertical) };
  }

  // ── Recursos ────────────────────────────────────────────────────────────────

  atender(): void {
    if (this.fase === 'nada' && performance.now() > this.espera) void this.cargar();
  }

  lista(): boolean {
    return this.fase === 'lista';
  }

  avance(): number {
    return this.fase === 'lista' ? 1 : this.parte * 0.96;
  }

  private async cargar(): Promise<void> {
    this.fase = 'cargando';
    const { carpeta, color } = this.o;
    const r = this.lienzo.renderer;
    try {
      const d = await json<DatosRelieve>(`${carpeta}/relieve.json`);
      const [c, f, q] = await Promise.all([
        imagen(`${carpeta}/${color}.webp`, r, undefined, (v) => (this.parte = v)),
        imagen(`${carpeta}/fondo.webp`, r),
        leerRelieve(`${carpeta}/relieve.bin`, d),
      ]);
      const t = new THREE.DataTexture(q, d.relieve[0], d.relieve[1], THREE.RGFormat, THREE.HalfFloatType);
      t.minFilter = t.magFilter = THREE.LinearFilter;
      t.needsUpdate = true;
      await Promise.all([c, f, t].map((x) => this.lienzo.subidas.subir(x)));
      this.texturas = [c, f, t];
      this.relieve = q;
      this.datos = d;
      const u = this.material.uniforms;
      u.uColor.value = c;
      u.uFondo.value = f;
      u.uRelieve.value = t;
      (u.uLente.value as THREE.Vector2).set(2 * d.focal, (2 * d.focal * d.ancho) / d.alto);
      // Ejes nivelados: abajo es la plomada; adelante, hacia donde miraba la foto.
      const abajo = new THREE.Vector3(...d.plomada).normalize();
      const frente = new THREE.Vector3(0, 0, 1).addScaledVector(abajo, -abajo.z).normalize();
      this.ejes.makeBasis(new THREE.Vector3().crossVectors(abajo, frente), abajo, frente);
      this.fase = 'lista';
    } catch (err) {
      console.warn('No se pudo cargar la escena con relieve', err);
      this.fase = 'nada';
      this.espera = performance.now() + Math.min(15000, 600 * 2 ** ++this.intentos);
    }
  }

  soltar(): void {
    this.texturas.splice(0).forEach((t) => t.dispose());
    this.relieve = this.datos = undefined;
    this.fase = 'nada';
    this.hayPrevia = false;
  }

  calentar(): Promise<void> {
    return this.lienzo.compilar(this.material);
  }

  redimensionar(): void {
    this.hayPrevia = false;
  }

  // ── Cámara ──────────────────────────────────────────────────────────────────

  private vista(u: number, f: Fotograma): Vista {
    return this.curvas[f.ancho > f.alto ? 'apaisado' : 'vertical'].en(acotar(u, 0, 1));
  }

  /** Dirección en los ejes nivelados del rayo que pasa por un punto de la foto. */
  private rayo(x: number, y: number): THREE.Vector3 {
    const { focal, ancho, alto } = this.datos!;
    const d = new THREE.Vector3((x * 2 - 1) / (2 * focal), ((y * 2 - 1) * alto) / ancho / (2 * focal), 1);
    return d.applyMatrix4(this.ejes.clone().transpose());
  }

  /** Lugar de un punto de la foto, en metros y en los ejes de la foto. */
  private lugar(x: number, y: number): THREE.Vector3 {
    const { focal, ancho, alto, relieve: [w, h] } = this.datos!;
    const i = Math.min(h - 1, Math.floor(y * h)) * w + Math.min(w - 1, Math.floor(x * w));
    const q = Math.max(THREE.DataUtils.fromHalfFloat(this.relieve![i * 2]), 0.02);
    return new THREE.Vector3((x * 2 - 1) / (2 * focal), ((y * 2 - 1) * alto) / ancho / (2 * focal), 1).divideScalar(q);
  }

  limites(u: number, f: Fotograma): [number, number] {
    if (!this.datos) return [0, 0];
    const v = this.vista(u, f);
    const c = this.rayo(v.miraX, v.miraY);
    const g = Math.atan2(c.x, c.z);
    const medio = THREE.MathUtils.degToRad(v.campo) / 2;
    const [a, b] = [0.02, 0.98].map((x) => { const d = this.rayo(x, v.miraY); return Math.atan2(d.x, d.z); });
    return [Math.min(0, -(b - medio - g)), Math.max(0, g - (a + medio))];
  }

  rumbo(u: number, f: Fotograma): number {
    if (!this.datos) return 0;
    const v = this.vista(u, f);
    const c = this.rayo(v.miraX, v.miraY);
    return -Math.atan2(c.x, c.z);
  }

  private encuadrar(u: number, f: Fotograma): void {
    const v = this.vista(u, f);
    const un = this.material.uniforms;
    (un.uPosPrevia.value as THREE.Vector3).copy(this.pos);
    (un.uTanPrevia.value as THREE.Vector2).copy(this.tan);
    (un.uGiroPrevio.value as THREE.Matrix3).setFromMatrix4(this.giro);
    const c = this.rayo(v.miraX, v.miraY);
    let g = Math.atan2(c.x, c.z) - f.mirada.guinada;
    let p = Math.atan2(c.y, Math.hypot(c.x, c.z)) - f.mirada.cabeceo;
    this.tan.x = Math.tan(THREE.MathUtils.degToRad(v.campo) / 2) / (1 + 0.42 * (f.foco?.cantidad ?? 0));
    this.tan.y = (this.tan.x * f.alto) / f.ancho;
    const pos = new THREE.Vector3(v.x + Math.cos(g) * f.mirada.x, -v.y - f.mirada.y, v.z - Math.sin(g) * f.mirada.x);
    if (f.foco && f.foco.cantidad > 0) {
      const e = f.foco.cantidad;
      const o = this.lugar(f.foco.ancla.x, f.foco.ancla.y).applyMatrix4(this.ejes.clone().transpose()).sub(pos);
      const d = o.length();
      const avance = Math.min(0.12 * d, Math.max(0, d - 0.9)) * e;
      pos.addScaledVector(o, avance / d);
      o.multiplyScalar(1 - avance / d);
      g += (Math.atan2(o.x, o.z) - Math.atan(f.foco.lado * this.tan.x) - g) * e;
      p += (Math.atan2(o.y, Math.hypot(o.x, o.z)) + Math.atan(f.foco.altura * this.tan.y) - p) * e;
    }
    this.pos.copy(pos.applyMatrix4(this.ejes));
    this.giro.multiplyMatrices(this.ejes, new THREE.Matrix4().makeRotationY(g)).multiply(new THREE.Matrix4().makeRotationX(-p));
    (un.uGiro.value as THREE.Matrix3).setFromMatrix4(this.giro);
    if (!this.hayPrevia) {
      (un.uPosPrevia.value as THREE.Vector3).copy(this.pos);
      (un.uTanPrevia.value as THREE.Vector2).copy(this.tan);
      (un.uGiroPrevio.value as THREE.Matrix3).setFromMatrix4(this.giro);
    }
    this.hayPrevia = true;
    // Nada de lo que queda a la espalda de la cámara.
    un.uCerca.value = Math.min(this.datos!.cercania, 1 / Math.max(1e-3, this.pos.z + 0.12));
  }

  dibujar(u: number, f: Fotograma, destino: THREE.WebGLRenderTarget): boolean {
    if (!this.datos) return false;
    this.encuadrar(u, f);
    const un = this.material.uniforms;
    un.uTiempo.value = f.tiempo;
    (un.uRes.value as THREE.Vector2).set(f.ancho, (f.ancho * this.datos.alto) / this.datos.ancho).multiplyScalar(1 / (2 * this.datos.focal * this.tan.x));
    this.lienzo.pase(this.material, destino);
    return true;
  }

  proyectar(a: Ancla): EnPantalla | null {
    if (!this.datos) return null;
    const p = this.lugar(a.x, a.y).sub(this.pos).applyMatrix4(this.giro.clone().transpose());
    if (p.z <= 0.05) return null;
    const x = p.x / p.z / this.tan.x;
    const y = p.y / p.z / this.tan.y;
    return { x: x * 0.5 + 0.5, y: y * 0.5 + 0.5, visible: Math.abs(x) < 0.96 && Math.abs(y) < 0.94 };
  }
}

function leerRelieve(url: string, d: DatosRelieve): Promise<Uint16Array<ArrayBuffer>> {
  const t = new Worker(new URL('./relieve.worker.ts', import.meta.url), { type: 'module' });
  return new Promise<Uint16Array<ArrayBuffer>>((ok, mal) => {
    t.onmessage = (e: MessageEvent<RespuestaRelieve>) => ('error' in e.data ? mal(new Error(e.data.error)) : ok(e.data.datos));
    t.onerror = (e) => mal(new Error(e.message));
    t.postMessage({ url: new URL(url, location.href).href, ancho: d.relieve[0], alto: d.relieve[1], cercania: d.cercania } satisfies PeticionRelieve);
  }).finally(() => t.terminate());
}
