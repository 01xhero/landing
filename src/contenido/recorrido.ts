import type { VistaRelieve } from '../motor/EscenaRelieve';
import type { EscenaRecorrido } from '../motor/tipos';

/*
 * El recorrido, escena a escena. Aquí se cambian el orden, la duración, los textos, los
 * puntos de interés y los recursos; el motor no hace falta tocarlo. Está explicado en
 * docs/ESCENAS.md.
 */

// ── Con qué se dibuja cada escena ──────────────────────────────────────────────

export type Recurso =
  /**
   * Fotogramas que avanzan con el scroll: la película hecha con las tomas (tools/pelicula) o un vídeo
   * cualquiera (tools/medios/secuencia.mjs). En la película, los momentos son números de toma, de 1 a 78.
   */
  | { tipo: 'pelicula'; carpeta: string; enfoque?: { en: number; x: number }[]; descansos?: number[] }
  /** Una sola foto con profundidad: tools/medios/relieve.py. */
  | { tipo: 'relieve'; carpeta: string; apaisado: VistaRelieve[]; vertical: VistaRelieve[] };

export const RECURSOS: Record<string, Recurso> = {
  casa: {
    tipo: 'pelicula',
    carpeta: 'media/pelicula',
    // En las vistas principales el recorrido se demora.
    descansos: [1, 17, 37, 51, 75],
    // En un teléfono solo cabe una parte del ancho: hacia dónde se mira en cada toma.
    enfoque: [
      { en: 1, x: 0.42 }, { en: 4, x: 0.47 }, { en: 17, x: 0.4 }, { en: 20, x: 0.5 }, { en: 22, x: 0.62 }, { en: 27, x: 0.65 }, { en: 32, x: 0.58 },
      { en: 35, x: 0.4 }, { en: 37, x: 0.36 }, { en: 40, x: 0.48 }, { en: 44, x: 0.62 }, { en: 46, x: 0.68 }, { en: 49, x: 0.6 }, { en: 51, x: 0.52 },
      { en: 54, x: 0.62 }, { en: 55, x: 0.49 }, { en: 58, x: 0.52 }, { en: 63, x: 0.55 }, { en: 66, x: 0.53 }, { en: 70, x: 0.55 }, { en: 72, x: 0.62 }, { en: 75, x: 0.7 }, { en: 75.4, x: 0.43 }, { en: 76, x: 0.5 },
    ],
  },
  terraza: {
    tipo: 'relieve',
    carpeta: 'media/relieve/terraza',
    apaisado: [
      { en: 0, x: 0.3, y: 0.3, z: 0.9, miraX: 0.71, miraY: 0.45, campo: 42 },
      { en: 0.3, x: 0.2, y: 0.18, z: 0.45, miraX: 0.68, miraY: 0.49, campo: 50 },
      { en: 0.52, x: 0.06, y: 0.05, z: 0.12, miraX: 0.64, miraY: 0.545, campo: 57 },
      { en: 1, x: 0, y: 0, z: 0, miraX: 0.565, miraY: 0.665, campo: 65 },
    ],
    vertical: [
      { en: 0, x: 0.14, y: 0.1, z: 0.42, miraX: 0.78, miraY: 0.43, campo: 20 },
      { en: 0.42, x: 0.05, y: 0.04, z: 0.1, miraX: 0.76, miraY: 0.465, campo: 27 },
      { en: 1, x: 0, y: 0, z: 0, miraX: 0.65, miraY: 0.59, campo: 45 },
    ],
  },
  // Para añadir un vuelo de dron antes de la terraza: docs/ESCENAS.md.
  // dron: { tipo: 'pelicula', carpeta: 'media/secuencias/dron' },
};

/** Pantallas de scroll por fotograma. */
export const PASO = 0.07;

// ── Las escenas, en orden ──────────────────────────────────────────────────────

const andando = { respira: 1, raton: 1, mirar: true };

export const ESCENAS: EscenaRecorrido[] = [
  {
    id: 'terraza',
    nombre: 'Terraza',
    descripcion: 'Terraza cubierta con sofá, mecedora y mesa de ratán, frente a la puerta corredera de la casa.',
    recurso: 'casa',
    tramo: [1, 4],
    duracion: 1.15,
    camara: andando,
    menu: true,
    conecta: ['cocina', 'jardin'],
    textos: [{ desde: 0.3, hasta: 0.9, cuerpo: 'La visita empieza fuera, en la sala de la terraza.' }],
    puntos: [
      { id: 'sofa', tipo: 'ficha', ancla: { toma: 1, x: 0.75, y: 0.66 }, tramo: [1, 3], titulo: 'Sala de la terraza', fotos: ['terraza-jardin'], texto: 'Sofá, mecedora y mesa de ratán bajo techo, junto a la baranda del jardín.' },
      { id: 'puerta', tipo: 'paso', ancla: { toma: 4, x: 0.5, y: 0.7 }, tramo: [1.6, 5], titulo: 'Entrar', hacia: 'cocina' },
      { id: 'family', tipo: 'ficha', ancla: { toma: 1, x: 0.135, y: 0.38 }, tramo: [1, 3.4], titulo: 'Letras de la entrada', fotos: ['entrada-letras', 'fachada'], texto: 'La fachada es de madera y la puerta, corredera, de vidrio con marco negro.' },
    ],
  },
  {
    id: 'puerta',
    nombre: 'Entrada',
    descripcion: 'La puerta corredera de vidrio da paso a la cocina.',
    recurso: 'casa',
    tramo: [4, 17],
    duracion: 1.1,
    camara: andando,
    menu: false,
    conecta: ['terraza', 'cocina'],
    textos: [{ desde: 0.24, hasta: 0.8, cuerpo: 'Dos hojas de vidrio y ya estás dentro.' }],
    puntos: [],
  },
  {
    id: 'cocina',
    nombre: 'Cocina',
    descripcion: 'Cocina con nevera, fregadero, fogones y una barra de madera con tres taburetes.',
    recurso: 'casa',
    tramo: [17, 30],
    llegada: 17,
    duracion: 1,
    camara: andando,
    menu: true,
    conecta: ['terraza', 'dormitorio'],
    textos: [{ desde: 0.02, hasta: 0.5, titulo: 'Cocina', cuerpo: 'Fregadero y fogones bajo la ventana, y una barra de madera con tres taburetes.' }],
    puntos: [
      { id: 'nevera', tipo: 'ficha', ancla: { toma: 17, x: 0.135, y: 0.6 }, tramo: [15.8, 19.4], titulo: 'Nevera', fotos: ['nevera'], texto: 'Nevera con dispensador de agua y una bandeja con vasos encima.' },
      { id: 'barra', tipo: 'ficha', ancla: { toma: 17, x: 0.5, y: 0.55 }, tramo: [15.8, 22.4], titulo: 'Barra', fotos: ['cocina'], texto: 'La cocina vista desde el sofá: la barra queda en medio, con los tres taburetes.' },
      { id: 'al-dormitorio', tipo: 'paso', ancla: { toma: 27, x: 0.65, y: 0.47 }, tramo: [22, 32], titulo: 'Dormitorio', hacia: 'dormitorio' },
    ],
  },
  {
    id: 'dormitorio',
    nombre: 'Dormitorio',
    descripcion: 'Dormitorio con cama doble, litera de madera y aire acondicionado.',
    recurso: 'casa',
    tramo: [30, 41],
    llegada: 37,
    duracion: 1,
    camara: andando,
    menu: true,
    conecta: ['cocina', 'escritorio'],
    textos: [{ desde: 0.44, hasta: 0.84, titulo: 'Dormitorio', cuerpo: 'Una cama doble y una litera en la misma habitación.' }],
    puntos: [
      { id: 'cama', tipo: 'ficha', ancla: { toma: 37, x: 0.31, y: 0.65 }, tramo: [35, 38.6], titulo: 'Cama doble', fotos: ['cama'], texto: 'Cama doble con aire acondicionado en la pared.' },
      { id: 'litera', tipo: 'ficha', ancla: { toma: 40, x: 0.46, y: 0.42 }, tramo: [36.4, 41.6], titulo: 'Litera', fotos: ['dormitorio', 'dormitorio-escritorio'], texto: 'Litera de madera maciza con dos camas y escalera lateral.' },
    ],
  },
  {
    id: 'escritorio',
    nombre: 'Escritorio',
    descripcion: 'Escritorio con silla de oficina junto a la ventana.',
    recurso: 'casa',
    tramo: [41, 54],
    llegada: 51,
    duracion: 1,
    camara: andando,
    menu: true,
    conecta: ['dormitorio', 'bano'],
    textos: [{ desde: 0.42, hasta: 0.88, titulo: 'Escritorio', cuerpo: 'Mesa y silla de oficina con luz de ventana, por si el viaje trae trabajo.' }],
    puntos: [
      { id: 'mesa', tipo: 'ficha', ancla: { toma: 51, x: 0.46, y: 0.6 }, tramo: [44.4, 53], titulo: 'Escritorio', fotos: ['escritorio'], texto: 'El escritorio queda al otro lado de la litera, frente a la cortina.' },
      { id: 'al-bano', tipo: 'paso', ancla: { toma: 51, x: 0.83, y: 0.6 }, tramo: [50, 57], titulo: 'Baño', hacia: 'bano' },
    ],
  },
  {
    id: 'pasillo',
    nombre: 'Pasillo',
    descripcion: 'Pasillo de madera que une el dormitorio con el baño.',
    recurso: 'casa',
    tramo: [54, 64],
    duracion: 0.95,
    camara: andando,
    menu: false,
    conecta: ['escritorio', 'bano'],
    textos: [],
    puntos: [{ id: 'repisas', tipo: 'ficha', ancla: { toma: 58, x: 0.3, y: 0.68 }, tramo: [55, 60.6], titulo: 'Repisas', fotos: ['escritorio'], texto: 'Dos repisas de madera entre el escritorio y la puerta.' }],
  },
  {
    id: 'bano',
    nombre: 'Baño',
    descripcion: 'Baño amplio con lavabo sobre mueble de madera, ventanas altas y ducha.',
    recurso: 'casa',
    tramo: [64, 75],
    llegada: 75,
    duracion: 0.9,
    camara: andando,
    menu: true,
    conecta: ['escritorio', 'jardin'],
    textos: [{ desde: 0.62, hasta: 1.1, titulo: 'Baño', cuerpo: 'Lavabo sobre un mueble de madera, ventanas altas y ducha al fondo.' }],
    puntos: [
      { id: 'lavabo', tipo: 'ficha', ancla: { toma: 75, x: 0.73, y: 0.63 }, tramo: [66.4, 75.1], titulo: 'Lavabo', fotos: ['lavabo', 'rincon'], texto: 'Lavabo sobre un mueble de madera. En la otra esquina hay una repisa larga con percha.' },
      { id: 'ducha', tipo: 'ficha', ancla: { toma: 75, x: 0.31, y: 0.56 }, tramo: [73, 75.1], titulo: 'Ducha', fotos: ['ducha'], texto: 'La zona de ducha queda al fondo, bajo las ventanas altas.' },
      { id: 'al-jardin', tipo: 'paso', ancla: { toma: 75, x: 0.255, y: 0.33 }, tramo: [73, 75.1], titulo: 'Salir al jardín', hacia: 'jardin' },
    ],
  },
  {
    id: 'ventana',
    nombre: 'Salida al jardín',
    descripcion: 'La cámara sale por la ventana del baño hacia el jardín.',
    recurso: 'casa',
    // Después de la última toma: la cámara sube hasta la ventana y sale por ella.
    tramo: [75, 76],
    duracion: 1.1,
    camara: { respira: 0.6, raton: 0.6, mirar: false },
    salida: { tipo: 'ventana', desde: 0.18, hasta: 0.6, previo: [0, 0.12] },
    menu: false,
    conecta: ['bano', 'jardin'],
    textos: [],
    puntos: [],
  },
  {
    id: 'jardin',
    nombre: 'Jardín',
    descripcion: 'Jardín con palmeras y césped visto desde la terraza.',
    recurso: 'terraza',
    tramo: [0.12, 1],
    llegada: 1,
    duracion: 1.5,
    camara: { respira: 0.8, raton: 1, mirar: true },
    menu: true,
    conecta: ['bano', 'terraza'],
    textos: [{ desde: 0.12, hasta: 0.6, titulo: 'Jardín', cuerpo: 'Palmeras y césped al otro lado de la baranda.' }],
    puntos: [],
  },
  {
    id: 'reserva',
    nombre: 'Reservar',
    descripcion: 'Final del recorrido: pedir fechas o volver a entrar.',
    recurso: 'terraza',
    tramo: [1, 1],
    duracion: 0.6,
    camara: { respira: 0.8, raton: 1, mirar: true },
    menu: false,
    conecta: ['terraza'],
    textos: [],
    puntos: [],
  },
];
