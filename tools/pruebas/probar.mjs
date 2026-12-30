/**
 * Recorre la página como lo haría una persona y comprueba que todo responde.
 *
 *   npm run probar                       todo
 *   npm run probar -- escritorio         solo un grupo: escritorio, detalles, movil, sereno, cortes
 *   npm run probar -- --url=http://...   contra un servidor ya abierto (tiene que ser el de desarrollo)
 */
import { abrirNavegador, esperar, servir } from './navegador.mjs';

const args = process.argv.slice(2);
const pedidos = args.filter((a) => !a.startsWith('--'));
const servidor = await servir(args.find((a) => a.startsWith('--url='))?.slice(6));
const { url } = servidor;

const fallos = [];
let bien = 0;
const comprobar = (grupo, que, si, detalle = '') => {
  if (si) bien++; else fallos.push(que);
  console.log(`${si ? '  bien ' : '  MAL  '} ${grupo.padEnd(11)} ${que}${detalle === '' ? '' : `  (${detalle})`}`);
};

const E = 'recorrido.director.estado';
const redondo = (x, n = 2) => (typeof x === 'number' ? Number(x.toFixed(n)) : x);

async function entrar(b, direccion = url) {
  const t = Date.now();
  await b.ir(direccion);
  let cifras = 0;
  for (let i = 0; i < 400; i++) {
    const [listo, cifra] = await b.js("return [!!window.recorrido, document.querySelector('.puerta__cifra')?.textContent ?? '']").catch(() => [false, '']);
    if (cifra && cifra !== '0 %') cifras++;
    if (listo) return { ms: Date.now() - t, cifras };
    await esperar(50);
  }
  throw new Error('El recorrido no ha arrancado en 20 s');
}
/** Aparece en un punto y espera a que esté dibujado. */
const situar = (b, id, u) => b.js(`const d=recorrido.director; d.aparecer(d.lugar('${id}'${u === undefined ? '' : `,${u}`})); for(let i=0;i<150;i++){ await new Promise(r=>setTimeout(r,40)); if(d.render(recorrido.ESCENAS[d.estado.escena].recurso).lista(d.estado.u)) break; } return true`);
const hasta = async (b, condicion, ms = 9000) => {
  for (const t = Date.now(); Date.now() - t < ms;) { if (await b.js(condicion).catch(() => false)) return true; await esperar(60); }
  return false;
};
/** Apunta la posición en cada fotograma mientras se hace algo. */
const grabar = (b) => b.js(`window.__g=[]; if(!window.__o){window.__o=true; recorrido.director.alFotograma((e,dt)=>window.__g?.push([e.s,dt,e.escena,e.u]))} return true`);
const grabado = (b) => b.js('const g=window.__g; window.__g=null; return g');
const pagina = (b, id) => b.js(`!!document.querySelector('${id}')?.open`);
const enPantalla = (b, sel) => b.js(`const r=document.querySelector('${sel}').getBoundingClientRect(); return [r.x+r.width/2, r.y+r.height/2]`);
const limpia = (b) => b.consola.filter((l) => !/\[vite\]|favicon|GPU stall|GroupMarkerNotSet/i.test(l));

const grupos = {
  async escritorio(g) {
    const b = await abrirNavegador();
    try {
      const { ms, cifras } = await entrar(b);
      comprobar(g, 'arranca y la puerta de carga enseña el avance', cifras > 0, `${(ms / 1000).toFixed(1)} s hasta poder entrar`);
      comprobar(g, 'invita a empezar', await hasta(b, "document.querySelector('.invitacion--visible')!==null", 3000));

      // Hacia delante, con la rueda, hasta el final.
      await grabar(b);
      for (const t = Date.now(); Date.now() - t < 30000;) { await b.rueda(260); await esperar(45); if (await b.js(`${E}.s >= ${E}.total - 0.02`)) break; }
      let r = await grabado(b);
      const total = await b.js(`${E}.total`);
      let escenas = [...new Set(r.map((x) => x[2]))];
      const mayor = (l) => l.slice(1).reduce((m, x, i) => Math.max(m, Math.abs(x[0] - l[i][0])), 0);
      comprobar(g, 'adelante: llega al final pasando por todas las escenas en orden', r.at(-1)[0] >= total - 0.1 && escenas.every((x, i) => x === i) && escenas.length === await b.js('recorrido.ESCENAS.length'), `${escenas.length} escenas, ${redondo(total)} pantallas`);
      comprobar(g, 'adelante: nunca retrocede', r.slice(1).every((x, i) => x[0] >= r[i][0] - 0.004));
      const dts = r.map((x) => x[1]).filter((d) => d > 0).sort((a, c) => a - c);
      const media = dts.reduce((a, c) => a + c, 0) / dts.length;
      comprobar(g, 'adelante: fluido', 1 / media > 45, `${Math.round(1 / media)} fotogramas por segundo; el 1 % peor, ${Math.round(1 / dts[Math.floor(dts.length * 0.99)])}`);
      comprobar(g, 'el cierre aparece al final', await hasta(b, "document.querySelector('.cierre--abierto')!==null", 3000));

      // Hacia atrás, hasta el principio.
      await grabar(b);
      for (const t = Date.now(); Date.now() - t < 30000;) { await b.rueda(-260); await esperar(45); if (await b.js(`${E}.s <= 0.02`)) break; }
      r = await grabado(b);
      escenas = [...new Set(r.map((x) => x[2]))];
      comprobar(g, 'atrás: vuelve al principio por el mismo camino', r.at(-1)[0] < 0.1 && escenas.every((x, i) => i === 0 || x === escenas[i - 1] - 1), `${escenas.length} escenas`);
      comprobar(g, 'atrás: el cierre se retira', await hasta(b, "document.querySelector('.cierre').hidden", 2000));

      // Cambios bruscos de sentido.
      await situar(b, 'cocina');
      await grabar(b);
      for (let i = 0; i < 26; i++) { await b.rueda(i % 2 ? -900 : 900); await esperar(70); }
      await esperar(700);
      r = await grabado(b);
      const paso = r.slice(1).reduce((m, x, i) => Math.max(m, Math.abs(x[0] - r[i][0]) / Math.max(x[1], 0.012)), 0);
      comprobar(g, 'cambios bruscos de sentido: sin saltos', mayor(r) < 0.35, `lo más rápido, ${redondo(paso, 1)} pantallas por segundo`);

      // Al soltar a mitad de un paso, la cámara lo termina.
      await b.js("const d=recorrido.director; d.scroll.saltar(d.lugar('cocina',3.6)); return true");
      await esperar(3200);
      const u = await b.js(`${E}.u`);
      comprobar(g, 'al detenerse a mitad de un paso, lo termina despacio', Math.abs(u - Math.round(u)) < 0.04, `toma ${redondo(u + 1)}`);

      // Un salto lejano pasa por la puerta.
      await b.js('scrollTo({top:document.documentElement.scrollHeight,behavior:"instant"}); return true');
      comprobar(g, 'saltar lejos cierra y abre la puerta', await hasta(b, "!document.querySelector('.puerta').hidden", 1500) && await hasta(b, "document.querySelector('.puerta').hidden", 8000));
      comprobar(g, 'consola limpia', limpia(b).length === 0, limpia(b).slice(0, 3).join(' | ').slice(0, 300));
      const pedido = b.respuestas.filter((x) => /media\//.test(x.url));
      comprobar(g, 'ningún recurso falta', pedido.every((x) => x.estado < 400), `${pedido.length} archivos, ${(pedido.reduce((a, x) => a + x.bytes, 0) / 1048576).toFixed(1)} MB en todo el recorrido`);
    } finally { await b.cerrar(); }
  },

  async detalles(g) {
    const b = await abrirNavegador();
    try {
      await entrar(b);
      await esperar(2200);
      // Mirar con el ratón y arrastrando.
      await situar(b, 'cocina');
      await esperar(500);
      await b.mover(720, 400);
      await esperar(600);
      const r0 = await b.js(`${E}.rumbo`);
      await b.arrastrar([900, 380], [560, 380]);
      await esperar(500);
      const [r1, m, l] = await b.js(`return [${E}.rumbo, ${E}.mirada, ${E}.limites]`);
      comprobar(g, 'arrastrar gira la vista', Math.abs(r1 - r0) > 0.08, `${Math.round(((r1 - r0) * 180) / Math.PI)}°`);
      for (let i = 0; i < 6; i++) await b.arrastrar([1300, 380], [100, 380], 6);
      await esperar(700);
      const [m2, l2] = await b.js(`return [${E}.mirada, ${E}.limites]`);
      comprobar(g, 'el giro tiene tope: no se ve más allá de la foto', m2 >= l2[0] - 0.01 && m2 <= l2[1] + 0.01 && Math.abs(m2) > Math.abs(m) - 0.01, `${Math.round((m2 * 180) / Math.PI)}° de ${l2.map((x) => Math.round((x * 180) / Math.PI)).join(' a ')}`);
      await situar(b, 'cocina');
      await esperar(500);
      const k0 = await b.js(`${E}.mirada`);
      for (let i = 0; i < 3; i++) await b.tecla('ArrowRight', 39);
      await esperar(500);
      comprobar(g, 'las flechas giran la vista', Math.abs((await b.js(`${E}.mirada`)) - k0) > 0.1);
      await b.mover(1300, 700);
      comprobar(g, 'el cursor acompaña', await b.js("document.querySelector('.cursor').dataset.modo") !== 'fuera');

      // Cada punto de información se abre, enseña su foto y acerca la cámara.
      const puntos = await b.js("return recorrido.ESCENAS.flatMap(s=>s.puntos.map(p=>({escena:s.id,id:p.id,tipo:p.tipo,titulo:p.titulo,toma:p.ancla.toma,hacia:p.hacia})))");
      for (const p of puntos.filter((x) => x.tipo === 'ficha')) {
        await situar(b, p.escena, p.toma - 1);
        const visto = await hasta(b, `[...document.querySelectorAll('.punto--visible')].some(e=>e.textContent==='${p.titulo}')`, 2500);
        if (!visto) { comprobar(g, `punto «${p.titulo}»`, false, 'no se ve'); continue; }
        await esperar(450);
        const [x, y] = await b.js(`const e=[...document.querySelectorAll('.punto--visible')].find(e=>e.textContent==='${p.titulo}'); const r=e.querySelector('.punto__signo').getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]`);
        await b.pulsar(x, y);
        const abre = await hasta(b, "document.querySelector('.ficha').open && [...document.querySelectorAll('.ficha img')].slice(0,1).every(i=>i.complete&&i.naturalWidth>0)", 2500);
        const acerca = await hasta(b, `${E}.foco > 0.98`, 2500);
        await b.tecla('Escape', 27);
        const cierra = await hasta(b, `!document.querySelector('.ficha').open && ${E}.foco < 0.02`, 3000);
        comprobar(g, `punto «${p.titulo}»: abre su foto, acerca la cámara y vuelve`, abre && acerca && cierra, [abre, acerca, cierra].every(Boolean) ? '' : `abre ${abre}, acerca ${acerca}, vuelve ${cierra}`);
      }
      for (const p of puntos.filter((x) => x.tipo === 'paso')) {
        await situar(b, p.escena, p.toma - 1);
        await hasta(b, `[...document.querySelectorAll('.punto--visible')].some(e=>e.textContent==='${p.titulo}')`, 2500);
        await esperar(450);
        const lugar = await b.js(`const e=[...document.querySelectorAll('.punto--visible')].find(e=>e.textContent==='${p.titulo}'); if(!e) return null; const r=e.querySelector('.punto__signo').getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]`);
        if (!lugar) { comprobar(g, `puerta «${p.titulo}»`, false, 'no se ve'); continue; }
        await b.pulsar(...lugar);
        const llega = await hasta(b, `recorrido.ESCENAS[${E}.escena].id==='${p.hacia}' || (Math.abs(${E}.s-recorrido.director.lugar('${p.hacia}'))<0.05)`, 9000);
        comprobar(g, `puerta «${p.titulo}»: la cámara anda hasta ${p.hacia}`, llega);
        await hasta(b, "document.querySelector('.puerta').hidden", 4000);
      }

      // Menú, plano y reserva.
      await situar(b, 'cocina');
      await b.tecla('m', 77);
      comprobar(g, 'la tecla M abre el menú', await hasta(b, "document.querySelector('.menu').open", 1500));
      await esperar(1100);
      const [fx, fy] = await b.js("const e=[...document.querySelectorAll('.menu__fila')].find(e=>/Baño/.test(e.textContent)); const r=e.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]");
      await b.pulsar(fx, fy);
      comprobar(g, 'elegir «Baño» lleva al baño', await hasta(b, `recorrido.ESCENAS[${E}.escena].id==='bano' && !document.querySelector('.menu').open && document.querySelector('.puerta').hidden`, 9000));
      await esperar(1200);
      const [px, py] = await b.js("const r=document.querySelector('.mapa .plano__zona').getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]");
      await b.pulsar(px, py);
      comprobar(g, 'el plano pequeño lleva al espacio elegido', await hasta(b, `['terraza','cocina'].includes(recorrido.ESCENAS[${E}.escena].id) && document.querySelector('.puerta').hidden`, 9000));

      await b.pulsar(...await b.js("const e=[...document.querySelectorAll('.barra button')].find(e=>e.textContent==='Reservar'); const r=e.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]"));
      comprobar(g, '«Reservar» abre el formulario', await hasta(b, "document.querySelector('.reserva').open", 1500));
      await esperar(1000);
      comprobar(g, 'el formulario pide lo que falta', await b.js("return !document.querySelector('.reserva form').checkValidity()"));
      const texto = await b.js(`const f=document.querySelector('.reserva form'); const d=(n)=>{const x=new Date(Date.now()+n*864e5);return x.toISOString().slice(0,10)}; const pon=(n,v)=>{f.elements[n].value=v;f.elements[n].dispatchEvent(new Event('change',{bubbles:true}))}; pon('llegada',d(20)); pon('salida',d(23)); pon('nombre','Ana Prueba'); let m=''; Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{m=t}},configurable:true}); window.open=(u)=>{m=decodeURIComponent(u);return null}; const valido=f.checkValidity(); f.requestSubmit(); await new Promise(r=>setTimeout(r,200)); return [valido,m,document.querySelector('.reserva__aviso').textContent]`);
      comprobar(g, 'la solicitud se prepara con las fechas', texto[0] && /3 noches, 2 personas/.test(texto[1]) && texto[2].length > 0, texto[1].replace(/\n/g, ' '));
      await b.tecla('Escape', 27);
      comprobar(g, 'Escape cierra la hoja', await hasta(b, "!document.querySelector('.reserva').open", 2000));

      // Final y vuelta.
      await b.js('const d=recorrido.director; d.scroll.saltar(d.estado.total); return true');
      await hasta(b, "document.querySelector('.cierre--abierto')!==null", 6000);
      await esperar(900);
      await b.pulsar(...await b.js("const e=[...document.querySelectorAll('.cierre button')].find(e=>/Volver/.test(e.textContent)); const r=e.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]"));
      comprobar(g, '«Volver a entrar» devuelve a la puerta', await hasta(b, `recorrido.ESCENAS[${E}.escena].id==='puerta' || (Math.abs(${E}.s-recorrido.director.lugar('puerta',1))<0.1)`, 9000));
      await esperar(2200);
      await b.js("location.hash='#dormitorio'; return true");
      comprobar(g, 'las direcciones con # llevan a su espacio', await hasta(b, `recorrido.ESCENAS[${E}.escena].id==='dormitorio' && document.querySelector('.puerta').hidden`, 9000));
      comprobar(g, 'consola limpia', limpia(b).length === 0, limpia(b).slice(0, 3).join(' | ').slice(0, 300));
    } finally { await b.cerrar(); }
  },

  async movil(g) {
    const b = await abrirNavegador({ ancho: 390, alto: 844, movil: true });
    try {
      await entrar(b);
      await esperar(2200);
      const s0 = await b.js(`${E}.s`);
      await grabar(b);
      for (let i = 0; i < 5; i++) { await b.arrastrar([200, 700], [200, 200], 10); await esperar(120); }
      await esperar(900);
      const r = await grabado(b);
      const dts = r.map((x) => x[1]).filter((d) => d > 0);
      comprobar(g, 'deslizar el dedo avanza', (await b.js(`${E}.s`)) > s0 + 0.8, `${redondo(s0)} → ${redondo(await b.js(`${E}.s`))}`);
      comprobar(g, 'fluido', dts.length / dts.reduce((a, c) => a + c, 0) > 45, `${Math.round(dts.length / dts.reduce((a, c) => a + c, 0))} fotogramas por segundo`);
      await situar(b, 'cocina');
      await esperar(500);
      const m0 = await b.js(`${E}.mirada`);
      await b.arrastrar([300, 420], [90, 425]);
      await esperar(400);
      comprobar(g, 'arrastrar a los lados gira la vista', Math.abs((await b.js(`${E}.mirada`)) - m0) > 0.08);
      comprobar(g, 'nada se sale por los lados', await b.js('document.documentElement.scrollWidth <= innerWidth + 1'));
      await b.pulsar(...await enPantalla(b, '.mapa'));
      comprobar(g, 'tocar el plano abre el menú', await hasta(b, "document.querySelector('.menu').open", 1500));
      await esperar(1100);
      const [tx, ty] = await enPantalla(b, '.menu .hoja__tirador');
      await b.arrastrar([tx, ty], [tx, ty + 460], 12);
      comprobar(g, 'la hoja se cierra tirando de ella hacia abajo', await hasta(b, "!document.querySelector('.menu').open", 2000));
      const dedos = await b.js("return [...document.querySelectorAll('.barra .enlace, .menu__fila, .accion')].filter(e=>e.offsetParent).map(e=>Math.round(e.getBoundingClientRect().height)).filter(h=>h>0)");
      comprobar(g, 'los botones son cómodos para el dedo', dedos.every((x) => x >= 40), `el más bajo, ${Math.min(...dedos)} px`);
      await situar(b, 'cocina', 4);
      await esperar(400);
      const girar = (width, height) => b.cdp('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 2, mobile: true });
      const donde = () => b.js(`return [recorrido.ESCENAS[${E}.escena].id, ${E}.u, document.documentElement.scrollWidth<=innerWidth+1, recorrido.director.lienzo.ancho>recorrido.director.lienzo.alto]`);
      await girar(844, 390);
      await esperar(1200);
      const tumbado = await donde();
      await girar(390, 844);
      await esperar(1200);
      const derecho = await donde();
      comprobar(g, 'al girar el teléfono se sigue en el mismo sitio', tumbado[3] && !derecho[3] && [tumbado, derecho].every((x) => x[0] === 'cocina' && Math.abs(x[1] - 4) < 0.06 && x[2]), `toma ${redondo(tumbado[1] + 1)} tumbado, ${redondo(derecho[1] + 1)} derecho`);
      const pedido = b.respuestas.filter((x) => /media\//.test(x.url));
      comprobar(g, 'usa las imágenes ligeras', pedido.some((x) => /color_m/.test(x.url)) && !pedido.some((x) => /recorrido\/color\//.test(x.url)));
      comprobar(g, 'consola limpia', limpia(b).length === 0, limpia(b).slice(0, 3).join(' | ').slice(0, 300));
    } finally { await b.cerrar(); }
  },

  /** Lo que pasa cuando la conexión falla. Aquí la consola sí lleva avisos: son los del corte. */
  async cortes(g) {
    const b = await abrirNavegador();
    const cortar = (...urls) => b.cdp('Network.setBlockedURLs', { urls });
    try {
      await b.cdp('Network.setCacheDisabled', { cacheDisabled: true });
      await entrar(b);
      await situar(b, 'cocina', 2);
      // Sin la octava toma, la cámara no puede pasar de la séptima (u = 6).
      await cortar('*recorrido/color/08.webp', '*recorrido/color/09.webp');
      await b.js("const d=recorrido.director; void d.scroll.viajar(d.lugar('dormitorio',8), 2.5); return true");
      const espera = await hasta(b, `${E}.esperando && document.documentElement.classList.contains('esperando')`, 9000);
      await esperar(700);
      const [u, dibuja] = await b.js(`return [${E}.u, recorrido.director.render('casa').lista(${E}.u)]`);
      comprobar(g, 'si una foto no llega, la cámara espera antes de ella sin enseñar huecos', espera && dibuja && u > 5 && u <= 6.001, `se detiene en la toma ${redondo(u + 1)}`);
      await cortar();
      comprobar(g, 'cuando vuelve la conexión, sigue sola', await hasta(b, `${E}.u > 7.9 && !${E}.esperando`, 24000), `toma ${redondo((await b.js(`${E}.u`)) + 1)}`);
      await cortar('*geo/camaras.json');
      await b.ir('about:blank');
      await b.ir(url);
      const avisa = await hasta(b, "/No hemos podido/.test(document.querySelector('.puerta__estado')?.textContent ?? '') && !!document.querySelector('.puerta__estado button')", 9000);
      comprobar(g, 'si no puede empezar, lo dice y ofrece repetir', avisa);
      await cortar();
      if (avisa) await b.pulsar(...await enPantalla(b, '.puerta__estado button'));
      comprobar(g, '«Volver a intentarlo» entra en la casa', await hasta(b, 'return !!window.recorrido', 15000));
    } finally { await b.cerrar(); }
  },

  async sereno(g) {
    const b = await abrirNavegador({ reducido: true });
    try {
      await entrar(b);
      await esperar(600);
      comprobar(g, 'respeta «reducir movimiento» del sistema', await b.js('recorrido.director.sereno'));
      await b.js("const d=recorrido.director; d.scroll.saltar(d.lugar('cocina',3.4)); return true");
      await esperar(1500);
      const [u, m] = await b.js(`return [${E}.u, ${E}.mirada]`);
      comprobar(g, 'se queda siempre en una vista entera', Math.abs(u - Math.round(u)) < 1e-3, `toma ${redondo(u + 1)}`);
      await b.js("recorrido.menu.hoja.abrir(); return true");
      await esperar(200);
      await b.pulsar(...await b.js("const e=[...document.querySelectorAll('.menu__fila')].find(e=>/Dormitorio/.test(e.textContent)); const r=e.getBoundingClientRect(); return [r.x+r.width/2,r.y+r.height/2]"));
      comprobar(g, 'el menú funciona sin animaciones', await hasta(b, `recorrido.ESCENAS[${E}.escena].id==='dormitorio'`, 4000));
      await b.ir(`${url}?fotos`);
      await esperar(1800);
      const f = await b.js("return [document.documentElement.classList.contains('sin-recorrido'), [...document.querySelectorAll('#camino img')].length, document.querySelectorAll('.barra .enlace').length, document.documentElement.scrollWidth<=innerWidth+1]");
      comprobar(g, 'sin WebGL queda una visita en fotografías', f[0] && f[1] >= 6 && f[2] >= 6 && f[3], `${f[1]} imágenes`);
      comprobar(g, 'consola limpia', limpia(b).length === 0, limpia(b).slice(0, 3).join(' | ').slice(0, 300));
    } finally { await b.cerrar(); }
  },
};

const elegidos = pedidos.length ? pedidos : Object.keys(grupos);
for (const n of elegidos) {
  if (!grupos[n]) { console.error(`No hay ningún grupo «${n}». Hay: ${Object.keys(grupos).join(', ')}`); process.exit(2); }
  await grupos[n](n).catch((e) => { fallos.push(`${n}: ${e.message}`); console.log(`  MAL   ${n}  ${e.stack}`); });
}
await servidor.cerrar();
console.log(fallos.length ? `\n${bien} bien, ${fallos.length} mal:\n- ${fallos.join('\n- ')}` : `\nTodo bien: ${bien} comprobaciones.`);
process.exit(fallos.length ? 1 : 0);
