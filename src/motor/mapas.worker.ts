/// <reference lib="webworker" />

export interface PeticionPliego {
  n: number;
  url: string;
}
export type RespuestaPliego = { n: number; error: string } | { n: number; imagen: ImageBitmap; valores: Uint8Array<ArrayBuffer> };

/** Abre un pliego de mapas de movimiento: la imagen para la gráfica y sus valores para seguir los puntos de interés. */
self.onmessage = async (ev: MessageEvent<PeticionPliego>) => {
  const { n, url } = ev.data;
  try {
    const r = await fetch(url);
    if (!r.ok || r.headers.get('content-type')?.includes('text/html')) throw new Error(`HTTP ${r.status} en ${url}`);
    const imagen = await createImageBitmap(await r.blob(), { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
    const c = new OffscreenCanvas(imagen.width, imagen.height).getContext('2d', { willReadFrequently: true })!;
    c.drawImage(imagen, 0, 0);
    const { data } = c.getImageData(0, 0, imagen.width, imagen.height);
    const valores = new Uint8Array(imagen.width * imagen.height);
    for (let i = 0; i < valores.length; i++) valores[i] = data[i * 4];
    self.postMessage({ n, imagen, valores } satisfies RespuestaPliego, { transfer: [imagen, valores.buffer] });
  } catch (err) {
    self.postMessage({ n, error: String(err) } satisfies RespuestaPliego);
  }
};
