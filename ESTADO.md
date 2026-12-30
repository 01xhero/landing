# Estado del recorrido — Oasis Manzanillo del Mar

**En pausa hasta mañana.** Última actualización: 29-12-2026, 22:55.

> **Para retomar:** abre Claude Code en `Vesper_recorrido_completo` y escribe
> «lee web/ESTADO.md y sigue por el siguiente paso».

**En una frase:** el paseo ya es una película continua que avanza y retrocede con el scroll, y estoy rehaciendo la entrada a la cocina, que es lo peor que queda.

**Todavía no se le puede enseñar al cliente.** La página abre y funciona, pero al cruzar la puerta corredera se ven paredes onduladas y la mesa y los taburetes rotos. El arreglo está a medias y aún no se ve en la página.

## Dónde me quedé

Antes, la entrada saltaba de tu foto 4 a la 17 y la película se inventaba todo el cruce. Ahora se apoya también en tus fotos **7 y 8**, que enseñan justo ese momento. En la prueba, que solo he mirado en pequeño, el interior de la cocina ya sale limpio en los tres tramos nuevos. Falta que **los marcos negros de la puerta se muevan rectos**: ahora se ondulan.

- [x] Fotos 7 y 8 corregidas: carteles, ventana y nevera iguales a los de la 17, y sin la esquina de una cama que nadie más enseña.
- [x] Fotos 1 a 4: quitado el borde doble del cartel de la pizza.
- [x] Cámaras, distancias, márgenes y ampliaciones de la 7 y la 8.
- [ ] **Siguiente paso:** marcar a mano los marcos de la puerta (medidas en las notas técnicas, punto 1).
- [ ] Calcular otra vez la película entera (unos 8 minutos) y pasarla a la página.

## Qué falta, en este orden

1. [ ] Terminar la entrada, como se explica arriba.
2. [ ] Corregir los fotogramas con defectos en otros tramos. El más visible es el inodoro, que cambia de postura de golpe al entrar al baño. La lista está en las notas técnicas, punto 3.
3. [ ] Revisar todo el recorrido en la página: adelante, atrás, rápido, detalles, menú y mirada libre, en escritorio y en teléfono.
4. [ ] Repetir las 60 pruebas automáticas. **No se han pasado con el motor nuevo.**
5. [ ] Imagen de portada, versión final (`npm run build`) e instalación desde cero. Nunca se han ejecutado.
6. [ ] Documentación, lista de recursos por generar, limpieza e informe final.

## Qué está hecho

- [x] **La causa del problema, localizada:**
  1. Con 18 fotos separadas uno o dos metros, cada foto se cortaba en piezas planas que se movían en 3D. De ahí lo que se cruzaba o salía del suelo.
  2. Las 78 fotos seguidas van y vienen: en unas 28 la imagen retrocede.
  3. Hay objetos que están en una foto y no en la siguiente, y aparecían de golpe.
- [x] **Película nueva:** 39 de las 78 fotos, en su orden y siempre hacia delante, con los fotogramas intermedios calculados. Las demás se saltan porque retroceden o contradicen a sus vecinas.
- [x] **Motor nuevo en la página.** Las piezas en 3D ya no existen.
- [x] **Salida por la ventana del baño al jardín**, con cámara continua.
- [x] **Velocidad:** recorrido completo a 60 imágenes por segundo en este PC, sin parones (peor imagen: 34 ms). La página entra en 2,5 segundos.
- [x] Vista en 16 puntos en escritorio y 18 en teléfono, sin errores. La entrada es la excepción ya dicha.

![La página el 29-12-2026 a las 22:34](docs/estado.jpg)

## Cómo verlo

En una terminal, dentro de la carpeta `web`:

```
npm run dev
```

Abre la dirección que aparece (normalmente http://localhost:5173/). Se avanza con la rueda o con el dedo y se mira alrededor arrastrando. La tecla **M** abre el menú de espacios.

## Lo que necesito de ti

Nada de esto bloquea el trabajo:

- **El nombre.** «Oasis Manzanillo del Mar» lo leí en el tablero de letras del baño. ¿Es correcto?
- **Contacto:** WhatsApp, teléfono, correo, dirección y enlace al mapa. Van en `src/contenido/alojamiento.ts`; lo que esté vacío no se muestra.
- **Vídeo de dron**, si lo tienes. Ahora mismo no hay ninguno.

## Límites que no arregla el código

Las fotos son imágenes de IA y se contradicen entre sí. He puesto de acuerdo lo que más se notaba, pero para la versión pública hay que cambiarlas por fotos o vídeo reales.

---
---

# Notas técnicas (para Claude)

Actualiza este archivo al terminar cada punto, no solo al final.

## Reglas del encargo

- Hablar al usuario en español, breve y claro. Decirle por dónde va el trabajo.
- Todo dentro de `web/`. No tocar sus fotos, `probar_recorrido.html`, `LEEME.txt`, `recorrido.json` ni su carpeta de Descargas.
- **Última petición (la que manda):** usar las 78 tomas como referencia y corregir la aparición de elementos, las animaciones durante el scroll, posición y escala, los cambios entre escenas y la coherencia visual. «No quiero que soluciones esto simplemente agregando más animaciones o efectos.» Tiene que poder presentarse al cliente.
- `LEEME.txt` de las 78: no reordenar; `recorrido.json` es la línea de tiempo; mezclar solo fotogramas contiguos; si uno no ha cargado, se queda el último visible, nunca negro; sin fundidos largos que enseñen dos puertas a la vez; las 6 alternativas no se incluyen solas; conservar el diseño de la página.
- El scroll mueve una cámara: reversible, sin saltos, un solo escenario, sin scroll snap ni zooms enormes.
- No quiere: landing, galería, carrusel, pase de fotos, vídeo de fondo automático, aspecto de videojuego, botones que no hacen nada, espacios que cambian entre fotogramas.
- Diseño prémium, natural y discreto. Sin tarjetas, contenedores redondeados, sombras exageradas, degradados decorativos, efecto cristal ni botones gigantes.
- Unas 60 imágenes por segundo, teléfono de verdad, movimiento reducido y alternativa sin WebGL.
- No afirmar que existe algo que no se ha generado. Explicar cada límite.
- **Ninguna descarga sin permiso expreso** (decir archivo, origen y tamaño). El vídeo intermedio con IA no se ha autorizado y seguramente ya no haga falta.
- Entregar: proyecto con `npm install` y `npm run dev`, README, documentos, guiones de procesado y lista de recursos por generar.
- Texto completo de las peticiones: mensajes del usuario en `C:\Users\Usuario\.claude\projects\C--Users-Usuario-Desktop-Vesper-recorrido-completo\4cf8f15f-892b-4b55-98c1-056674d63212.jsonl`.

## La página y la carpeta de trabajo NO coinciden ahora mismo

| | Página (`public/media/pelicula`, exportada 22:34) | Trabajo (`tools/.trabajo/pelicula`) |
|---|---|---|
| Tomas | 37, con el paso 4→17 directo | 39, con 7 y 8 (`secuencia.json`, `camaras.npz`) |
| Fotogramas | 223 (0–200 más 22 de la ventana) | Los mismos 223, viejos. Faltan los de 4→7→8→17 |
| Carteles de las tomas 1–4 | Con borde doble | Corregidos |
| Vidrio de salida | Asoma una franja azul abajo | Esquinas corregidas (22:35), sin exportar |

Los tres pasos nuevos tienen 13 fotogramas y el viejo 11: **todo lo posterior se corre dos números**, así que hay que calcular la película entera, no solo esos pasos.

## 1. Siguiente paso: los marcos de la puerta

En `tools/pelicula/a_mano.py`, dentro de `PIEZAS`, crear `(4, 7)`, `(7, 8)` y `(8, 17)` con `listones(...)`. Medidas a ojo, en % del ancho; afinarlas con `regla.py`:

| | Toma 4 | Toma 7 | Toma 8 |
|---|---|---|---|
| Jamba izquierda / exterior | 11,9–16,1 | — | exterior 0–3,8 |
| Vidrio izquierdo | 16,1–25,9 | 3,5–13,1 | canto 9,9–12,3 |
| Larguero izquierdo | 25,9–28,5 | 13,1–18,6 (junta en 15,7) | 3,8–9,9 |
| Hueco | 28,5–67,1 | 18,6–82,3 | 12,3–88,9 |
| Larguero derecho | 67,1–69,5 | 82,3–86,8 | 88,9–96 |
| Vidrio estrecho | 69,5–71,9 | 86,8–89,5 | — |
| Segundo larguero | 71,9–73,8 | 89,5–93,4 | — |
| Vidrio derecho | 73,8–90,3 | 93,4–100 | exterior 96–100 |
| Jamba derecha | 90,3–94,8 | — | — |

En la 4, además: dintel hasta y 4,9, solera desde y 91,8 y sofá en las siluetas 9, 13, 12 y 19. En la 17 la puerta ya se ha cruzado.

- **4→7:** tira a tira. Por el vidrio izquierdo de la 4 se ven la nevera y la pared: son del interior y no van con el marco. El reflejo de la 7 entra como pieza `a=None`, así aparece sobre el vidrio mientras la nevera pasa por detrás del larguero. El sofá sale por la derecha con `seco=True`, unas 2,6 veces mayor respecto al centro.
- **7→8:** larguero con larguero; el vidrio de la 7 sale por la izquierda.
- **8→17:** cada larguero sale por su lado y la pared la pone la 17.
- Después, mirar a tamaño real las patas de los taburetes en los tres pasos. Si se deshilachan, una pieza `seco` por pata.

Imagen de la última prueba: `tools/.trabajo/guiones/v78/imagenes/entrada_con_7_y_8.jpg`.

Volver atrás, si no convence: quitar 7 y 8 de `secuencia.json`, recuperar `guiones/v78/camaras_antes.npz` como `camaras.npz` y rehacer el margen de la 17. En `a_mano.py` se quitó lo que había para `(4, 17)` en `SALE`, `CORTES`, `MEZCLA` y `RITMO`.

## 2. Calcular y publicar la película

```
source "$SP/env.sh"; cd web/tools/pelicula
"$PY" ../.trabajo/guiones/v78/prueba.py salida.jpg 3 630 '4-7:0.2,0.5,0.8'   # ver momentos de un paso (con .png los guarda enteros)
"$PY" 6_pelicula.py --pasos 0-18      # estas dos a la vez, unos 8 min
"$PY" 6_pelicula.py --pasos 19-37
"$PY" 6b_salida.py --ver hoja.jpg     # siempre después: la salida por la ventana
"$PY" 7_exportar.py                   # a public/media/pelicula; solo recomprime lo que cambia
```

`--pasos` cuenta pasos de la secuencia desde 0. `u` es el número de la toma (1–78) y la escena de la ventana va de 75 a 76.

Para mirar la página: `node visita.mjs SALIDA.jpg COLS ANCHO ALTO '[["bano",70.5],["ventana",75.5]]' [movil]`. Fluidez: `node ritmo.mjs`. Hoja de fotogramas: `hoja.py SALIDA.jpg COLS ANCHO a-b,k`.

## 3. Defectos que quedan

- **Inodoro, u≈70,5:** la 66, la 67 y la 70 lo enseñan de frente y la 72 y la 75 de lado. Plan: en `0_correcciones.py`, borrar el de esas tres y copiar el de la 72; luego rehacer sus parejas, distancia, margen y ampliación.
- **23→25 (u≈24):** borde izquierdo de la mesa, deshilachado.
- **54→55:** la silla y la mesa se deforman abajo a la izquierda.
- **63→64 (w≈0,7):** esquina superior de la puerta izquierda (px 510–600, 0–110 de 1672×941), alto de la jamba derecha (1075–1140, 0–60), raya en (1560–1640, 400) y línea vertical en x≈1642.
- **59→60:** franja con ruido en la jamba derecha (x 1020–1050) y cantos de las repisas.
- **70→72 (w≈0,35):** trozo de cisterna junto al portarrollos (715–745) y parche a la izquierda del inodoro (540–605, 510–650).
- **41→44 (w≈0,35):** moldura arriba a la derecha, anillas de la cortina dobles y restos del brazo de la silla.

## 4. Pendiente en el código

- `EscenaPelicula.dibujar`: si `pelicula.json` no trae `hueco`, forzar `uRelevo = 0` (con esquinas de tamaño cero el sombreador divide por cero).
- `tools/medios/secuencia.mjs` todavía escribe `secuencia.json` y cita `EscenaSecuencia.ts`, que ya no existe. Tiene que escribir `pelicula.json` (mismos campos: `fotogramas`, `grande`, `movil`). Probar después una secuencia de vídeo.
- `tools/pruebas/probar.mjs` (60 pruebas en cinco grupos: cortes, detalles, escritorio, movil, sereno) puede depender del motor viejo.
- `docs/ARQUITECTURA.md` y `docs/ESCENAS.md` describen el motor viejo. Faltan README, el documento de la película y `docs/RECURSOS_PENDIENTES.md`.
- Limpieza final: `public/media/recorrido` (13 MB) y `public/media/detalles`, sin uso; `tools/reconstruccion` (aún lo usa `2b_segmentos.py`); `tools/.trabajo` (6,5 GB, con la copia del motor viejo en `motor_anterior/`); `__pycache__`, `docs/estado.jpg` y un `.gitignore`.

## Cómo está montado

Vite 8, TypeScript 7, Three.js 0.188 y GSAP 3.15.

- `src/motor/`: `Director.ts` (línea de tiempo; al parar, la cámara se asienta en un fotograma entero), `EscenaPelicula.ts` (dibuja entre dos fotogramas contiguos), `MapasPelicula.ts` y `mapas.worker.ts` (a dónde va cada punto), `EscenaRelieve.ts` (terraza y jardín), `sombreadores/`.
- `src/contenido/`: `recorrido.ts` (escenas, detalles y `descansos`; `PASO` = pantallas de scroll por fotograma), `alojamiento.ts`, `plano.ts`.
- `tools/pelicula/`: etapas en orden.
  - `0_correcciones.py`: pone de acuerdo las fotos que se contradicen. Resultado en `corregidas/`.
  - `1_parejas.py`, `1b_refinar.py`: qué punto de una foto es cuál en otra.
  - `2_profundidad.py`, `2b_segmentos.py`: distancia y siluetas. **No repetir 2b** en 1, 2, 3, 4, 19, 20, 41, 44, 54, 55, 63, 70 y 72: `a_mano.py` usa sus números.
  - `3_camaras.py`: con `--solo 7 8` coloca tomas nuevas sin mover las demás.
  - `4_margen.py`, `5_ampliar.py`: bordes pintados y fotos al doble de tamaño.
  - `6_pelicula.py`, `6b_salida.py`, `7_exportar.py`: ver punto 2.
  - `paso.py` es el cálculo de cada paso; `a_mano.py`, todo lo señalado a mano.

**Al volver a corregir una foto:** borrar `nitida/NN.npy` y rehacer parejas, distancia, margen (`4_margen.py NN`) y ampliación (`5_ampliar.py NN`).

**Lo que más errores dio:** ampliaciones (`finas/`) sin actualizar tras corregir una foto; calcular mientras `3_camaras.py` escribe `camaras.npz`; más de dos procesos en la tarjeta gráfica a la vez.

## Carpetas de trabajo

- **Datos:** `web/tools/.trabajo/pelicula/`. No forma parte de la web y se borra al final.
- **Guiones de ayuda:** `web/tools/.trabajo/guiones/` y `guiones/v78/`, copiados hoy a las 22:52. Llevan escrita la ruta de `$SP`.
- **`$SP`** = `C:/Users/Usuario/AppData/Local/Temp/claude/s/690695727060/scratchpad`. Aquí, y solo aquí, están Python y los modelos de IA (unos 8,7 GB). **Es una carpeta temporal y Windows puede vaciarla.** En ese caso, pedir permiso y volver a descargar:
  - Python 3.12 con `torch==2.11.0+cu128`, `torchvision==0.26.0+cu128`, `numpy`, `scipy`, `pillow` y `opencv-python-headless`.
  - LaMa (https://github.com/Sanster/models/releases/download/add_big_lama/big-lama.pt). Con esto y Python basta para calcular la película.
  - Solo para corregir más fotos: DA3MONO-LARGE, RoMa outdoor, SAM 2.1 base+ y RealESRGAN x2plus. Todos permiten uso comercial.
  - **No usar** MoGe-2, DA3-LARGE, DA3-GIANT, VGGT ni Difix: su licencia no lo permite.
- El servidor de la página usado en el desarrollo iba en el puerto 5199: `npx vite --port 5199 --strictPort`. Los guiones `visita.mjs` y `ritmo.mjs` lo esperan ahí.
- Los `python.exe` de NEXUS, NexusRRHH y NexusCU son de otros proyectos del usuario: no pararlos.

## El informe final debe contar

El nombre supuesto, el contacto pendiente, que no hay vídeo de dron, que las imágenes son de IA, qué tomas se han saltado y por qué (5, 6, 9–16, 18, 21, 24, 26, 28, 29, 31, 34, 36, 38, 42, 43, 47, 48, 52, 53, 56, 57, 61, 62, 65, 68, 69, 71, 73, 74, 76, 77 y 78), qué contradicciones se corrigieron en las fotos y los defectos que queden.
