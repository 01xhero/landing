/** Abre un Chrome (o Edge) sin ventana, con perfil propio y desechable, y lo maneja por su protocolo de depuración. */
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';

export const esperar = (ms) => new Promise((ok) => setTimeout(ok, ms));

function buscar() {
  const { env } = process;
  const sitios = [
    env.CHROME,
    ...[env.PROGRAMFILES, env['PROGRAMFILES(X86)'], env.LOCALAPPDATA].filter(Boolean).flatMap((d) => [`${d}/Google/Chrome/Application/chrome.exe`, `${d}/Microsoft/Edge/Application/msedge.exe`]),
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
  ].filter(Boolean);
  const e = sitios.find((s) => existsSync(s));
  if (!e) throw new Error('No encuentro Chrome ni Edge. Indica dónde está con la variable CHROME.');
  return e;
}

/** El servidor de desarrollo ya abierto en `url` o, si no se indica, uno propio. */
export async function servir(url) {
  if (url) return { url, cerrar: async () => {} };
  const { createServer } = await import('vite');
  const s = await createServer({ server: { port: 5290 }, logLevel: 'error' });
  await s.listen();
  return { url: s.resolvedUrls.local[0], cerrar: () => s.close() };
}

export async function abrirNavegador({ ancho = 1440, alto = 810, movil = false, reducido = false } = {}) {
  const perfil = mkdtempSync(path.join(tmpdir(), 'recorrido-'));
  const proceso = spawn(buscar(), ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${perfil}`, '--no-first-run', '--no-default-browser-check', '--disable-extensions', '--mute-audio', '--enable-gpu', '--ignore-gpu-blocklist', `--window-size=${ancho},${alto}`, 'about:blank'], { stdio: 'ignore' });
  const puerto = path.join(perfil, 'DevToolsActivePort');
  for (let i = 0; i < 200 && !existsSync(puerto); i++) await esperar(100);
  await esperar(200);
  const base = `http://127.0.0.1:${readFileSync(puerto, 'utf8').split('\n')[0].trim()}/json`;
  let pagina;
  for (let i = 0; i < 50 && !pagina; i++) {
    pagina = await fetch(base).then((r) => r.json()).then((l) => l.find((x) => x.type === 'page')).catch(() => undefined);
    if (!pagina) await esperar(100);
  }
  const ws = new WebSocket(pagina.webSocketDebuggerUrl);
  await new Promise((ok, mal) => { ws.onopen = ok; ws.onerror = mal; });

  let n = 0;
  const pendientes = new Map();
  /** Errores y avisos que la página ha dejado en la consola. */
  const consola = [];
  const respuestas = [];
  ws.onmessage = ({ data }) => {
    const m = JSON.parse(data);
    if (m.id) { pendientes.get(m.id)?.(m); pendientes.delete(m.id); return; }
    const p = m.params;
    if (m.method === 'Runtime.exceptionThrown') consola.push(`excepción: ${p.exceptionDetails.exception?.description ?? p.exceptionDetails.text}`);
    if (m.method === 'Runtime.consoleAPICalled' && ['error', 'warning', 'assert'].includes(p.type)) consola.push(`${p.type}: ${p.args.map((a) => a.value ?? a.description).join(' ')}`);
    if (m.method === 'Log.entryAdded' && ['error', 'warning'].includes(p.entry.level)) consola.push(`${p.entry.level}: ${p.entry.text} ${p.entry.url ?? ''}`);
    if (m.method === 'Network.responseReceived') respuestas.push({ url: p.response.url, estado: p.response.status, bytes: 0, id: p.requestId });
    if (m.method === 'Network.loadingFinished') { const r = respuestas.find((x) => x.id === p.requestId); if (r) r.bytes = p.encodedDataLength; }
  };
  const cdp = (method, params = {}) => new Promise((ok) => { const id = ++n; pendientes.set(id, ok); ws.send(JSON.stringify({ id, method, params })); });
  /** Ejecuta código en la página y devuelve su valor. Admite `await`. */
  const js = async (codigo) => {
    const { result } = await cdp('Runtime.evaluate', { expression: `(async()=>{${/\breturn\b/.test(codigo) ? codigo : `return (${codigo})`}})()`, returnByValue: true, awaitPromise: true });
    if (result?.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? result.exceptionDetails.text);
    return result?.result?.value;
  };
  for (const d of ['Runtime', 'Log', 'Page', 'Network']) await cdp(`${d}.enable`);
  await cdp('Emulation.setDeviceMetricsOverride', { width: ancho, height: alto, deviceScaleFactor: movil ? 2 : 1, mobile: movil });
  if (movil) await cdp('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 5 });
  if (reducido) await cdp('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] });

  const raton = (type, x, y, o = {}) => cdp('Input.dispatchMouseEvent', { type, x, y, button: 'none', ...o });
  return {
    cdp, js, consola, respuestas,
    ir: (url) => cdp('Page.navigate', { url }),
    rueda: (dy, x = ancho / 2, y = alto / 2) => raton('mouseWheel', x, y, { deltaX: 0, deltaY: dy }),
    mover: (x, y) => raton('mouseMoved', x, y),
    async pulsar(x, y) {
      if (movil) {
        await cdp('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
        return cdp('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
      }
      await raton('mouseMoved', x, y);
      await raton('mousePressed', x, y, { button: 'left', buttons: 1, clickCount: 1 });
      return raton('mouseReleased', x, y, { button: 'left', clickCount: 1 });
    },
    async arrastrar(desde, hasta, pasos = 14, ms = 16) {
      const en = (i) => [desde[0] + ((hasta[0] - desde[0]) * i) / pasos, desde[1] + ((hasta[1] - desde[1]) * i) / pasos];
      if (movil) await cdp('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: desde[0], y: desde[1] }] });
      else { await raton('mouseMoved', ...desde); await raton('mousePressed', ...desde, { button: 'left', buttons: 1, clickCount: 1 }); }
      for (let i = 1; i <= pasos; i++) {
        const [x, y] = en(i);
        if (movil) await cdp('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y }] });
        else await raton('mouseMoved', x, y, { button: 'left', buttons: 1 });
        await esperar(ms);
      }
      if (movil) await cdp('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
      else await raton('mouseReleased', ...hasta, { button: 'left', clickCount: 1 });
    },
    async tecla(key, codigo = 0) {
      const p = { key, code: key.length === 1 ? `Key${key.toUpperCase()}` : key, windowsVirtualKeyCode: codigo };
      await cdp('Input.dispatchKeyEvent', { type: codigo && key.length > 1 ? 'rawKeyDown' : 'keyDown', ...p, ...(key.length === 1 ? { text: key } : {}) });
      await cdp('Input.dispatchKeyEvent', { type: 'keyUp', ...p });
    },
    async captura(archivo, calidad = 88) {
      const { result } = await cdp('Page.captureScreenshot', { format: 'jpeg', quality: calidad });
      writeFileSync(archivo, Buffer.from(result.data, 'base64'));
    },
    async cerrar() {
      await Promise.race([cdp('Browser.close'), esperar(1500)]).catch(() => {});
      await esperar(400);
      if (proceso.exitCode === null) proceso.kill();
      await esperar(300);
      try { rmSync(perfil, { recursive: true, force: true }); } catch { /* Chrome aún lo tiene abierto: lo borrará el sistema. */ }
    },
  };
}
