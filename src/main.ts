import '@fontsource-variable/jost';
import './estilos/base.css';
import './estilos/interfaz.css';
import './estilos/hojas.css';
import { RECURSOS } from './contenido/recorrido';

/** El recorrido necesita WebGL 2 y descompresión en el navegador: lo tienen todos desde 2023. */
function puede(): boolean {
  if (typeof DecompressionStream === 'undefined' || typeof createImageBitmap === 'undefined') return false;
  try {
    const gl = document.createElement('canvas').getContext('webgl2', { failIfMajorPerformanceCaveat: true });
    gl?.getExtension('WEBGL_lose_context')?.loseContext();
    return !!gl;
  } catch {
    return false;
  }
}

if (puede() && !new URLSearchParams(location.search).has('fotos')) {
  document.documentElement.classList.add('con-recorrido');
  // La ficha de la película hace falta lo primero: se pide mientras llega el resto del programa.
  for (const r of Object.values(RECURSOS)) {
    if (r.tipo === 'pelicula') document.head.append(Object.assign(document.createElement('link'), { rel: 'preload', as: 'fetch', crossOrigin: 'anonymous', href: `${r.carpeta}/pelicula.json` }));
  }
  const { iniciar } = await import('./aplicacion');
  await iniciar();
} else {
  // Sin recorrido, la página es una visita en fotografías: el contenido ya está en el HTML.
  document.documentElement.classList.add('sin-recorrido');
  const { visitaEnFotos } = await import('./interfaz/visitaEnFotos');
  visitaEnFotos();
}

export {};
