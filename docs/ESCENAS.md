# Cambiar el recorrido

Casi todo se cambia en dos archivos, sin tocar el motor:

| Qué quieres cambiar | Dónde |
| --- | --- |
| Nombre, contacto, WhatsApp, reservas, aviso de IA | `src/contenido/alojamiento.ts` |
| Escenas, orden, duración, textos, puntos de interés, rótulos | `src/contenido/recorrido.ts` |
| Plano pequeño de la casa | `src/contenido/plano.ts` |
| Fotos que se abren en los puntos | `tools/medios/fotos.json` y `npm run fotos` |

Con `npm run dev` abierto, la página se actualiza sola al guardar.

## Datos del alojamiento

En `alojamiento.ts`, lo que se deje vacío no aparece en la página. No hay botones que no hagan nada.

- `whatsapp`: solo cifras, con el prefijo del país (`573001234567`). Activa el botón de WhatsApp, que se abre con las fechas ya escritas.
- `reservas`: si hay una página de reservas externa, «Pedir fechas» la abre.
- `sitio`: la dirección donde se publica, con `https://`. Hace falta para que salga la imagen de portada al compartir el enlace.
- `aviso`: quítalo cuando el recorrido use solo fotos y vídeo reales.

## Cómo se ordena una escena

Cada elemento de `ESCENAS` es una parte del recorrido. Su orden en la lista es el orden del scroll.

```ts
{
  id: 'cocina',                 // también es su dirección: …/#cocina
  nombre: 'Cocina',             // en el menú y en el plano
  descripcion: '…',             // para buscadores y lectores de pantalla
  recurso: 'casa',              // con qué se dibuja: una clave de RECURSOS
  tramo: [2, 5],                // de qué punto a qué punto del recurso
  llegada: 3,                   // dónde se aparece desde el menú
  duracion: 1,                  // 2 = el doble de scroll; [1, 0.8] = [apaisado, vertical]
  ritmo: 'pasos',               // «pasos» se demora en cada foto; «continuo» avanza igual
  camara: { respira: 1, raton: 1, mirar: true },
  textos: [{ desde: 0.18, hasta: 0.72, titulo: 'Cocina', cuerpo: '…' }],
  puntos: [ … ],
  conecta: ['terraza', 'dormitorio'],
  menu: true,
}
```

**Cómo se cuentan los puntos del recurso.** En la casa, `0` es la primera foto, `1` la segunda y así hasta `17`, que es la decimoctava. `2.5` es a mitad de camino entre la tercera y la cuarta. En una foto con relieve o en un vídeo se cuenta de `0` (principio) a `1` (final).

**Duración.** No se da en píxeles: el motor mide cuánto se anda y se gira en cada tramo, y `duracion` lo multiplica. Una puerta o un giro ya reciben más scroll sin hacer nada.

## Puntos de interés

```ts
// Acerca la cámara al objeto y abre sus fotos reales.
{ id: 'nevera', tipo: 'ficha', ancla: { toma: 4, x: 0.155, y: 0.6 },
  titulo: 'Nevera', texto: '…', fotos: ['nevera'] }

// Lleva a otra escena.
{ id: 'al-bano', tipo: 'paso', ancla: { toma: 12, x: 0.845, y: 0.5 },
  titulo: 'Baño', hacia: 'bano' }
```

`ancla` es un lugar de una foto: el número de foto (aquí se empieza en **1**) y su sitio, de 0 a 1 desde la esquina superior izquierda. El punto queda pegado al objeto aunque la cámara se mueva. Con `tramo: [a, b]` se decide en qué parte del recorrido se ofrece; si falta, aparece al estar cerca de su foto.

## Fotos reales de las fichas

1. Pon el original en la carpeta que indica `origen` en `tools/medios/fotos.json`.
2. Añade una línea con su nombre: `"cama": "foto-09.jpg"`.
3. `npm run fotos` (o `npm run fotos -- cama` para una sola).

La herramienta endereza la foto, la reduce y borra sus metadatos, incluida la ubicación.

## Rótulos dentro de la casa

`letreros` escribe palabras que están en el espacio, no encima de la pantalla: se tapan con lo que pasa por delante. `ancla` las pega a una pared; `suelto` las cuelga en el aire. `solo: 'apaisado'` o `solo: 'vertical'` da una versión para cada pantalla.

## Añadir un vídeo (el vuelo de dron)

El motor no reproduce el vídeo: lo convierte en imágenes, y el scroll decide cuál se ve. Por eso avanza, retrocede y se detiene con el dedo.

**1. Convertir el vídeo**

```bash
npm run secuencia -- "../videos/dron.mp4" dron
npm run secuencia -- "../videos/dron.mp4" dron --desde=2.5 --hasta=14 --fotogramas=240
```

Crea `public/media/secuencias/dron/` con dos tamaños, uno para ordenador y otro para teléfono. Necesita [FFmpeg](https://ffmpeg.org); si no está en el PATH, indica dónde con `--ffmpeg=ruta`.

**2. Darlo de alta** en `RECURSOS`, dentro de `recorrido.ts`:

```ts
dron: { tipo: 'secuencia', carpeta: 'media/secuencias/dron', centro: [0.5, 0.5] },
```

`centro` es la parte de la imagen que se conserva al recortar en un teléfono.

**3. Poner la escena la primera** de `ESCENAS`:

```ts
{
  id: 'llegada',
  nombre: 'Llegada',
  descripcion: 'Vuelo hasta la terraza de la casa.',
  recurso: 'dron',
  tramo: [0, 1],
  duracion: 5,                                  // unas cinco pantallas de scroll
  ritmo: 'continuo',
  camara: { respira: 0.5, raton: 0.6, mirar: false },
  salida: { tipo: 'enlace', desde: 0.92 },      // se une con la primera foto
  textos: [],
  puntos: [],
  conecta: ['terraza'],
  menu: true,
},
```

**Para que la unión no se note**, la última imagen del vídeo tiene que parecerse mucho a la primera vista de la terraza: misma puerta, mismo encuadre y misma luz. El enlace funde dos imágenes casi iguales; si son distintas, se verá un fundido.

## Cambiar una foto del recorrido

Las 18 fotos no son un pase de imágenes. Cada una está repartida en paredes, suelo, puertas y muebles colocados en el espacio, y todo eso se calcula a partir de la foto. Por eso no basta con sustituir el archivo:

1. Cambia la imagen en la carpeta original y, si varía el nombre, en `recorrido.json`. El orden no se toca.
2. Repite el cálculo de esa foto y de sus vecinas. Está en [RECONSTRUCCION.md](RECONSTRUCCION.md); pide una tarjeta gráfica NVIDIA.

## Añadir un espacio

- **Con una sola foto** (una zona exterior, unas vistas): `tools/medios/relieve.py` le da profundidad y la cámara puede moverse dentro. Luego se da de alta como `tipo: 'relieve'`, igual que `terraza`.
- **Con un vídeo**: igual que el dron.
- **Con varias fotos por las que se anda**: ordénalas en `recorrido.json` y repite la reconstrucción.

Después de dar de alta el recurso, añade su escena en `ESCENAS`. Si quieres que salga en el plano, dibuja su zona y su camino en `plano.ts`; si no, el plano sencillamente no la sitúa.

## Pasar de un recurso a otro

Dentro de la casa no hay transiciones: se camina. Entre dos recursos distintos se usa `salida`:

| `salida` | Qué hace |
| --- | --- |
| `{ tipo: 'ventana', desde, hasta, previo }` | La escena siguiente se ve por el hueco de una ventana y la cámara lo atraviesa |
| `{ tipo: 'enlace', desde }` | Une dos imágenes casi iguales, como el final de un vídeo y la primera foto |

Los cristales de la ventana se dibujan en `ventana.cristales`, con las esquinas de cada uno sobre la foto.

## Cambiar cómo responde

| Qué | Dónde |
| --- | --- |
| Ratón, dedo y teclado | `src/interfaz/Gestos.ts` |
| Cuánto gira la vista con el ratón o al arrastrar | `mirar()` y `arrastrar()` en `src/motor/Director.ts` |
| Suavidad con que la cámara sigue al scroll | `w` en `src/motor/Desplazamiento.ts` (más alto, más directo) |
| Que la cámara termine el paso al parar | `asentar()` en `Director.ts` |
| Cuánto scroll pide todo el recorrido | `PASO` en `recorrido.ts` |
| Colores, letra y márgenes | `src/estilos/base.css` |
