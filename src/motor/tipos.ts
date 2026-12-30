import type * as THREE from 'three';

// ── Datos que producen las herramientas ────────────────────────────────────────

/** Película del recorrido: lo que escriben tools/pelicula/7_exportar.py o, a partir de un vídeo, tools/medios/secuencia.mjs. */
export interface DatosPelicula {
  fotogramas: number;
  grande: [number, number];
  movil: [number, number];
  /** Momento del recorrido en que cae cada fotograma: número de toma, con decimales entre dos. Sin él van de 0 a 1 por igual. */
  toma?: number[];
  /** Cámara de cada fotograma: giro (positivo hacia la izquierda), focal sobre el ancho y horizonte sobre el alto. */
  camara?: [number, number, number][];
  /**
   * Mapas de movimiento, en pliegos de varios fotogramas. De cada uno: movimiento general al siguiente y al
   * anterior (dos planos), mínimo y alcance de lo que se aparta de él, y mínimo y alcance de la distancia inversa.
   */
  mapas?: { tamano: [number, number]; pliego: number; sigue: number[][]; viene: number[][]; cerca: [number, number][] };
  /** Ventana por la que se ve la escena siguiente: primer fotograma y, desde él, sus cuatro esquinas. */
  hueco?: { desde: number; esquinas: [number, number][][] };
}

// ── Contrato de una escena dibujable ───────────────────────────────────────────

/** Lo que aporta el visitante a la cámara: ratón, dedo y teclado. Metros y radianes. */
export interface Mirada {
  guinada: number;
  cabeceo: number;
  x: number;
  y: number;
}

/** Punto señalado en una imagen: en qué momento del recurso (el número de toma) y su sitio en ella, de 0 a 1. */
export interface Ancla {
  toma: number;
  x: number;
  y: number;
}

/** Acercamiento a un punto de interés. */
export interface Foco {
  ancla: Ancla;
  /** De 0 (cámara en su sitio) a 1 (junto al objeto). */
  cantidad: number;
  /** Dónde queda el objeto en pantalla: de -1 (izquierda, abajo) a 1. */
  lado: number;
  altura: number;
}

export interface Fotograma {
  tiempo: number;
  ancho: number;
  alto: number;
  mirada: Mirada;
  foco: Foco | null;
}

/** Otra escena que se ve a través de un hueco (una ventana) de la actual. */
export interface Relevo {
  color: THREE.Texture;
  datos: THREE.Texture;
  cantidad: number;
  /** La cámara ya ha cruzado el hueco: solo queda la otra escena. Lo decide quien dibuja. */
  cruzado: boolean;
}

export interface EnPantalla {
  /** De 0 a 1 desde la esquina superior izquierda. */
  x: number;
  y: number;
  visible: boolean;
}

/**
 * Una forma de dibujar: una película que avanza con el scroll o una foto con relieve. El
 * director solo conoce este contrato, así que añadir otra técnica no obliga a tocar el resto.
 */
export interface EscenaRender {
  /** Pide lo que hace falta alrededor de `u` y suelta lo que queda lejos. */
  atender(u: number, sentido: number): void;
  /** ¿Se puede dibujar `u` sin huecos? */
  lista(u: number): boolean;
  /** Parte cargada de lo imprescindible para empezar en `u`, de 0 a 1. */
  avance(u: number): number;
  /** Compila lo que vaya a usar, antes de empezar. */
  calentar?(): Promise<void>;
  redimensionar(ancho: number, alto: number): void;
  dibujar(u: number, f: Fotograma, destino: THREE.WebGLRenderTarget, relevo: Relevo | null): boolean;
  proyectar(a: Ancla, u: number, f: Fotograma): EnPantalla | null;
  /** Cuánto se puede girar a cada lado sin salirse de lo que existe: [derecha (negativo), izquierda]. */
  limites(u: number, f: Fotograma): [number, number];
  /** Lo que cuesta recorrer un tramo corto alrededor de `u`, en fotogramas. Por defecto, la escena entera ocupa una pantalla. */
  esfuerzo?(u: number): number;
  /** Hacia dónde mira la cámara en `u`, en radianes y positivo hacia la izquierda. */
  rumbo?(u: number, f: Fotograma): number;
  /** Dónde termina la cámara si el visitante se detiene en `u`. Por defecto, ahí mismo. */
  asiento?(u: number, sentido: number): number;
  /** Vistas entre `a` y `b` que se enseñan una a una cuando se pide menos movimiento. Por defecto, la última. */
  vistas?(a: number, b: number): number[];
  soltar(): void;
}

// ── Configuración del recorrido ────────────────────────────────────────────────

/** Paso a la escena siguiente cuando no comparten recurso. */
export type Salida =
  /** La siguiente se ve por el hueco de una ventana y la cámara la atraviesa. Momentos de la escena, de 0 a 1. */
  | { tipo: 'ventana'; desde: number; hasta: number; previo: [number, number] }
  /** Dos imágenes casi iguales se funden: el final de un vídeo y la primera toma. */
  | { tipo: 'enlace'; desde: number };

export interface PuntoInteres {
  id: string;
  ancla: Ancla;
  /** Lo que se lee al abrirse la marca. */
  titulo: string;
  /** «ficha» acerca la cámara y enseña la foto real; «paso» lleva a otra escena. */
  tipo: 'ficha' | 'paso';
  texto?: string;
  /** Fotos reales, por su nombre en public/media/fotos. */
  fotos?: string[];
  /** Escena de destino en los puntos de paso. */
  hacia?: string;
  /** Tramo del recurso en que se ofrece. Por defecto, a menos de dos tomas de la suya. */
  tramo?: [number, number];
}

export interface TextoEscena {
  /** Tramo de la escena en que se lee, de 0 a 1. */
  desde: number;
  hasta: number;
  titulo?: string;
  cuerpo?: string;
}

export interface EscenaRecorrido {
  /** También es su dirección: la página se abre en la cocina con #cocina. */
  id: string;
  nombre: string;
  /** Resumen que leen los lectores de pantalla y los buscadores. */
  descripcion: string;
  /** Con qué se dibuja: una clave de RECURSOS. */
  recurso: string;
  /** Primer y último momento dentro del recurso: números de toma en la película, y de 0 a 1 en un vídeo o una foto con relieve. */
  tramo: [number, number];
  /** Punto al que se llega desde el menú. Por defecto, el primero. */
  llegada?: number;
  /** Duración relativa del scroll: 1 es el paso natural. Con dos valores, [apaisado, vertical]. */
  duracion: number | [number, number];
  camara: {
    /** Vaivén de la cámara en reposo, de 0 a 1. */
    respira: number;
    /** Cuánto responde al ratón, de 0 a 1. */
    raton: number;
    /** Si se puede arrastrar para mirar alrededor. */
    mirar: boolean;
  };
  salida?: Salida;
  textos: TextoEscena[];
  puntos: PuntoInteres[];
  /** Escenas a las que se llega andando desde esta. */
  conecta: string[];
  /** ¿Aparece en el menú de espacios? */
  menu: boolean;
}

export const pared = (v: number, a: number, b: number): number => {
  const t = Math.max(0, Math.min(1, (v - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
export const mezclar = (a: number, b: number, t: number): number => a + (b - a) * t;
export const acotar = (v: number, a: number, b: number): number => Math.max(a, Math.min(b, v));
