# Tecnologías del recorrido

Revisado el 30-12-2026. Las versiones son las instaladas en este equipo.

## La página (lo que corre en el navegador)

| Tecnología | Versión | Para qué |
|---|---|---|
| TypeScript | 7.1.2 | Lenguaje de la página |
| Vite | 8.4.6 | Servidor de desarrollo y versión final |
| Three.js | 0.188.0 | Dibujo en la tarjeta gráfica |
| WebGL 2 y sombreadores GLSL | del navegador | Mezcla de fotogramas y relieve de terraza y jardín |
| Web Workers | del navegador | Cálculos en segundo plano (`mapas.worker.ts`, `relieve.worker.ts`) |
| GSAP | 3.15.1 | Animaciones |
| Jost (`@fontsource-variable/jost`) | 6.0.0 | Tipografía, servida desde el propio proyecto |
| HTML y CSS | — | Interfaz, sin framework (ni React, ni Angular, ni Vue) |

Incluye el respeto a la opción de movimiento reducido del sistema (`prefers-reduced-motion`).

## Herramientas del proyecto

| Tecnología | Versión | Para qué |
|---|---|---|
| Node.js | 24.13.0 | Ejecuta Vite y los guiones |
| npm | 11.6.2 | Paquetes |
| sharp | 0.35.6 | Convertir y redimensionar imágenes |
| ffmpeg | no comprobada | Solo para importar un vídeo (`npm run secuencia`) |
| Chrome o Edge sin ventana | el instalado | Pruebas automáticas, por el protocolo de depuración (sin Playwright ni Puppeteer) |

## Procesado de las fotos (solo para preparar la película)

No forma parte de la página: el visitante no necesita nada de esto. Usa la tarjeta gráfica (CUDA).

| Tecnología | Versión | Para qué |
|---|---|---|
| Python | 3.12.10 | Guiones de `tools/pelicula/` |
| PyTorch (CUDA 12.8) | 2.11.0 | Ejecutar los modelos |
| torchvision | 0.26.0 | Apoyo a PyTorch |
| NumPy | 2.5.5 | Cálculo |
| SciPy | 1.18.1 | Cálculo |
| Pillow | 13.0.0 | Imágenes |
| OpenCV (headless) | 5.1.0.95 | Imágenes |

### Modelos de IA

| Modelo | Para qué |
|---|---|
| RoMa outdoor (con DINOv2) | Saber qué punto de una foto es cuál en otra |
| Depth Anything 3 (DA3MONO-LARGE) | Calcular distancias |
| SAM 2.1 base+ | Recortar siluetas de objetos |
| LaMa | Rellenar lo que queda tapado y los bordes |
| Real-ESRGAN x2plus | Ampliar las fotos al doble |

`tools/reconstruccion/` es el método anterior (piezas en 3D). Usa además DA3-BASE y está pendiente de limpieza.

## Importante

- Python y los modelos están en una carpeta temporal fuera del proyecto, que Windows puede vaciar. Ver `ESTADO.md`, «Carpetas de trabajo».
- Las fotos de partida son imágenes generadas con IA.
