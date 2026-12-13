// Todo lo que cambia el cliente está aquí.
const CONFIG = {
  marca: "Tu Inmobiliaria",
  logotipo: "TU MARCA", // palabra corta para las letras gigantes
  whatsapp: "" // número con indicativo del país, solo dígitos. Vacío = WhatsApp deja elegir el contacto
};

// yaw/pitch = dirección en grados. puntos = flechas para pasar a otro ambiente.
const INMUEBLES = [
  {
    id: "apto-moderno", titulo: "Apartamento moderno", tipo: "Apartamento", ciudad: "Medellín",
    precio: 285000000, habitaciones: 1, banos: 1, area: 52,
    descripcion: "Habitación amplia con escritorio, buena luz natural y baño remodelado.",
    ambientes: [
      { id: "apto-habitacion", nombre: "Habitación", fotos: 3, yaw: 60,
        puntos: [{ a: "apto-bano", yaw: 167, pitch: -8 }] },
      { id: "apto-bano", nombre: "Baño", fotos: 2, yaw: 0,
        puntos: [{ a: "apto-habitacion", yaw: 116, pitch: -8 }] }
    ]
  },
  {
    id: "casa-campestre", titulo: "Casa campestre", tipo: "Casa", ciudad: "Rionegro",
    precio: 690000000, habitaciones: 3, banos: 2, area: 210,
    descripcion: "Sala con chimenea, habitación principal con vista al jardín y baño con tina.",
    ambientes: [
      { id: "casa-sala", nombre: "Sala", area: 48, nota: "Ventanales al jardín y chimenea.", fotos: 2, yaw: 40,
        puntos: [{ a: "casa-habitacion", yaw: -37, pitch: -5 }] },
      { id: "casa-habitacion", nombre: "Habitación", area: 32, nota: "Clósets empotrados y vista verde.", fotos: 2, yaw: 30,
        puntos: [{ a: "casa-bano", yaw: -82, pitch: -8 }, { a: "casa-sala", yaw: -116, pitch: -8 }] },
      { id: "casa-bano", nombre: "Baño", area: 14, nota: "Tina, ducha aparte y luz natural.", fotos: 2, yaw: -40,
        puntos: [{ a: "casa-habitacion", yaw: 87, pitch: -8 }] }
    ]
  },
  {
    id: "loft-madera", titulo: "Loft en madera", tipo: "Apartamento", ciudad: "Medellín",
    precio: 420000000, habitaciones: 2, banos: 1, area: 95,
    descripcion: "Espacio social abierto con acabados en madera, comedor y zona de juegos.",
    ambientes: [
      { id: "loft-salon", nombre: "Salón social", fotos: 3, yaw: -10, puntos: [] }
    ]
  }
];
// Para agregar un video: video: "videos/archivo.mp4" dentro del inmueble.
