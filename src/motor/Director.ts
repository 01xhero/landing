import gsap from 'gsap';
import * as THREE from 'three';
import { Calidad, type Perfil } from './Calidad';
import { Desplazamiento } from './Desplazamiento';
import { Lienzo } from './Lienzo';
import { acotar, mezclar, pared, type Ancla, type EnPantalla, type EscenaRecorrido, type EscenaRender, type Foco, type Fotograma, type Relevo } from './tipos';

/** Lo que la interfaz necesita saber en cada fotograma. */
export interface Estado {
  /** Escena actual y momento dentro de ella, de 0 a 1. */
  escena: number;
  t: number;
  /** Punto dentro del recurso que la dibuja. */
  u: number;
  /** Posición y longitud de todo el recorrido, en pantallas. */
  s: number;
  total: number;
  velocidad: number;
  /** Segundos desde el último movimiento del visitante. */
  quieto: number;
  foco: number;
  /** Falta algo por cargar para poder seguir. */
  esperando: boolean;
  /** Giro que añade el visitante al mirar alrededor, en radianes, y cuánto le queda a cada lado. */
  mirada: number;
  limites: [number, number];
  /** Hacia dónde mira la cámara en total. */
  rumbo: number;
}

interface Tramo {
  def: EscenaRecorrido;
  render: EscenaRender;
  inicio: number;
  largo: number;
  us: Float32Array;
  ts: Float32Array;
  /** Vistas que se enseñan cuando se pide menos movimiento, en pantallas desde el principio del recorrido. */
  paradas: number[];
}

export interface OpcionesDirector {
  escenas: EscenaRecorrido[];
  render: (recurso: string, lienzo: Lienzo) => EscenaRender;
  perfil: Perfil;
  /** Pantallas de scroll por cada unidad de esfuerzo: en una película, por fotograma. */
  paso: number;
  /** Tapa la vista mientras se salta a un lugar lejano, y la descubre después. */
  cerrar: () => Promise<void>;
  abrir: () => Promise<void>;
}

const MUESTRAS = 160;

/**
 * Línea de tiempo maestra. Una sola posición, la del scroll, decide la escena, el punto
 * de la cámara, la transición y los textos; por eso todo es reversible. Encima se suman
 * la mirada del visitante, la respiración de la cámara y el acercamiento a los detalles.
 */
export class Director {
  readonly lienzo: Lienzo;
  readonly scroll: Desplazamiento;
  readonly estado: Estado = { escena: 0, t: 0, u: 0, s: 0, total: 1, velocidad: 0, quieto: 0, foco: 0, esperando: false, mirada: 0, limites: [0, 0], rumbo: 0 };
  /** Sin movimiento de cámara: se pasa de una vista a otra. */
  sereno = false;
  private readonly calidad: Calidad;
  private readonly renders = new Map<string, EscenaRender>();
  private tramos: Tramo[] = [];
  private readonly oyentes = new Set<(e: Estado, dt: number) => void>();
  private readonly foco: Foco = { ancla: { toma: 1, x: 0.5, y: 0.5 }, cantidad: 0, lado: 0, altura: 0 };
  /** Puntero, de -1 a 1, y arrastre en radianes. */
  private readonly puntero = { x: 0, y: 0, sx: 0, sy: 0 };
  private readonly giro = { g: 0, c: 0, mg: 0, mc: 0, inercia: 0, cogido: false };
  /** Lo que la cámara se aparta del scroll para terminar un paso, y a qué velocidad. */
  private asiento = 0;
  private asientoV = 0;
  private sentido = 1;
  private tiempo = 0;
  private antes = 0;
  private ultimoGesto = 0;
  private parVertical = false;
  private saltando = false;
  private salto = 0;
  private vistaQuieta: { a: number; b: number; mezcla: number } = { a: -1, b: -1, mezcla: 1 };
  private fotograma: Fotograma = { tiempo: 0, ancho: 1, alto: 1, mirada: { guinada: 0, cabeceo: 0, x: 0, y: 0 }, foco: null };
  private marcha = false;
  private alterno = false;

  constructor(private readonly canvas: HTMLCanvasElement, private readonly o: OpcionesDirector) {
    this.lienzo = new Lienzo(canvas, { muestras: o.perfil.muestras });
    this.calidad = new Calidad(() => this.redimensionar());
    this.scroll = new Desplazamiento(() => this.estado.total, () => { if (this.foco.cantidad > 0) this.soltar(); });
    this.trazar();
    this.redimensionar();
    addEventListener('resize', () => this.redimensionar());
    document.addEventListener('visibilitychange', () => { this.antes = performance.now(); this.calidad.reiniciar(); });
  }

  // ── Línea de tiempo ─────────────────────────────────────────────────────────

  private trazar(): void {
    const vertical = (this.parVertical = innerWidth < innerHeight);
    let inicio = 0;
    this.tramos = this.o.escenas.map((def) => {
      const render = this.renders.get(def.recurso) ?? this.o.render(def.recurso, this.lienzo);
      this.renders.set(def.recurso, render);
      const [a, b] = def.tramo;
      const us = new Float32Array(MUESTRAS + 1);
      const ts = new Float32Array(MUESTRAS + 1);
      for (let i = 0; i <= MUESTRAS; i++) {
        us[i] = a + ((b - a) * i) / MUESTRAS;
        if (!i) continue;
        const u = (us[i] + us[i - 1]) / 2;
        ts[i] = ts[i - 1] + (render.esfuerzo?.(u) ?? 1) * Math.abs(us[i] - us[i - 1]);
      }
      const coste = ts[MUESTRAS] || 1;
      for (let i = 0; i <= MUESTRAS; i++) ts[i] /= coste;
      const veces = Array.isArray(def.duracion) ? def.duracion[vertical ? 1 : 0] : def.duracion;
      const largo = Math.max(0.2, (render.esfuerzo ? coste * this.o.paso : 1) * veces);
      const t: Tramo = { def, render, inicio, largo, us, ts, paradas: [] };
      t.paradas = (render.vistas?.(a, b) ?? [b]).map((u) => inicio + this.momento(t, u) * largo);
      inicio += largo;
      return t;
    });
    this.estado.total = inicio;
  }

  /** Longitud de cada escena, en pantallas: con ella la página reserva su altura. */
  get largos(): number[] {
    return this.tramos.map((t) => t.largo);
  }

  /** Momento de la escena, de 0 a 1, en que se pasa por un punto de su recurso. */
  private momento(t: Tramo, u: number): number {
    const n = acotar((u - t.def.tramo[0]) / (t.def.tramo[1] - t.def.tramo[0] || 1), 0, 1) * MUESTRAS;
    const i = Math.min(MUESTRAS - 1, Math.floor(n));
    return mezclar(t.ts[i], t.ts[i + 1], n - i);
  }

  private punto(t: Tramo, m: number): number {
    let a = 0;
    let b = MUESTRAS;
    while (b - a > 1) {
      const c = (a + b) >> 1;
      if (t.ts[c] <= m) a = c; else b = c;
    }
    return mezclar(t.us[a], t.us[b], acotar((m - t.ts[a]) / (t.ts[b] - t.ts[a] || 1), 0, 1));
  }

  private donde(s: number): { i: number; t: number; u: number } {
    let i = this.tramos.length - 1;
    while (i > 0 && s < this.tramos[i].inicio) i--;
    const tr = this.tramos[i];
    const t = acotar((s - tr.inicio) / tr.largo, 0, 1);
    return { i, t, u: this.punto(tr, t) };
  }

  /** Posición del recorrido en la que se pasa por la escena `id`, o por una de sus tomas. */
  lugar(id: string, u?: number): number {
    const t = this.tramos.find((x) => x.def.id === id);
    if (!t) return 0;
    const v = u ?? t.def.llegada;
    const s = t.inicio + (v === undefined ? 0 : this.momento(t, v) * t.largo);
    // El final de una escena es también el principio de la siguiente: se llega un pelo antes.
    return Math.min(s, t.inicio + t.largo - 0.004);
  }

  // ── Órdenes de la interfaz ──────────────────────────────────────────────────

  alFotograma(f: (e: Estado, dt: number) => void): void {
    this.oyentes.add(f);
  }

  /** Va a un punto del recorrido: andando si está cerca, y si no, tras una puerta. */
  async ir(s: number): Promise<void> {
    const salto = ++this.salto;
    this.soltar();
    const d = Math.abs(s - this.scroll.posicion);
    if (this.sereno) return this.aparecer(s);
    if (d <= 3 && !this.saltando) return this.scroll.viajar(s, acotar(0.9 + d * 1.05, 1.1, 4));
    this.saltando = true;
    await this.o.cerrar();
    if (salto !== this.salto) return;
    this.aparecer(s);
    await this.cargada(s);
    // Si mientras tanto se ha pedido otro lugar, lo termina esa otra llamada.
    if (salto !== this.salto) return;
    this.saltando = false;
    await this.o.abrir();
  }

  /** Aparece en un punto del recorrido, mirando al frente. */
  aparecer(s: number): void {
    this.scroll.saltar(s);
    this.asiento = this.asientoV = 0;
    Object.assign(this.giro, { g: 0, c: 0, mg: 0, mc: 0, inercia: 0 });
  }

  /** Acerca la cámara a un punto y lo deja en un lado de la pantalla. */
  enfocar(ancla: Ancla, lado: number, altura: number): void {
    Object.assign(this.foco, { ancla, lado, altura });
    this.scroll.bloqueado = true;
    this.giro.mg = this.giro.mc = 0;
    gsap.killTweensOf(this.foco);
    gsap.to(this.foco, { cantidad: 1, duration: this.sereno ? 0 : 1.5, ease: 'power3.inOut' });
  }

  readonly alSoltar = new Set<() => void>();
  soltar(): void {
    if (!this.scroll.bloqueado) return;
    this.scroll.bloqueado = false;
    this.alSoltar.forEach((f) => f());
    gsap.killTweensOf(this.foco);
    gsap.to(this.foco, { cantidad: 0, duration: this.sereno ? 0 : 1.2, ease: 'power3.inOut' });
  }

  /** Lugar de un punto en la pantalla, de 0 a 1. */
  proyectar(a: Ancla): EnPantalla | null {
    const { escena, u } = this.estado;
    return this.tramos[escena].render.proyectar(a, u, this.fotograma);
  }

  render(recurso: string): EscenaRender | undefined {
    return this.renders.get(recurso);
  }

  // ── Mirada ──────────────────────────────────────────────────────────────────

  apuntar(x: number, y: number): void {
    this.puntero.x = x;
    this.puntero.y = y;
    this.ultimoGesto = this.tiempo;
  }

  coger(): void {
    this.giro.cogido = true;
    this.giro.inercia = 0;
  }

  /** Arrastre en fracciones de pantalla. La imagen sigue al dedo. */
  arrastrar(dx: number, dy: number, dt: number): void {
    if (!this.tramos[this.estado.escena].def.camara.mirar || this.foco.cantidad > 0.1) return;
    const ancho = this.anchoVista();
    const [a, b] = this.estado.limites;
    const g = this.giro;
    // Cerca del límite cuesta más girar.
    const resto = dx > 0 ? b - g.mg : g.mg - a;
    const v = dx * ancho * acotar(resto / 0.12, 0, 1);
    g.mg += v;
    g.mc = acotar(g.mc + dy * ancho * 0.45, -0.1, 0.1);
    g.inercia = dt > 0 ? mezclar(g.inercia, v / dt, 0.5) : g.inercia;
    this.ultimoGesto = this.tiempo;
  }

  dejar(): void {
    this.giro.cogido = false;
  }

  /** Gira la cabeza un poco: teclado. */
  girar(sentido: number): void {
    if (!this.tramos[this.estado.escena].def.camara.mirar) return;
    this.giro.mg = acotar(this.giro.mg + sentido * 0.09, ...this.estado.limites);
    this.ultimoGesto = this.tiempo;
  }

  private anchoVista(): number {
    return innerWidth > innerHeight ? 1.45 : 0.75;
  }

  private mirar(dt: number, avance: number, def: EscenaRecorrido): void {
    const g = this.giro;
    const p = this.puntero;
    const [a, b] = this.estado.limites;
    if (!g.cogido) {
      g.mg += g.inercia * dt;
      g.inercia *= Math.exp(-dt * 5);
      // Al volver a andar, la cabeza vuelve al frente.
      const vuelve = Math.exp(-Math.abs(avance) / 0.15);
      g.mg *= vuelve;
      g.mc *= vuelve;
    }
    g.mg = acotar(g.mg, a, b);
    const k = 1 - Math.exp(-dt * 9);
    g.g += (g.mg - g.g) * k;
    g.c += (g.mc - g.c) * k;
    const kp = 1 - Math.exp(-dt * 3.2);
    p.sx += (p.x - p.sx) * kp;
    p.sy += (p.y - p.sy) * kp;
    const libre = (1 - 0.7 * this.foco.cantidad) * (this.sereno ? 0 : 1);
    const r = def.camara.raton * libre;
    const s = def.camara.respira * libre;
    const t = this.tiempo;
    const m = this.fotograma.mirada;
    m.guinada = g.g - p.sx * 0.028 * r + Math.sin(t * 0.31) * 0.0028 * s;
    m.cabeceo = g.c - p.sy * 0.016 * r + Math.sin(t * 0.43 + 1) * 0.0018 * s;
    m.x = p.sx * 0.06 * r + Math.sin(t * 0.37) * 0.010 * s;
    m.y = -p.sy * 0.03 * r + Math.sin(t * 0.53) * 0.006 * s;
    this.estado.mirada = g.g;
  }

  // ── Bucle ───────────────────────────────────────────────────────────────────

  /** Parte descargada de lo que hace falta para empezar, de 0 a 1. */
  get cargado(): number {
    const { i, u } = this.donde(this.scroll.destino);
    return this.tramos[i].render.avance(u);
  }

  async preparar(): Promise<void> {
    this.scroll.saltar(this.scroll.destino);
    await Promise.all([this.cargada(this.scroll.posicion), this.lienzo.calentar(), ...[...this.renders.values()].map((r) => r.calentar?.())]);
  }

  private async cargada(s: number): Promise<void> {
    const { i, u } = this.donde(s);
    const { render } = this.tramos[i];
    while (!render.lista(u)) {
      render.atender(u, 1);
      this.lienzo.subidas.avanzar(12);
      await new Promise((ok) => setTimeout(ok, 16));
    }
  }

  empezar(): void {
    if (this.marcha) return;
    this.marcha = true;
    this.antes = performance.now();
    this.calidad.reiniciar(1.5);
    const ciclo = (ahora: number) => {
      requestAnimationFrame(ciclo);
      if (document.hidden) return;
      const dt = Math.min(0.1, Math.max(0, (ahora - this.antes) / 1000));
      // En reposo basta con la mitad de fotogramas para el follaje y la respiración.
      const calma = this.scroll.quieto > 4 && this.tiempo - this.ultimoGesto > 4 && !gsap.isTweening(this.foco);
      this.alterno = calma && !this.alterno;
      if (calma && this.alterno && dt < 0.03) return;
      this.antes = ahora;
      if (!calma) this.calidad.medir(dt);
      this.paso(dt);
    };
    requestAnimationFrame(ciclo);
  }

  private paso(dt: number): void {
    this.tiempo += dt;
    this.lienzo.subidas.avanzar(2.5);
    const e = this.estado;
    const antes = this.scroll.posicion;
    if (!this.saltando && !this.scroll.viajando && Math.abs(this.scroll.destino - antes) > 4 && !this.sereno) void this.ir(this.scroll.destino);
    e.esperando = false;
    this.scroll.avanzar(dt, (s) => {
      const d = this.donde(s);
      const listo = this.tramos[d.i].render.lista(d.u);
      if (!listo) e.esperando = true;
      return listo;
    });
    const avance = this.scroll.posicion - antes;
    this.asentar(dt, avance);
    const s = acotar(this.scroll.posicion + this.asiento, 0, e.total);
    const d = this.donde(s);
    Object.assign(e, { escena: d.i, t: d.t, u: d.u, s, velocidad: this.scroll.velocidad, quieto: this.scroll.quieto, foco: this.foco.cantidad });
    this.atender(s, avance < 0 ? -1 : 1);
    const tr = this.tramos[d.i];
    const f = this.fotograma;
    f.tiempo = this.sereno ? 0 : this.tiempo;
    f.ancho = this.lienzo.ancho;
    f.alto = this.lienzo.alto;
    f.foco = this.foco.cantidad > 1e-3 ? this.foco : null;
    e.limites = tr.def.camara.mirar ? tr.render.limites(d.u, f) : [0, 0];
    this.mirar(dt, avance, tr.def);
    e.rumbo = (tr.render.rumbo?.(d.u, f) ?? 0) + e.mirada;
    if (this.sereno) this.pintarQuieto(dt, s);
    else this.pintar(d);
    this.oyentes.forEach((x) => x(e, dt));
  }

  /** Si el visitante se detiene entre dos imágenes, la cámara termina de llegar a la que iba. */
  private asentar(dt: number, avance: number): void {
    if (Math.abs(avance) > 1e-4) this.sentido = Math.sign(avance);
    // Al volver a moverse, la diferencia se absorbe andando: el sentido siempre lo decide el visitante.
    this.asiento *= Math.exp(-Math.abs(avance) / 1.1);
    const parado = this.scroll.quieto >= 0.14 && Math.abs(this.scroll.velocidad) < 0.25;
    if (this.sereno || !parado || this.scroll.viajando || this.foco.cantidad > 0) {
      this.asientoV *= Math.exp(-dt * 10);
      return;
    }
    const p = this.scroll.posicion;
    const { i, u } = this.donde(p);
    const tr = this.tramos[i];
    if (!tr.render.asiento) return;
    const meta = tr.inicio + this.momento(tr, tr.render.asiento(u, this.sentido)) * tr.largo - p;
    const w = 4.2;
    this.asientoV = acotar(this.asientoV + (w * w * (meta - this.asiento) - 2 * w * this.asientoV) * dt, -0.9, 0.9);
    this.asiento += this.asientoV * dt;
  }

  private atender(s: number, sentido: number): void {
    for (const r of new Set(this.tramos.map((t) => t.render))) {
      // El punto de este recurso más cercano a donde está el visitante.
      let cerca: Tramo | undefined;
      let d = Infinity;
      for (const t of this.tramos) {
        if (t.render !== r) continue;
        const x = Math.max(t.inicio - s, s - t.inicio - t.largo, 0);
        if (x < d) { d = x; cerca = t; }
      }
      if (d < 3.2) r.atender(this.punto(cerca!, acotar((s - cerca!.inicio) / cerca!.largo, 0, 1)), sentido);
      else if (d > 6) r.soltar();
    }
  }

  private pintar(d: { i: number; t: number; u: number }): void {
    const { compuesto } = this.lienzo;
    const f = this.fotograma;
    const tr = this.tramos[d.i];
    const sig = this.tramos[d.i + 1] as Tramo | undefined;
    const sal = tr.def.salida;
    let relevo: Relevo | null = null;
    if (sal?.tipo === 'ventana' && sig) {
      const cantidad = pared(d.t, sal.desde, sal.hasta);
      const u = mezclar(sal.previo[0], sal.previo[1], pared(d.t, sal.desde, 1.0001));
      if (cantidad > 0 && sig.render.dibujar(u, { ...f, foco: null }, compuesto[1], null)) relevo = { color: compuesto[1].textures[0], datos: compuesto[1].textures[1], cantidad, cruzado: false };
    }
    if (!tr.render.dibujar(d.u, f, compuesto[0], relevo)) return;
    let final: THREE.WebGLRenderTarget = relevo?.cruzado ? compuesto[1] : compuesto[0];
    if (sal?.tipo === 'enlace' && sig && d.t > sal.desde && sig.render.dibujar(sig.def.tramo[0], f, compuesto[1], null)) final = this.lienzo.enlazar(pared(d.t, sal.desde, 1));
    this.lienzo.revelar(final, this.tiempo);
  }

  /** Movimiento reducido: se muestra la vista más cercana y se cambia con un fundido breve. */
  private pintarQuieto(dt: number, s: number): void {
    const paradas = this.tramos.flatMap((t) => t.paradas);
    const v = this.vistaQuieta;
    const cerca = paradas.reduce((a, b) => (Math.abs(b - s) < Math.abs(a - s) ? b : a));
    if (cerca !== v.b && v.mezcla >= 1) Object.assign(v, { a: v.b < 0 ? cerca : v.b, b: cerca, mezcla: v.b < 0 ? 1 : 0 });
    v.mezcla = Math.min(1, v.mezcla + dt / 0.5);
    const { compuesto } = this.lienzo;
    const dibuja = (x: number, k: number) => {
      const d = this.donde(x);
      const { render } = this.tramos[d.i];
      render.atender(d.u, 1);
      return render.lista(d.u) && render.dibujar(d.u, this.fotograma, compuesto[k], null);
    };
    if (!dibuja(v.b, v.mezcla < 1 ? 1 : 0)) {
      v.mezcla = 0;
      return;
    }
    const d = this.donde(v.b);
    Object.assign(this.estado, { escena: d.i, t: d.t, u: d.u });
    if (v.mezcla < 1 && dibuja(v.a, 0)) this.lienzo.revelar(this.lienzo.enlazar(pared(v.mezcla, 0, 1)), 0);
    else this.lienzo.revelar(compuesto[v.mezcla < 1 ? 1 : 0], 0);
  }

  private redimensionar(): void {
    const { densidad, tope } = this.o.perfil;
    const w = innerWidth;
    const h = this.canvas.clientHeight || innerHeight;
    const k = Math.min(Math.min(devicePixelRatio || 1, densidad), Math.sqrt(tope / (w * h))) * this.calidad.escala;
    const [an, al] = [Math.max(2, Math.round(w * k)), Math.max(2, Math.round(h * k))];
    if (innerWidth < innerHeight !== this.parVertical) {
      const { i, t } = this.donde(this.scroll.posicion);
      this.trazar();
      this.scroll.saltar(this.tramos[i].inicio + t * this.tramos[i].largo);
      this.alTrazar.forEach((f) => f());
    }
    if (an === this.lienzo.ancho && al === this.lienzo.alto) return;
    this.lienzo.redimensionar(an, al);
    this.renders.forEach((r) => r.redimensionar(an, al));
    this.calidad.reiniciar();
  }
  readonly alTrazar = new Set<() => void>();
}
