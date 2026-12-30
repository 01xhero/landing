import * as THREE from 'three';

/** Descarga un archivo informando de cuánto lleva, de 0 a 1. */
export async function descargar(url: string, signal?: AbortSignal, avance?: (f: number) => void): Promise<Blob> {
  const r = await fetch(url, { signal });
  if (!r.ok) throw new Error(`HTTP ${r.status} en ${url}`);
  // Vite devuelve la página de inicio cuando un archivo no existe: también es un fallo.
  if (r.headers.get('content-type')?.includes('text/html')) throw new Error(`No existe ${url}`);
  const total = Number(r.headers.get('content-length')) || 0;
  if (!r.body || !total || !avance) {
    const b = await r.blob();
    avance?.(1);
    return b;
  }
  const partes: Uint8Array<ArrayBuffer>[] = [];
  const lector = r.body.getReader();
  for (let llevo = 0; ; ) {
    const { done, value } = await lector.read();
    if (done) break;
    partes.push(value as Uint8Array<ArrayBuffer>);
    llevo += value.length;
    avance(Math.min(1, llevo / total));
  }
  return new Blob(partes, { type: r.headers.get('content-type') ?? '' });
}

/** Imagen ya decodificada fuera del hilo principal. A la gráfica la pasa Subidas. */
export async function imagen(url: string, renderer: THREE.WebGLRenderer, signal?: AbortSignal, avance?: (f: number) => void): Promise<THREE.Texture> {
  const bmp = await createImageBitmap(await descargar(url, signal, avance), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
  const t = new THREE.Texture(bmp);
  t.colorSpace = THREE.NoColorSpace;
  t.flipY = false;
  t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.magFilter = THREE.LinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
  t.needsUpdate = true;
  return t;
}

export async function json<T>(url: string): Promise<T> {
  return JSON.parse(await (await descargar(url)).text()) as T;
}
