import { readFileSync } from 'node:fs';
import type { Plugin } from 'vite';
import { ALOJAMIENTO } from '../../src/contenido/alojamiento.ts';
import { ESCENAS, RECURSOS } from '../../src/contenido/recorrido.ts';
import type { DatosPelicula } from '../../src/motor/tipos.ts';

const limpio = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');

/** Imagen que representa a una escena cuando no hay recorrido. */
function imagen(s: (typeof ESCENAS)[number]): string {
  const r = RECURSOS[s.recurso];
  if (r.tipo === 'relieve') return `${r.carpeta}/color_m.webp`;
  // El fotograma más cercano al momento en que se llega a la escena.
  const { toma, fotogramas } = JSON.parse(readFileSync(new URL(`../../public/${r.carpeta}/pelicula.json`, import.meta.url), 'utf8')) as DatosPelicula;
  const u = s.llegada ?? s.tramo[0];
  const k = toma ? toma.reduce((a, t, i) => (Math.abs(t - u) < Math.abs(toma[a] - u) ? i : a), 0) : Math.round(u * (fotogramas - 1));
  return `${r.carpeta}/movil/${String(k + 1).padStart(4, '0')}.webp`;
}

/**
 * Escribe en el HTML lo que dice src/contenido: el título, la descripción y una sección
 * por escena. Las secciones dan al scroll su recorrido, son las direcciones (#cocina) y
 * lo que leen los buscadores, los lectores de pantalla y los equipos sin 3D.
 */
export function contenido(): Plugin {
  return {
    name: 'contenido',
    transformIndexHtml: {
      order: 'pre',
      handler(html) {
        const secciones = ESCENAS.map((s) => {
          const textos = s.textos.map((t) => t.cuerpo).filter(Boolean).map((t) => `<p>${limpio(t!)}</p>`).join('');
          return `<section id="${s.id}"${s.menu ? ` data-menu="${limpio(s.nombre)}"` : ''}>
        <div class="resumen"><h2>${limpio(s.nombre)}</h2><p>${limpio(s.descripcion)}</p>${textos}</div>${s.menu ? `
        <noscript><img src="${imagen(s)}" alt="" loading="lazy" /></noscript><template data-imagen="${imagen(s)}"></template>` : ''}
      </section>`;
        }).join('\n      ');
        const titulo = `${ALOJAMIENTO.nombre}: recorrido por la casa`;
        const sitio: string = ALOJAMIENTO.sitio;
        return html
          .replace('</head>', `  <title>${limpio(titulo)}</title>
    <meta name="description" content="${limpio(ALOJAMIENTO.resumen)}" />
    <meta property="og:type" content="website" />
    <meta property="og:title" content="${limpio(titulo)}" />
    <meta property="og:description" content="${limpio(ALOJAMIENTO.resumen)}" />
    <meta property="og:image" content="${sitio ? `${sitio.replace(/\/+$/, '')}/` : './'}media/portada.jpg" />
  </head>`)
          .replace('<main id="camino"></main>', `<main id="camino">
      <h1 class="oculto">${limpio(ALOJAMIENTO.nombre)}</h1>
      ${secciones}
    </main>`);
      },
    },
  };
}
