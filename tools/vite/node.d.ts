/** Lo único de Node que usa contenido.ts: así no hace falta instalar todos sus tipos. */
declare module 'node:fs' {
  export function readFileSync(ruta: URL, codificacion: 'utf8'): string;
}
