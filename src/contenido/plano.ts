/**
 * Esquema de la casa para orientarse. No está a escala: coloca los espacios y sus puertas
 * en el orden en que se recorren. Se dibuja en una cuadrícula de 140 x 132.
 */
export const PLANO = {
  caja: [0, 0, 140, 130],

  /** Superficie cubierta: el fondo sobre el que se lee el plano. */
  planta: 'M4 4H124V44H96V72H124V112H4Z',
  /** Paredes, con los huecos de las puertas. */
  muros: 'M4 4H124V44H94M80 44H64M50 44H4V4M4 44V80H20M56 80H70V44M78 44V72H70V112H124V100M124 86V72H94M80 72H78M96 44V72',
  /** La baranda de la terraza y el cristal de la ventana del baño. */
  finas: 'M4 80V112H66M122.6 86V100M125.4 86V100',

  /** Superficie de cada escena con nombre: se resalta y se puede pulsar. */
  zonas: {
    terraza: 'M4 80H70V112H4Z',
    cocina: 'M4 44H70V80H4Z',
    dormitorio: 'M4 4H76V44H4Z',
    escritorio: 'M76 4H124V44H76Z',
    bano: 'M70 72H124V112H70Z',
    jardin: 'M4 112H124V72H140V130H4Z',
  } as Record<string, string>,

  /** Por dónde se anda, para los puntos de cada recurso. */
  camino: {
    casa: [
      { en: 1, x: 38, y: 104 }, { en: 4, x: 37, y: 92 }, { en: 10, x: 40, y: 79 }, { en: 17, x: 35, y: 69 }, { en: 20, x: 26, y: 66 }, { en: 24, x: 30, y: 62 },
      { en: 30, x: 48, y: 55 }, { en: 34, x: 57, y: 43 }, { en: 37, x: 55, y: 33 }, { en: 40, x: 50, y: 24 }, { en: 45, x: 55, y: 14 }, { en: 51, x: 76, y: 13 },
      { en: 54, x: 86, y: 20 }, { en: 58, x: 88, y: 32 }, { en: 61, x: 87, y: 45 }, { en: 64, x: 87, y: 60 }, { en: 68, x: 86, y: 74 }, { en: 72, x: 82, y: 82 },
      { en: 75, x: 86, y: 86 }, { en: 76, x: 125, y: 93 },
    ],
    terraza: [{ en: 0, x: 125, y: 93 }, { en: 0.2, x: 133, y: 108 }, { en: 0.5, x: 96, y: 124 }, { en: 0.8, x: 60, y: 116 }, { en: 1, x: 50, y: 103 }],
  } as Record<string, { en: number; x: number; y: number }[]>,

  /** Hacia dónde miraba quien hizo la foto de la terraza, en grados desde arriba y hacia la derecha. */
  rumbo: { terraza: 118 } as Record<string, number>,
};
