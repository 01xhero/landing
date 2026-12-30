/**
 * Hace la imagen que se ve al compartir el enlace, con una vista del propio recorrido.
 *
 *   npm run portada                       la entrada, con el nombre colgado en la terraza
 *   npm run portada -- cocina 3           otra escena y otro punto de su tramo
 *   npm run portada -- --url=http://...   con un servidor de desarrollo ya abierto
 *
 * Escribe public/media/portada.jpg (1200 x 630). Hay que repetirla si cambian el nombre o las tomas.
 */
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { abrirNavegador, esperar, servir } from '../pruebas/navegador.mjs';

const args = process.argv.slice(2);
const [escena = 'terraza', punto = '-1'] = args.filter((a) => !a.startsWith('--'));
const destino = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../public/media/portada.jpg');
const servidor = await servir(args.find((a) => a.startsWith('--url='))?.slice(6));
const b = await abrirNavegador({ ancho: 1200, alto: 630 });
let bien = false;
try {
  await b.ir(servidor.url);
  for (let i = 0; i < 400 && !(await b.js('!!window.recorrido').catch(() => false)); i++) await esperar(50);
  bien = await b.js(`const d = recorrido.director; if (!recorrido.ESCENAS.some((s) => s.id === '${escena}')) return false;
    document.head.append(Object.assign(document.createElement('style'), { textContent: '.interfaz, .barra, .cursor { display: none !important }' }));
    d.aparecer(d.lugar('${escena}', ${Number(punto)})); await new Promise((ok) => setTimeout(ok, 2500)); return true`);
  if (bien) await b.captura(destino, 86);
} finally {
  await b.cerrar();
  await servidor.cerrar();
}
console.log(bien ? 'Listo: public/media/portada.jpg' : `No hay ninguna escena «${escena}».`);
process.exit(bien ? 0 : 1);
