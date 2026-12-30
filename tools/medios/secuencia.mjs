/**
 * Convierte un vídeo en una secuencia de imágenes que avanza y retrocede con el scroll.
 *
 *   npm run secuencia -- "../videos/dron.mp4" dron
 *   npm run secuencia -- "../videos/dron.mp4" dron --desde=2.5 --hasta=14 --fotogramas=240
 *
 * Escribe public/media/secuencias/<nombre>/ con dos tamaños (grande/ y movil/) y
 * secuencia.json, que es lo que lee src/motor/EscenaSecuencia.ts.
 *
 *   --desde, --hasta   trozo del vídeo, en segundos
 *   --fotogramas       cuántas imágenes; por defecto 20 por segundo, entre 48 y 360
 *   --ancho            ancho máximo de la versión grande (1920); la de teléfono lleva la mitad
 *   --calidad          de 1 a 100 (72)
 *   --ffmpeg           ruta del programa, si no está en el PATH
 */
import { spawn, spawnSync } from 'node:child_process';
import { access, cp, mkdir, readdir, rm, writeFile } from 'node:fs/promises';
import { availableParallelism } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import sharp from 'sharp';

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const sueltos = process.argv.slice(2).filter((a) => !a.startsWith('--'));
const opciones = Object.fromEntries(process.argv.slice(2).filter((a) => a.startsWith('--')).map((a) => a.slice(2).split(/=(.*)/s).slice(0, 2)));
const [video, nombre] = sueltos;

const terminar = (texto) => {
  console.error(texto);
  process.exit(1);
};
const cifra = (clave, defecto, minimo, maximo) => {
  if (opciones[clave] === undefined) return defecto;
  const v = Number(opciones[clave]);
  if (!Number.isFinite(v) || v < minimo || v > maximo) terminar(`--${clave} debe ser un número entre ${minimo} y ${maximo}.`);
  return v;
};

if (!video || !nombre) terminar('Uso: npm run secuencia -- <vídeo> <nombre> [--desde=s] [--hasta=s] [--fotogramas=n] [--ancho=px] [--calidad=1-100]');
if (!/^[a-z0-9-]+$/.test(nombre)) terminar('El nombre solo puede llevar minúsculas, números y guiones: será el de la carpeta.');
await access(video).catch(() => terminar(`No existe el vídeo: ${path.resolve(video)}`));

function buscarFfmpeg() {
  for (const c of [opciones.ffmpeg, process.env.FFMPEG, 'ffmpeg']) if (c && spawnSync(c, ['-version']).status === 0) return c;
  // El paquete imageio-ffmpeg de Python trae el suyo.
  for (const py of ['python', 'python3', 'py']) {
    const r = spawnSync(py, ['-c', 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())'], { encoding: 'utf8' });
    if (r.status === 0 && r.stdout.trim()) return r.stdout.trim();
  }
  return terminar('No encuentro ffmpeg. Instálalo (https://ffmpeg.org) o indica dónde está con --ffmpeg=ruta.');
}
const ffmpeg = buscarFfmpeg();

// ── Qué vídeo es ───────────────────────────────────────────────────────────────

const ficha = spawnSync(ffmpeg, ['-hide_banner', '-i', video], { encoding: 'utf8' }).stderr;
const pista = ficha.split('\n').find((l) => /Stream #.*Video:/.test(l));
const tiempo = /Duration: (\d+):(\d+):([\d.]+)/.exec(ficha);
if (!pista || !tiempo) terminar(`ffmpeg no reconoce un vídeo en ${video}.\n${ficha.trim().split('\n').at(-1)}`);
const total = Number(tiempo[1]) * 3600 + Number(tiempo[2]) * 60 + Number(tiempo[3]);
const origen = Number(/([\d.]+) fps/.exec(pista)?.[1] ?? 30);
const alto = Number(/, \d{2,5}x(\d{2,5})/.exec(pista)?.[1] ?? 0);

const desde = cifra('desde', 0, 0, total);
const hasta = Math.min(total, cifra('hasta', total, 0, 1e6));
const dura = hasta - desde;
if (dura <= 2 / origen) terminar(`El trozo pedido no tiene imágenes: el vídeo dura ${total.toFixed(1)} s.`);
const hay = Math.floor(dura * origen + 0.01);
const pide = Math.round(cifra('fotogramas', Math.min(hay, Math.max(48, Math.min(360, dura * 20))), 2, 2000));
const n = Math.min(hay, pide);
if (pide > hay) console.log(`Ese trozo solo tiene ${hay} imágenes: se usan todas.`);
const calidad = cifra('calidad', 72, 1, 100);

const filtros = [
  // El primero y el último son los extremos del trozo: por ahí se une con las demás escenas.
  // Cada imagen es la última del vídeo hasta su momento; una pizca más lento, para que el redondeo no pierda la final.
  `fps=fps=${(((n - 1) / (dura - 1 / origen)) * 0.99999).toFixed(6)}:start_time=0:round=up`, 'tpad=stop_mode=clone:stop_duration=2',
  // Vídeo HDR de teléfono o dron: sin esto sale lavado.
  ...(/arib-std-b67|smpte2084/.test(pista) ? ['zscale=t=linear:npl=203', 'format=gbrpf32le', 'zscale=p=bt709', 'tonemap=tonemap=mobius:desat=0', 'zscale=t=bt709:m=bt709:r=tv', 'format=yuv420p'] : []),
  // Alta definición sin etiquetar: ffmpeg supondría los colores de la televisión antigua.
  `scale='trunc(iw*sar/2)*2':ih${alto >= 720 && !/bt709|bt2020|bt470|smpte170m|gbr|rgb/.test(pista) ? ':in_color_matrix=bt709' : ''}`, 'setsar=1',
  `scale='min(${Math.round(cifra('ancho', 1920, 320, 3840))},iw)':-2:flags=lanczos`,
].join(',');
const trozo = ['-ss', String(desde), '-t', String(dura), '-i', video, '-an', '-sn', '-vf', filtros];

const muestra = spawnSync(ffmpeg, ['-v', 'error', ...trozo, '-frames:v', '1', '-f', 'image2pipe', '-c:v', 'png', 'pipe:1'], { maxBuffer: 1 << 28 });
if (muestra.status !== 0 || !muestra.stdout.length) terminar(`ffmpeg no ha podido leer el vídeo.\n${muestra.stderr}`);
const { width: ancho, height } = await sharp(muestra.stdout).metadata();
const versiones = { grande: [ancho, height], movil: [Math.round(ancho / 2), Math.round(height / 2)] };
console.log(`${path.basename(video)}: de ${desde.toFixed(1)} a ${hasta.toFixed(1)} s, ${n} imágenes de ${ancho}x${height}`);

// ── De vídeo a imágenes ────────────────────────────────────────────────────────

const destino = path.join(web, 'public/media/secuencias', nombre);
// Se prepara aparte y se copia al terminar: si algo falla, la secuencia anterior sigue como estaba.
const nueva = path.join(web, 'node_modules/.cache/secuencias', nombre);
await rm(nueva, { recursive: true, force: true });
for (const v of Object.keys(versiones)) await mkdir(path.join(nueva, v), { recursive: true });

const peso = { grande: 0, movil: 0 };
async function guardar(datos, k) {
  const base = sharp(datos, { raw: { width: ancho, height, channels: 3 } });
  await Promise.all(Object.entries(versiones).map(async ([v, [w, h]]) => {
    const { size } = await base.clone().resize(w, h).webp({ quality: calidad, effort: 4, smartSubsample: true }).toFile(path.join(nueva, v, `${String(k + 1).padStart(4, '0')}.webp`));
    peso[v] += size;
  }));
}

const proceso = spawn(ffmpeg, ['-v', 'error', ...trozo, '-frames:v', String(n), '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'], { stdio: ['ignore', 'pipe', 'inherit'] });
const acaba = new Promise((ok) => proceso.on('close', ok));
const enCurso = new Set();
const bytes = ancho * height * 3;
let cuadro = Buffer.allocUnsafe(bytes);
let lleno = 0;
let hechas = 0;
for await (let parte of proceso.stdout) {
  while (parte.length) {
    const cabe = Math.min(parte.length, bytes - lleno);
    parte.copy(cuadro, lleno, 0, cabe);
    lleno += cabe;
    parte = parte.subarray(cabe);
    if (lleno < bytes) continue;
    const tarea = guardar(cuadro, hechas++).finally(() => enCurso.delete(tarea));
    enCurso.add(tarea);
    if (hechas % 30 === 0) console.log(`  ${hechas} de ${n}`);
    // Si comprimir va más lento que leer, el vídeo espera.
    if (enCurso.size >= availableParallelism()) await Promise.race(enCurso);
    cuadro = Buffer.allocUnsafe(bytes);
    lleno = 0;
  }
}
await Promise.all(enCurso);
if ((await acaba) !== 0 || hechas !== n) {
  await rm(nueva, { recursive: true, force: true });
  terminar(`Solo se han podido sacar ${hechas} de ${n} imágenes. La secuencia anterior, si la había, sigue como estaba.`);
}
await writeFile(path.join(nueva, 'secuencia.json'), `${JSON.stringify({ fotogramas: n, ...versiones })}\n`);
// Archivo a archivo: con la web abierta, Windows no deja sustituir la carpeta entera.
await cp(nueva, destino, { recursive: true });
for (const v of Object.keys(versiones)) for (const f of await readdir(path.join(destino, v))) if (Number.parseInt(f, 10) > n) await rm(path.join(destino, v, f));
await rm(nueva, { recursive: true, force: true });

const mb = (b) => `${(b / 1e6).toFixed(1)} MB`;
console.log(`Listo: public/media/secuencias/${nombre}/  (${mb(peso.grande)} en escritorio, ${mb(peso.movil)} en teléfono)`);
if (peso.movil > 12e6) console.log('Pesa mucho para un teléfono: prueba con menos --fotogramas o menos --calidad.');
console.log(`Para usarla: { tipo: 'secuencia', carpeta: 'media/secuencias/${nombre}' } en RECURSOS. Está explicado en docs/ESCENAS.md.`);
