/**
 * Prepara las fotos reales que se abren en los puntos de interés: las endereza, las
 * reduce, borra sus metadatos (incluida la ubicación) y las guarda en WebP.
 *
 *   npm run fotos                     todas las de fotos.json
 *   npm run fotos -- cama ducha       solo esas
 *
 * fotos.json relaciona el nombre que usa la página con el archivo original.
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

const aqui = path.dirname(fileURLToPath(import.meta.url));
const web = path.resolve(aqui, '../..');
const { origen, fotos } = JSON.parse(await readFile(path.join(aqui, 'fotos.json'), 'utf8'));
const salida = path.join(web, 'public/media/fotos');
await mkdir(salida, { recursive: true });

const pedidas = process.argv.slice(2);
const medidas = {};
for (const [nombre, archivo] of Object.entries(fotos)) {
  const destino = path.join(salida, `${nombre}.webp`);
  if (!pedidas.length || pedidas.includes(nombre)) {
    const { size } = await sharp(path.resolve(web, origen, archivo)).rotate().resize({ width: 1500, height: 1500, fit: 'inside', withoutEnlargement: true }).webp({ quality: 80, effort: 6 }).toFile(destino);
    console.log(`${nombre}.webp  ${Math.round(size / 1024)} KB  ← ${archivo}`);
  }
  const { width, height } = await sharp(destino).metadata();
  medidas[nombre] = [width, height];
}
// La página reserva el hueco de cada foto antes de que llegue.
await writeFile(path.join(web, 'src/contenido/fotos.json'), `${JSON.stringify(medidas, null, 2)}\n`);
