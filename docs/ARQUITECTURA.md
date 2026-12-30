# Cómo funciona

## La idea

Las 18 fotos del recorrido no se muestran una detrás de otra. Cada foto se ha repartido antes en paredes, suelo, techo, puertas y muebles, y cada pieza tiene su sitio en metros dentro de la casa. El navegador dibuja esas piezas en 3D y mueve una cámara entre ellas. Al llegar a un punto de parada la imagen es la foto exacta; entre dos paradas se ven las dos fotos colocadas en el mismo espacio, y cada punto de la pantalla lo enseña la que mejor lo ve.

```
scroll ──► Desplazamiento ──► Director ──► escena y punto ──► EscenaRender ──► Lienzo ──► pantalla
           (seguidor suave)   (línea de     (u)               (tomas, relieve   (obturador,
                               tiempo)                         o secuencia)      relleno, grano)
                                  │
                                  └──► Estado ──► interfaz: textos, puntos, plano, menú, cierre
```

Todo sale de una sola cifra, la posición del scroll. Por eso el recorrido va igual hacia delante que hacia atrás y no se descoloca al cambiar de sentido.

## Carpetas

| Carpeta | Qué hay |
| --- | --- |
| `src/contenido/` | Lo que se cambia sin programar: escenas, textos, contacto, plano. Ver [ESCENAS.md](ESCENAS.md) |
| `src/motor/` | Scroll, cámara, carga y dibujo. No sabe nada de esta casa |
| `src/motor/sombreadores/` | Los programas que corren en la tarjeta gráfica |
| `src/interfaz/` | Lo que se lee y se toca: puntos, fichas, menú, reserva, cursor |
| `src/estilos/` | Hojas de estilo |
| `public/media/` | Imágenes y geometría ya preparadas |
| `tools/medios/` | Preparar fotos, vídeos, relieves y la portada |
| `tools/reconstruccion/` | De las 18 fotos a la geometría. Ver [RECONSTRUCCION.md](RECONSTRUCCION.md) |
| `tools/pruebas/` | Pruebas en un navegador de verdad |

## Las piezas del motor

### Desplazamiento

Convierte el scroll en una posición medida en pantallas. La cámara no salta a donde está la barra: la sigue con un muelle amortiguado que arranca y se detiene con suavidad y tiene un tope de velocidad. Si lo siguiente no ha terminado de cargar, espera ahí en vez de enseñar un hueco.

### Director

La línea de tiempo maestra. Reparte el scroll entre las escenas según lo que se anda y se gira en cada una, y en cada fotograma decide:

- la escena y el punto exacto dentro de ella;
- qué recursos hay que tener listos y cuáles se pueden soltar;
- la mirada del visitante (ratón, arrastre, teclado) y el acercamiento a un detalle;
- si hay que terminar un paso: al parar a mitad de camino, la cámara lo completa sola;
- la transición, cuando la escena siguiente usa otro recurso.

Los saltos largos (menú, enlaces) no recorren toda la casa: se cierra una puerta corredera, se carga el destino y se abre.

### EscenaRender

El contrato que cumple cualquier forma de dibujar. El director solo conoce esto, así que se puede añadir otra técnica sin tocar el resto.

| Método | Para qué |
| --- | --- |
| `atender(u, sentido)` | Pedir lo que hace falta cerca de `u` y soltar lo lejano |
| `lista(u)` / `avance(u)` | Si ya se puede dibujar, y cuánto lleva cargado |
| `dibujar(u, fotograma, destino, relevo)` | Pintar en un destino intermedio |
| `proyectar(ancla, u, fotograma)` | Dónde cae en pantalla un punto de una foto |
| `limites(u, fotograma)` | Cuánto se puede girar sin salirse de lo que existe |
| `esfuerzo(u)` | Cuánto cuesta ese tramo: decide el scroll que se le da |
| `soltar()` | Liberar la memoria |

Lo cumplen tres clases:

- **`EscenaTomas`**: la casa. Se explica abajo.
- **`EscenaRelieve`**: una sola foto con profundidad. La cámara se mueve dentro de ella; se usa en el jardín.
- **`EscenaSecuencia`**: un vídeo convertido en imágenes. Descarga primero una de cada dieciséis y luego rellena los huecos, así se puede recorrer entero enseguida.

### Lienzo

Los destinos intermedios y el último pase: rellena huecos, aplica el obturador (el barrido que tendría una cámara al moverse) y añade grano. También la penumbra detrás de los textos, que va en la propia imagen.

### Carga y memoria

- `Recursos` mantiene dos o tres fotos a cada lado de la actual, con prioridad para las de delante. Las demás se liberan. Si una falla, se reintenta con pausas cada vez más largas.
- `Subidas` pasa las imágenes a la tarjeta gráfica por franjas, unas pocas en cada fotograma. Antes se pasaban de golpe y se notaba un tirón al entrar en cada habitación.
- La geometría se descomprime en un proceso aparte (`geometria.worker.ts`).
- `Calidad` mide los fotogramas y baja la resolución de dibujo si el equipo no llega; la vuelve a subir cuando puede. En teléfonos se usan imágenes más pequeñas.

## Cómo se dibuja un paso entre dos fotos

`EscenaTomas` dibuja por separado la foto que se deja (A) y la que llega (B), las dos desde la misma cámara, y después las une píxel a píxel.

**1. Cada pieza va hacia su pareja.** Una pieza lleva tres posiciones: la suya, la que la hace coincidir con la foto anterior y la que la hace coincidir con la siguiente. Al andar se pasa de una a otra. Encima va un ajuste fino por puntos que corrige los últimos píxeles.

**2. Dos capas por foto.** La primera es lo que se ve. La segunda es lo que hay detrás de los muebles y más allá del borde, pintado de antemano. Así, cuando un objeto se aparta, detrás no hay un hueco.

**3. Lo inventado nunca tapa lo real.** La profundidad se reparte en dos mitades: en la cercana va lo que la foto enseña y en la lejana lo inventado (la continuación de paredes y suelo fuera del encuadre, y la segunda capa cuando está lejos de algo conocido).

**4. Cada punto de la pantalla elige.** No hay un fundido general. Un punto pasa de A a B cuando queda más centrado en B que en A, y lo que una foto ve de verdad pesa más que lo que la otra imagina. Si un objeto está claramente delante, tapa; si está en las dos fotos, solo se dibuja una vez.

**5. Barrido.** A mitad de cada paso los fotogramas llevan un ligero movimiento, como los de una cámara al andar.

Para verlo por dentro, en desarrollo, abre `http://localhost:5173/?ver`: rojo es la foto que se deja, azul la que llega, y lo oscuro es lo que ninguna foto enseña.

## Accesibilidad y equipos modestos

- **Movimiento reducido.** Si el sistema lo pide, o se activa en el menú, no hay cámara: se pasa de una vista a otra con un fundido breve.
- **Sin 3D.** Si el navegador no tiene WebGL 2, la página es una visita en fotografías con los mismos textos. Se puede ver con `?fotos`.
- **Teclado.** Flechas arriba y abajo para andar, izquierda y derecha para mirar, `M` para el menú, `Tab` para los puntos.
- **Buscadores y lectores de pantalla.** El texto de cada escena está en el HTML desde el principio; lo escribe `tools/vite/contenido.ts` a partir de `src/contenido/`.

## Pruebas

```bash
npm run comprobar          # tipos
npm run probar             # recorre la página en un navegador
npm run probar -- movil    # solo un grupo: escritorio, detalles, movil, sereno
```

`probar` abre Chrome sin ventana, entra, avanza, retrocede, cambia de sentido, abre las fichas, usa el menú y la reserva, gira el teléfono, provoca fallos de carga y mide los fotogramas por segundo.

En desarrollo, `window.recorrido` da acceso al director desde la consola:

```js
recorrido.director.aparecer(recorrido.director.lugar('cocina', 2.5));
```
