import * as THREE from 'three';
import { descargar } from './descargas';
import type { Lienzo } from './Lienzo';
import { MapasPelicula, type Lugar } from './MapasPelicula';
import { FRAG_PELICULA } from './sombreadores/pelicula';
import { Curva } from './Curva';
import { acotar, mezclar, type Ancla, type DatosPelicula, type EnPantalla, type EscenaRender, type Fotograma, type Relevo } from './tipos';

export interface OpcionesPelicula {
  /** Carpeta que escriben tools/pelicula/7_exportar.py o tools/medios/secuencia.mjs. */
  carpeta: string;
  datos: DatosPelicula;
  version: 'grande' | 'movil';
  /** Fotogramas listos en la gráfica a la vez. */
  memoria: number;
  simultaneas: number;
  /** Conexión lenta: solo se baja lo que rodea al visitante. */
  ahorro?: boolean;
  /** En una pantalla estrecha no cabe todo el ancho: qué parte se ve en cada momento, de 0 a 1. */
  enfoque?: { en: number; x: number }[];
  /** Momentos en los que el recorrido se demora. */
  descansos?: number[];
}

/** Parte de la imagen que se enseña: el resto deja sitio para seguir al ratón y respirar. */
const HOLGURA = 0.95;
/** Hasta dónde se acerca la imagen para dejar que se mire a los lados. */
const CIERRE = 0.8;
/** Fotogramas que pueden faltar entre dos sin que se note. */
const HUECO = 8;

/**
 * Un recorrido hecho de fotogramas que avanza con el scroll, como una película que se lleva
 * con la mano. Cada posición tiene su imagen; entre dos fotogramas, cada punto se mueve por
 * donde dicen los mapas. Sin mapas (un vídeo cualquiera) los dos vecinos se funden.
 */
export class EscenaPelicula implements EscenaRender {
  private readonly material: THREE.RawShaderMaterial;
  private readonly mapas?: MapasPelicula;
  private readonly enfoque?: Curva<'x'>;
  /** Fotogramas que son una foto del lugar, y no un paso entre dos. */
  private readonly tomas: number[];
  private readonly archivos = new Map<number, Blob>();
  private readonly bajando = new Set<number>();
  private readonly fallos = new Map<number, number>();
  private readonly texturas = new Map<number, THREE.Texture>();
  private readonly preparando = new Set<number>();
  /** Texturas de fotogramas que ya no se usan: reaprovecharlas evita reservar memoria al andar. */
  private readonly libres: THREE.Texture[] = [];
  /** Con la versión pequeña, al detenerse se cambia el fotograma por el grande. */
  private readonly nitida: { k: number; textura?: THREE.Texture; pidiendo: boolean; lista: boolean; mezcla: number } = { k: -1, pidiendo: false, lista: false, mezcla: 0 };
  private actual = 0;
  /** Fotogramas por segundo, positivo hacia delante. */
  private marcha = 0;
  private reloj = 0;
  private previo = NaN;
  private quieto = 0;
  private dibujado = 0;
  /** Cambia al soltarlo todo: lo que estaba a medias ya no se guarda. */
  private turno = 0;
  private readonly rastros = new WeakMap<Ancla, Map<number, Lugar | null>>();
  private readonly vista = new THREE.Matrix3();
  private readonly esquina = new THREE.Vector3();
  /** Parte de la imagen que se ve sin acercarse, a lo ancho y a lo alto. */
  private readonly marco = new THREE.Vector2(1, 1);
  /** Lo que se puede girar la cabeza, y dónde se calculó. */
  private readonly tope: { x: number; marco: number; giro: [number, number] } = { x: NaN, marco: 0, giro: [0, 0] };

  constructor(private readonly lienzo: Lienzo, private readonly o: OpcionesPelicula) {
    const v = <T>(n: number, f: () => T) => ({ value: Array.from({ length: n }, f) });
    if (o.datos.mapas) this.mapas = new MapasPelicula(lienzo, o.carpeta, o.datos);
    const m = this.mapas;
    this.material = lienzo.material(FRAG_PELICULA, {
      uA: { value: null }, uB: { value: null }, uMapaA: { value: null }, uMapaB: { value: null }, tRelevo: { value: null },
      uColumna: { value: new THREE.Vector2() }, uPliego: { value: m ? new THREE.Vector3(m.columnas, 0.5 / m.ancho, 0.5 / m.alto) : new THREE.Vector3(1, 0.5, 0.5) },
      uTendencia: v(4, () => new THREE.Vector3()), uResto: v(2, () => new THREE.Vector4()), uCerca: { value: new THREE.Vector4() },
      uVista: { value: this.vista }, uParalaje: { value: new THREE.Vector3() }, uT: { value: 0 }, uHueco: { value: 0 }, uExposicion: { value: new THREE.Vector2() },
      uCristal: v(4, () => new THREE.Vector2()), uRelevo: { value: 0 },
    });
    const { toma, fotogramas } = o.datos;
    this.tomas = toma ? toma.flatMap((t, k) => (Number.isInteger(t) ? [k] : [])) : [0, fotogramas - 1];
    if (o.enfoque?.length) this.enfoque = new Curva(['x'], o.enfoque);
  }

  // ── De momentos a fotogramas ────────────────────────────────────────────────

  /** Fotograma, con decimales, en el momento `u`. */
  private indice(u: number): number {
    const { toma: t, fotogramas: n } = this.o.datos;
    if (!t) return acotar(u, 0, 1) * (n - 1);
    let a = 0;
    let b = n - 1;
    while (b - a > 1) {
      const c = (a + b) >> 1;
      if (t[c] <= u) a = c; else b = c;
    }
    const x = a + acotar((u - t[a]) / (t[b] - t[a]), 0, 1);
    return Math.abs(x - Math.round(x)) < 2e-3 ? Math.round(x) : x;
  }

  private momento(k: number): number {
    const { toma, fotogramas } = this.o.datos;
    return toma ? toma[acotar(k, 0, fotogramas - 1)] : k / (fotogramas - 1);
  }

  /** Cada fotograma cuesta lo mismo, y los sitios donde merece la pena quedarse, algo más. */
  esfuerzo(u: number): number {
    const { toma, fotogramas } = this.o.datos;
    const a = Math.min(fotogramas - 2, Math.floor(this.indice(u)));
    const x = this.indice(u);
    const demora = (this.o.descansos ?? []).reduce((s, d) => s + 1.4 * Math.exp(-(((x - this.indice(d)) / 2.4) ** 2)), 1);
    return (toma ? 1 / (toma[a + 1] - toma[a]) : fotogramas - 1) * demora;
  }

  /** Al detenerse, la imagen termina en un fotograma entero: mejor en una foto, si hay una a mano. */
  asiento(u: number, sentido: number): number {
    const x = this.indice(u);
    const toma = this.tomas.reduce((a, b) => (Math.abs(b - x) < Math.abs(a - x) ? b : a));
    const cerca = Math.abs(toma - x);
    if (cerca < 0.6 || (cerca < 2.6 && (toma - x) * sentido > 0)) return this.momento(toma);
    return this.momento(sentido > 0 ? Math.ceil(x - 0.2) : Math.floor(x + 0.2));
  }

  /** Vistas que se enseñan una a una cuando se pide menos movimiento. */
  vistas(a: number, b: number): number[] {
    return this.tomas.map((k) => this.momento(k)).filter((u) => u >= a - 1e-6 && u <= b + 1e-6);
  }

  // ── Recursos ────────────────────────────────────────────────────────────────

  atender(u: number, sentido: number): void {
    const x = this.indice(u);
    const ahora = performance.now();
    const dt = (ahora - this.reloj) / 1000;
    if (dt > 0.25) this.marcha = 0;
    else if (dt > 0) this.marcha += ((x - this.actual) / dt - this.marcha) * (1 - Math.exp(-dt / 0.09));
    this.reloj = ahora;
    this.actual = x;
    this.mapas?.atender(x);
    while (this.bajando.size < this.o.simultaneas * 2) {
      const k = this.siguiente(sentido);
      if (k < 0) break;
      void this.bajar(k);
    }
    this.preparar();
  }

  /** Lo que toca descargar: primero lo que rodea al visitante, y enseguida uno de cada ocho de todo el recorrido. */
  private siguiente(sentido: number): number {
    let mejor = -1;
    let menor = Infinity;
    for (let k = 0; k < this.o.datos.fotogramas; k++) {
      if (this.archivos.has(k) || this.bajando.has(k) || (this.fallos.get(k) ?? 0) > 2) continue;
      const d = k - this.actual;
      if (this.o.ahorro && Math.abs(d) > 30) continue;
      const coste = Math.abs(d) * (k % 8 ? (k % 4 ? 1 : 0.55) : 0.3) * (d * sentido < 0 ? 1.6 : 1);
      if (coste < menor) [mejor, menor] = [k, coste];
    }
    return mejor;
  }

  private archivo(k: number, version: 'grande' | 'movil'): string {
    return `${this.o.carpeta}/${version}/${String(k + 1).padStart(4, '0')}.webp`;
  }

  private async bajar(k: number): Promise<void> {
    this.bajando.add(k);
    try {
      this.archivos.set(k, await descargar(this.archivo(k, this.o.version)));
    } catch (err) {
      // Se deja un respiro antes de volver a pedirlo.
      await new Promise((ok) => setTimeout(ok, 1500 * 2 ** (this.fallos.get(k) ?? 0)));
      this.fallo(k, err);
    } finally {
      this.bajando.delete(k);
    }
  }

  private fallo(k: number, err: unknown): void {
    this.fallos.set(k, (this.fallos.get(k) ?? 0) + 1);
    if (this.fallos.get(k) === 3) console.warn(`Falta el fotograma ${k + 1} de ${this.o.carpeta}`, err);
  }

  /** Si se va muy deprisa no da tiempo a preparar todos: basta con uno de cada dos, cuatro u ocho. */
  private get salto(): number {
    const v = Math.abs(this.marcha);
    return v < 26 ? 1 : v < 55 ? 2 : v < 110 ? 4 : 8;
  }

  /** Prepara los fotogramas que rodean al actual, con ventaja para los que vienen, y recicla los lejanos. */
  private preparar(): void {
    const { salto } = this;
    const meta = this.actual + acotar(this.marcha * 0.14, -10, 10);
    const lejos = (k: number) => Math.abs(k - meta);
    const alcance = (this.o.memoria / 2) * salto;
    let mejor: number[] = [];
    for (let k = Math.max(0, Math.ceil(meta - alcance)); k <= Math.min(this.o.datos.fotogramas - 1, meta + alcance); k++) if (k % salto === 0 || k === this.o.datos.fotogramas - 1) mejor.push(k);
    mejor = mejor.filter((k) => this.archivos.has(k)).sort((a, b) => lejos(a) - lejos(b)).slice(0, this.o.memoria);
    for (const k of mejor) {
      if (this.preparando.size >= 4) break;
      if (!this.texturas.has(k) && !this.preparando.has(k)) void this.decodificar(k);
    }
    const sobran = this.texturas.size - this.o.memoria;
    if (sobran <= 0) return;
    const guardar = new Set(mejor);
    for (const k of [...this.texturas.keys()].sort((a, b) => Number(guardar.has(a)) - Number(guardar.has(b)) || lejos(b) - lejos(a)).slice(0, sobran)) {
      this.libres.push(this.texturas.get(k)!);
      this.texturas.delete(k);
    }
  }

  private async abrir(b: Blob, reciclada?: THREE.Texture): Promise<THREE.Texture | null> {
    const { turno } = this;
    const bmp = await createImageBitmap(b, { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
    if (turno !== this.turno) {
      bmp.close();
      return null;
    }
    let t = reciclada;
    if (t) t.source.data = bmp;
    else {
      t = new THREE.Texture(bmp);
      t.colorSpace = THREE.NoColorSpace;
      t.flipY = false;
      t.minFilter = t.magFilter = THREE.LinearFilter;
      t.generateMipmaps = false;
    }
    t.needsUpdate = true;
    await this.lienzo.subidas.subir(t);
    if (turno === this.turno) return t;
    t.dispose();
    return null;
  }

  private async decodificar(k: number): Promise<void> {
    this.preparando.add(k);
    try {
      const t = await this.abrir(this.archivos.get(k)!, this.libres.pop());
      if (t) this.texturas.set(k, t);
    } catch (err) {
      // Un archivo a medias: se vuelve a pedir.
      this.archivos.delete(k);
      this.fallo(k, err);
    } finally {
      this.preparando.delete(k);
    }
  }

  /** Detenido en un fotograma pequeño, trae el grande y cambia uno por otro sin que se note. */
  private afinar(k: number, dt: number): void {
    const n = this.nitida;
    if (this.o.version === 'grande' || this.o.ahorro) return;
    if (n.k !== k) {
      if (n.pidiendo || this.quieto < 0.25) return;
      Object.assign(n, { k, lista: false, mezcla: 0, pidiendo: true });
      descargar(this.archivo(k, 'grande')).then((b) => this.abrir(b, n.textura)).then((t) => {
        n.textura = t ?? undefined;
        n.lista = !!t;
      }).catch(() => (n.k = -1)).finally(() => (n.pidiendo = false));
    } else if (n.lista) n.mezcla = Math.min(1, n.mezcla + dt / 0.35);
  }

  /** Fotogramas listos a cada lado del pedido. */
  private vecinos(x: number): [number, number] | null {
    let a = -Infinity;
    let b = Infinity;
    for (const k of this.texturas.keys()) {
      if (k <= x && k > a) a = k;
      if (k >= x && k < b) b = k;
    }
    if (a === -Infinity && b === Infinity) return null;
    return [a === -Infinity ? b : a, b === Infinity ? a : b];
  }

  /** Hay un fotograma lo bastante cercano para que el movimiento se lea, y no una imagen de otro momento. */
  lista(u: number): boolean {
    const x = this.indice(u);
    const par = this.vecinos(x);
    return !!par && Math.min(Math.abs(par[0] - x), Math.abs(par[1] - x)) <= Math.max(1.5, this.salto);
  }

  /** Para empezar bastan los primeros pasos; el resto llega mientras se anda. */
  avance(u: number): number {
    const x = Math.round(this.indice(u));
    const hacen = Array.from({ length: 12 }, (_, i) => x + i).filter((k) => k < this.o.datos.fotogramas);
    const mapa = !this.mapas || this.mapas.textura(x) ? 1 : 0;
    return (hacen.filter((k) => this.archivos.has(k)).length + mapa) / (hacen.length + 1);
  }

  calentar(): Promise<void> {
    return this.lienzo.compilar(this.material);
  }

  redimensionar(): void {}

  /** Suelta la memoria de la gráfica; lo descargado se queda por si se vuelve. */
  soltar(): void {
    if (!this.texturas.size && !this.libres.length && !this.preparando.size && !this.nitida.textura) return;
    this.turno++;
    for (const t of [...this.texturas.values(), ...this.libres, this.nitida.textura]) t?.dispose();
    this.texturas.clear();
    this.libres.length = 0;
    Object.assign(this.nitida, { k: -1, textura: undefined, lista: false, mezcla: 0 });
  }

  // ── Encuadre ────────────────────────────────────────────────────────────────

  /** Giro, focal (sobre el ancho) y horizonte de la cámara en el fotograma `x`. */
  private lente(x: number): [number, number, number] {
    const c = this.o.datos.camara;
    if (!c) return [0, 0.7, 0];
    const a = Math.min(c.length - 1, Math.floor(x));
    const b = Math.min(c.length - 1, a + 1);
    return c[a].map((v, i) => mezclar(v, c[b][i], x - a)) as [number, number, number];
  }

  /** De la pantalla a la imagen: una ventana de tamaño `s` con centro en (cx, cy), y la cabeza girada. */
  private proyeccion(m: THREE.Matrix3, x: number, s: number, cx: number, cy: number, giro: number, cabeceo: number): THREE.Matrix3 {
    const [ancho, alto] = this.o.datos[this.o.version];
    const [, f, h] = this.lente(x);
    const fy = (f * ancho) / alto;
    const ex = this.marco.x * s;
    const ey = this.marco.y * s;
    const cg = Math.cos(giro);
    const sg = Math.sin(giro);
    const cc = Math.cos(cabeceo);
    const sc = Math.sin(cabeceo);
    // Rayo de cada punto de la pantalla (a·x + b, a·y + b, 1), girado, y de vuelta al plano de la foto.
    const ax = ex / f;
    const bx = (cx - 0.5 - ex / 2) / f;
    const ay = ey / fy;
    const by = (cy - 0.5 - h - ey / 2) / fy;
    const za = cc * sg * ax;
    const zb = sc * ay;
    const zc = sc * by + cc * (sg * bx + cg);
    const v = 0.5 + h;
    return m.set(
      f * cg * ax + 0.5 * za, 0.5 * zb, f * (cg * bx - sg) + 0.5 * zc,
      -fy * sc * sg * ax + v * za, fy * cc * ay + v * zb, fy * (cc * by - sc * (sg * bx + cg)) + v * zc,
      za, zb, zc,
    );
  }

  /** Lo que sobresale de la imagen la peor de las esquinas de la pantalla. */
  private sobra(m: THREE.Matrix3): number {
    let peor = -Infinity;
    for (let i = 0; i < 4; i++) {
      const p = this.esquina.set(i & 1, i >> 1, 1).applyMatrix3(m);
      peor = Math.max(peor, Math.abs(p.x / p.z - 0.5) - 0.5, Math.abs(p.y / p.z - 0.5) - 0.5);
    }
    return peor;
  }

  /** Encaja la vista dentro de la imagen, acercándose lo justo. Devuelve el tamaño de la ventana. */
  private encajar(m: THREE.Matrix3, x: number, tope: number, centro: Lugar, giro: number, cabeceo: number): number {
    const prueba = (s: number) => {
      const [mx, my] = [(this.marco.x * s) / 2, (this.marco.y * s) / 2];
      return this.sobra(this.proyeccion(m, x, s, acotar(centro[0], mx, 1 - mx), acotar(centro[1], my, 1 - my), giro, cabeceo));
    };
    if (prueba(tope) <= 1e-4) return tope;
    let a = 0.4;
    let b = tope;
    for (let i = 0; i < 9; i++) {
      const c = (a + b) / 2;
      if (prueba(c) <= 0) a = c; else b = c;
    }
    prueba(a);
    return a;
  }

  /** Qué parte del ancho interesa en una pantalla estrecha. */
  private centro(u: number): Lugar {
    const estrecha = acotar((1 - this.marco.x) / 0.5, 0, 1);
    return [mezclar(0.5, this.enfoque?.en(u).x ?? 0.5, estrecha), 0.5];
  }

  private medir(f: Fotograma): void {
    const [ancho, alto] = this.o.datos[this.o.version];
    const p = f.ancho / f.alto / (ancho / alto);
    this.marco.set(Math.min(1, p), Math.min(1, 1 / p));
  }

  limites(u: number, f: Fotograma): [number, number] {
    this.medir(f);
    const x = this.indice(u);
    const t = this.tope;
    // Cambia despacio: mientras no se avance, sirve lo ya calculado.
    if (Math.abs(x - t.x) < 0.2 && t.marco === this.marco.x) return t.giro;
    const m = new THREE.Matrix3();
    const centro = this.centro(u);
    const hasta = (sentido: number) => {
      let a = 0;
      let b = 0.7;
      for (let i = 0; i < 8; i++) {
        const c = (a + b) / 2;
        if (this.encajar(m, x, HOLGURA, centro, c * sentido, 0) >= CIERRE) a = c; else b = c;
      }
      return a;
    };
    Object.assign(t, { x, marco: this.marco.x, giro: [-hasta(-1), hasta(1)] });
    return t.giro;
  }

  rumbo(u: number, f: Fotograma): number {
    this.medir(f);
    const [giro, focal] = this.lente(this.indice(u));
    return giro - Math.atan((this.centro(u)[0] - 0.5) / focal);
  }

  // ── Dibujo ──────────────────────────────────────────────────────────────────

  dibujar(u: number, f: Fotograma, destino: THREE.WebGLRenderTarget, relevo: Relevo | null): boolean {
    const x = this.indice(u);
    const par = this.vecinos(x);
    if (!par) return false;
    let [a, b] = par;
    const { mapas } = this;
    const un = this.material.uniforms;
    // Con mapas se puede saltar algún fotograma; sin ellos, solo se funden los contiguos.
    const unibles = b - a <= (mapas?.textura(a) && mapas.textura(b) ? HUECO : 1);
    if (!unibles) a = b = Math.abs(x - a) < Math.abs(b - x) ? a : b;
    const t = b > a ? (x - a) / (b - a) : 0;
    const ahora = performance.now() / 1000;
    const dt = Math.min(0.1, ahora - this.dibujado);
    this.dibujado = ahora;
    this.quieto = Math.abs(x - this.previo) < 1e-3 ? this.quieto + dt : 0;
    const n = this.nitida;
    if (a === b && a === x) this.afinar(a, dt);
    un.uA.value = this.texturas.get(a);
    un.uB.value = this.texturas.get(b);
    un.uT.value = t;
    un.uHueco.value = b - a;
    if (a === b && n.lista && n.k === a) {
      un.uB.value = n.textura;
      un.uT.value = n.mezcla;
      un.uHueco.value = 0;
    }
    mapas?.poner(un, a, b);
    if (!mapas) un.uMapaA.value = un.uMapaB.value = this.texturas.get(a);

    // Encuadre: de cerca si se enfoca algo, y siempre dentro de la imagen.
    this.medir(f);
    const e = f.foco?.cantidad ?? 0;
    const vertical = f.ancho < f.alto;
    const tope = HOLGURA * (1 - (vertical ? 0.2 : 0.38) * e);
    const centro = this.centro(u);
    const p = f.foco && this.sigue(f.foco.ancla, x);
    if (f.foco && p) {
      centro[0] = mezclar(centro[0], p[0] - (f.foco.lado * this.marco.x * tope) / 2, e);
      centro[1] = mezclar(centro[1], p[1] + (f.foco.altura * this.marco.y * tope) / 2, e);
    }
    const s = this.encajar(this.vista, x, tope, centro, f.mirada.guinada, f.mirada.cabeceo);
    const lado = (mapas && Math.max(0.6, ...[a, b].map((k) => this.o.datos.mapas!.cerca[k][1]))) || 1;
    const quieta = mapas ? mezclar(this.lejania(a), this.lejania(b), t) : 0;
    (un.uParalaje.value as THREE.Vector3).set((f.mirada.x * 0.15) / lado, (-f.mirada.y * 0.15) / lado, quieta);

    // Obturador: lo que se mueve la imagen de un dibujo al siguiente, en fracción de pantalla.
    const paso = Number.isFinite(this.previo) ? acotar(x - this.previo, -4, 4) : 0;
    (un.uExposicion.value as THREE.Vector2).set(paso / (this.marco.x * s), paso / (this.marco.y * s));
    this.previo = x;
    if (relevo) relevo.cruzado = this.cristal(x, relevo);
    un.uRelevo.value = relevo?.cantidad ?? 0;
    un.tRelevo.value = relevo?.color ?? null;
    if (!relevo?.cruzado) this.lienzo.pase(this.material, destino);
    return true;
  }

  /** Distancia inversa a la que se queda quieta la imagen cuando se aparta la cabeza. */
  private lejania(k: number): number {
    const [min, alcance] = this.o.datos.mapas!.cerca[k];
    return min + alcance * 0.35;
  }

  /** Coloca la ventana por la que se ve la escena siguiente. ¿Ya ocupa toda la pantalla? */
  private cristal(x: number, relevo: Relevo): boolean {
    const h = this.o.datos.hueco;
    if (!h) return false;
    const i = acotar(x - h.desde, 0, h.esquinas.length - 1);
    const [a, b] = [h.esquinas[Math.floor(i)], h.esquinas[Math.ceil(i)]];
    const q = this.material.uniforms.uCristal.value as THREE.Vector2[];
    q.forEach((v, n) => v.set(mezclar(a[n][0], b[n][0], i % 1), mezclar(a[n][1], b[n][1], i % 1)));
    if (relevo.cantidad < 1) return false;
    return [[0, 0], [1, 0], [0, 1], [1, 1]].every(([u, v]) => {
      const p = this.esquina.set(u, v, 1).applyMatrix3(this.vista);
      return q.every((o, n) => {
        const l = q[(n + 1) % 4];
        return (l.x - o.x) * (p.y / p.z - o.y) - (l.y - o.y) * (p.x / p.z - o.x) > 1e-3;
      });
    });
  }

  // ── Puntos de interés ───────────────────────────────────────────────────────

  /** Lugar en el fotograma `x` de un punto señalado en su toma, siguiéndolo de uno en uno. */
  private sigue(ancla: Ancla, x: number): Lugar | null {
    if (!this.mapas) return [ancla.x, ancla.y];
    let r = this.rastros.get(ancla);
    if (!r) this.rastros.set(ancla, (r = new Map([[Math.round(this.indice(ancla.toma)), [ancla.x, ancla.y]]])));
    const inicio = Math.round(this.indice(ancla.toma));
    const lugar = (k: number): Lugar | null => {
      const sentido = k >= inicio ? 1 : -1;
      let j = k;
      while (!r.has(j)) j -= sentido;
      let v = r.get(j) ?? null;
      for (; j !== k && v; j += sentido) {
        const sig: Lugar | null = this.mapas!.mueve(j, v, sentido);
        // Sin mapa todavía: no se apunta, para volver a intentarlo.
        if (!sig) return null;
        // Cuando sale de la imagen ya no se le sigue más.
        v = Math.abs(sig[0] - 0.5) < 0.6 && Math.abs(sig[1] - 0.5) < 0.6 ? sig : null;
        r.set(j + sentido, v);
      }
      return v;
    };
    const [a, b] = [lugar(Math.floor(x)), lugar(Math.ceil(x))];
    return a && b ? [mezclar(a[0], b[0], x % 1), mezclar(a[1], b[1], x % 1)] : null;
  }

  proyectar(ancla: Ancla, u: number): EnPantalla | null {
    const x = this.indice(u);
    const p = this.sigue(ancla, x);
    if (!p) return null;
    const cerca = this.mapas?.cerca(Math.round(x), p) ?? 1;
    const pa = this.material.uniforms.uParalaje.value as THREE.Vector3;
    const v = this.esquina.set(p[0] - (this.mapas ? pa.x * (cerca - pa.z) : 0), p[1] - (this.mapas ? pa.y * (cerca - pa.z) : 0), 1).applyMatrix3(this.vista.clone().invert());
    const [sx, sy] = [v.x / v.z, v.y / v.z];
    return { x: sx, y: sy, visible: Math.abs(sx - 0.5) < 0.48 && Math.abs(sy - 0.5) < 0.47 };
  }
}
