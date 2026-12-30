/**
 * Todo lo que se dice del alojamiento está aquí. Lo que se deje vacío no aparece en la página.
 */
export const ALOJAMIENTO = {
  /** Tomado del tablero de letras que se ve en las fotos del baño. */
  nombre: 'Oasis Manzanillo del Mar',
  /** Dirección donde se publica, con https://. Con ella, al compartir el enlace sale la imagen de portada. */
  sitio: '',
  resumen: 'Casa de madera con terraza, cocina, dormitorio y baño, rodeada de jardín.',

  contacto: {
    /** Número con prefijo del país y solo cifras: 573001234567. Activa el botón de WhatsApp. */
    whatsapp: '',
    /** Como se quiera leer: +57 300 123 4567. */
    telefono: '',
    correo: '',
    direccion: '',
    /** Enlace a Google Maps o similar. */
    mapa: '',
    /** Página de reservas externa. Si existe, el botón «Pedir fechas» la abre. */
    reservas: '',
  },

  /** Lo que se puede comprobar en las fotos. */
  datos: ['Cama doble y litera', 'Aire acondicionado', 'Cocina con nevera y barra', 'Escritorio junto a la ventana', 'Baño con ducha', 'Terraza cubierta y jardín'],

  /** Aviso sobre las imágenes. Quitar cuando el recorrido use solo fotografías y vídeo reales. */
  aviso: 'Recorrido recreado con IA a partir de fotos reales. Las fotos que se abren en cada espacio no están recreadas.',
} as const;
