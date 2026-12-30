/// <reference lib="webworker" />

export interface PeticionRelieve {
  url: string;
  ancho: number;
  alto: number;
  /** 1/z del punto más cercano; los datos vienen divididos por él. */
  cercania: number;
}
export type RespuestaRelieve = { error: string } | { datos: Uint16Array<ArrayBuffer> };

const f32 = new Float32Array(1);
const u32 = new Uint32Array(f32.buffer);
/** Número de 16 bits con coma, que la GPU sabe leer. Solo valores positivos y pequeños. */
function medio(v: number): number {
  f32[0] = v;
  const x = u32[0];
  const e = ((x >> 23) & 255) - 112;
  return e <= 0 ? 0 : (e << 10) | ((x >> 13) & 1023);
}

/** Deshace las diferencias por fila que escribe tools/medios/relieve.py. */
self.onmessage = async (ev: MessageEvent<PeticionRelieve>) => {
  const { url, ancho, alto, cercania } = ev.data;
  try {
    const r = await fetch(url);
    if (!r.ok || !r.body) throw new Error(`HTTP ${r.status} en ${url}`);
    const b = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer());
    const n = ancho * alto;
    if (b.length !== n * 4) throw new Error(`Archivo incompleto: ${url}`);
    const datos = new Uint16Array(n * 2);
    for (let capa = 0; capa < 2; capa++) {
      const o = capa * n * 2;
      for (let y = 0; y < alto; y++) {
        for (let x = 0, v = 0; x < ancho; x++) {
          const i = y * ancho + x;
          v = (v + (b[o + i] | (b[o + n + i] << 8))) & 65535;
          // En el fondo, 0 quiere decir «igual que la foto».
          datos[i * 2 + capa] = capa && !v ? datos[i * 2] : medio((v / 4095) * cercania);
        }
      }
    }
    self.postMessage({ datos } satisfies RespuestaRelieve, { transfer: [datos.buffer] });
  } catch (err) {
    self.postMessage({ error: String(err) } satisfies RespuestaRelieve);
  }
};
