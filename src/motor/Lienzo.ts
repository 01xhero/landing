import * as THREE from 'three';
import { FRAG_ENLACE, FRAG_FINAL, VERT_PLANO } from './sombreadores/comunes';
import { Subidas } from './Subidas';

export interface OpcionesLienzo {
  /** Muestras del obturador: cuántas veces se promedia la imagen al moverse. */
  muestras: number;
}

/** Penumbra detrás de un texto: centro y radio en fracción de pantalla, y fuerza. */
export interface Velo {
  x: number;
  y: number;
  radio: number;
  fuerza: number;
}

/**
 * La superficie donde acaba todo: crea los destinos intermedios y hace el último pase
 * (obturador, relleno de huecos, revelado y grano). No sabe qué escena se dibuja.
 */
export class Lienzo {
  readonly renderer: THREE.WebGLRenderer;
  readonly subidas: Subidas;
  /** Precisión del destino de velocidades; sin ella no hay obturador. */
  readonly tipoDatos: THREE.TextureDataType;
  ancho = 1;
  alto = 1;
  obturador = 1;
  grano = 0.03;
  revelado = 1;
  readonly velo: Velo = { x: 0, y: 0, radio: 0.6, fuerza: 0 };
  /** Escena actual, escena siguiente y mezcla de ambas. */
  readonly compuesto: THREE.WebGLRenderTarget[] = [];

  private readonly escena = new THREE.Scene();
  private readonly camara = new THREE.Camera();
  private readonly triangulo: THREE.Mesh<THREE.BufferGeometry, THREE.RawShaderMaterial>;
  private readonly final: THREE.RawShaderMaterial;
  private union?: THREE.RawShaderMaterial;

  constructor(canvas: HTMLCanvasElement, o: OpcionesLienzo) {
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: false, alpha: false, stencil: false, depth: false, powerPreference: 'high-performance' });
    this.renderer.autoClear = false;
    this.renderer.setPixelRatio(1);
    this.subidas = new Subidas(this.renderer);
    const gl = this.renderer.getContext();
    this.tipoDatos = gl.getExtension('EXT_color_buffer_float') || gl.getExtension('EXT_color_buffer_half_float') ? THREE.HalfFloatType : THREE.UnsignedByteType;

    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
    this.final = this.material(FRAG_FINAL, {
      tColor: { value: null }, tDatos: { value: null }, uRes: { value: new THREE.Vector2() }, uObturador: { value: 1 }, uTiempo: { value: 0 },
      uRevelado: { value: 1 }, uGrano: { value: 0 }, uMuestras: { value: o.muestras }, uVelo: { value: new THREE.Vector4() },
    });
    this.triangulo = new THREE.Mesh(g, this.final);
    this.triangulo.frustumCulled = false;
    this.escena.add(this.triangulo);
  }

  set muestras(n: number) {
    this.final.uniforms.uMuestras.value = n;
  }

  /** Material de pantalla completa. */
  material(fragmentShader: string, uniforms: Record<string, THREE.IUniform>, defines: Record<string, number> = {}): THREE.RawShaderMaterial {
    return new THREE.RawShaderMaterial({ glslVersion: THREE.GLSL3, vertexShader: VERT_PLANO, fragmentShader, uniforms, defines, depthTest: false, depthWrite: false });
  }

  /** Destino con dos imágenes: color, y velocidad en pantalla con la distancia. */
  destino(profundidad: boolean, niveles = true): THREE.WebGLRenderTarget {
    const r = new THREE.WebGLRenderTarget(this.ancho, this.alto, {
      count: 2, depthBuffer: profundidad, stencilBuffer: false, type: THREE.UnsignedByteType, format: THREE.RGBAFormat,
      minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, generateMipmaps: false,
    });
    r.textures.forEach((t) => (t.colorSpace = THREE.NoColorSpace));
    r.textures[1].type = this.tipoDatos;
    if (niveles) {
      r.textures[0].minFilter = THREE.LinearMipmapLinearFilter;
      r.textures[0].generateMipmaps = true;
    }
    return r;
  }

  redimensionar(ancho: number, alto: number): void {
    this.ancho = ancho;
    this.alto = alto;
    this.renderer.setSize(ancho, alto, false);
    this.compuesto.splice(0).forEach((r) => r.dispose());
    this.compuesto.push(this.destino(false), this.destino(false), this.destino(false));
    (this.final.uniforms.uRes.value as THREE.Vector2).set(ancho, alto);
  }

  /**
   * Compila un sombreador de pantalla completa sin detener la página, y lo estrena donde no se ve.
   * Sin esto, el primer fotograma que lo usa se retrasa.
   */
  async compilar(m: THREE.RawShaderMaterial, aPantalla = false): Promise<void> {
    const destino = aPantalla ? null : this.compuesto[1];
    this.triangulo.material = m;
    this.renderer.setRenderTarget(destino);
    await this.renderer.compileAsync(this.escena, this.camara);
    if (!aPantalla) this.pase(m, destino);
  }

  calentar(): Promise<void> {
    return this.compilar(this.final, true);
  }

  pase(m: THREE.RawShaderMaterial, destino: THREE.WebGLRenderTarget | null): void {
    this.triangulo.material = m;
    this.renderer.setRenderTarget(destino);
    this.renderer.render(this.escena, this.camara);
  }

  /** Pasa de una escena a otra casi igual; el resultado queda en compuesto[2]. */
  enlazar(cantidad: number): THREE.WebGLRenderTarget {
    const [a, b, c] = this.compuesto;
    this.union ??= this.material(FRAG_ENLACE, { tA: { value: null }, tB: { value: null }, tDA: { value: null }, tDB: { value: null }, uMezcla: { value: 0 } });
    const u = this.union.uniforms;
    u.tA.value = a.textures[0];
    u.tDA.value = a.textures[1];
    u.tB.value = b.textures[0];
    u.tDB.value = b.textures[1];
    u.uMezcla.value = cantidad;
    this.pase(this.union, c);
    return c;
  }

  /** Lleva una escena ya dibujada a la pantalla. */
  revelar(origen: THREE.WebGLRenderTarget, tiempo: number): void {
    const u = this.final.uniforms;
    u.tColor.value = origen.textures[0];
    u.tDatos.value = origen.textures[1];
    u.uObturador.value = this.tipoDatos === THREE.HalfFloatType ? this.obturador : 0;
    u.uTiempo.value = tiempo;
    u.uRevelado.value = this.revelado;
    u.uGrano.value = this.grano;
    (u.uVelo.value as THREE.Vector4).set(this.velo.x, 1 - this.velo.y, this.velo.radio, this.velo.fuerza);
    this.pase(this.final, null);
  }
}
