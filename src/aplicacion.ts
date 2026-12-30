import { ALOJAMIENTO } from './contenido/alojamiento';
import { ESCENAS, PASO, RECURSOS } from './contenido/recorrido';
import { Cierre } from './interfaz/Cierre';
import { Cursor } from './interfaz/Cursor';
import { h, signo } from './interfaz/dom';
import { Ficha } from './interfaz/Ficha';
import { gestos } from './interfaz/Gestos';
import type { Hoja } from './interfaz/Hoja';
import { Menu } from './interfaz/Menu';
import { Plano } from './interfaz/Plano';
import { Puerta } from './interfaz/Puerta';
import { Puntos } from './interfaz/Puntos';
import { Reserva } from './interfaz/Reserva';
import { Textos } from './interfaz/Textos';
import { perfilar } from './motor/Calidad';
import { json } from './motor/descargas';
import { Director, type Estado } from './motor/Director';
import { EscenaPelicula } from './motor/EscenaPelicula';
import { EscenaRelieve } from './motor/EscenaRelieve';
import type { DatosPelicula } from './motor/tipos';

const PREFERENCIA = 'recorrido:sin-movimiento';

/** Une el motor, el contenido y la interfaz. */
export async function iniciar(): Promise<void> {
  const lienzo = document.querySelector<HTMLCanvasElement>('#vista')!;
  const quieto = matchMedia('(prefers-reduced-motion: reduce)');
  let sereno = (localStorage.getItem(PREFERENCIA) ?? String(quieto.matches)) === 'true';
  const reducido = () => sereno;
  const puerta = new Puerta(ALOJAMIENTO.nombre, reducido);

  try {
    const perfil = perfilar();
    // La duración de cada escena depende de los fotogramas que tenga: hay que saberlo antes de empezar.
    const datos = new Map(await Promise.all(Object.entries(RECURSOS).filter(([, r]) => r.tipo === 'pelicula').map(async ([k, r]) => [k, await json<DatosPelicula>(`${r.carpeta}/pelicula.json`)] as const)));

    const director = new Director(lienzo, {
      escenas: ESCENAS, perfil, paso: PASO, cerrar: () => puerta.cerrar(), abrir: () => puerta.abrir(),
      render: (clave, superficie) => {
        const r = RECURSOS[clave];
        if (!r) throw new Error(`La escena pide un recurso que no existe: ${clave}`);
        if (r.tipo === 'relieve') return new EscenaRelieve(superficie, { ...r, color: perfil.grande ? 'color' : 'color_m', viento: true });
        return new EscenaPelicula(superficie, { ...r, datos: datos.get(clave)!, version: perfil.grande ? 'grande' : 'movil', memoria: perfil.memoria, simultaneas: perfil.simultaneas, ahorro: perfil.ahorro });
      },
    });
    director.sereno = sereno;
    const reservarAltura = () => ESCENAS.forEach((s, i) => (document.getElementById(s.id)!.style.height = `${(director.largos[i] * 100 + (i === ESCENAS.length - 1 ? 100 : 0)).toFixed(2)}svh`));
    reservarAltura();
    director.alTrazar.add(reservarAltura);

    // Cada espacio tiene su dirección (#cocina): sirve para compartirla y para volver a ella.
    const deDireccion = () => ESCENAS.findIndex((s) => `#${s.id}` === location.hash);
    if (deDireccion() > 0) director.aparecer(director.lugar(ESCENAS[deDireccion()].id));

    // ── Interfaz ──
    const cursor = new Cursor();
    const irA = (escena: number) => void director.ir(director.lugar(ESCENAS[escena].id));
    window.addEventListener('hashchange', () => { if (deDireccion() >= 0) irA(deDireccion()); });
    // En el plano pequeño del teléfono no se acierta con el dedo: allí abre el menú.
    const planoMini = new Plano(ESCENAS, 'plano--mini', (escena) => (matchMedia('(pointer: coarse)').matches ? void menu.hoja.abrir() : irA(escena)));
    const planoMenu = new Plano(ESCENAS, '', (escena) => { void menu.hoja.cerrar(); irA(escena); });
    const enHoja = (hoja: () => Hoja) => ({
      alAbrir: () => { director.scroll.bloqueado = true; cursor.mudar(hoja().raiz); },
      alCerrar: () => { director.scroll.bloqueado = false; cursor.mudar(null); },
    });
    const reserva: Reserva = new Reserva({ reducido, ...enHoja(() => reserva.hoja) });
    const menu: Menu = new Menu(ESCENAS, planoMenu, {
      ir: irA, reservar: () => reserva.abrir(), reducido, ...enHoja(() => menu.hoja),
      alReducir: (si) => {
        sereno = director.sereno = si;
        localStorage.setItem(PREFERENCIA, String(si));
      },
    });
    const ficha = new Ficha(director, reducido);
    const textos = new Textos(ESCENAS);
    const puntos = new Puntos(director, lienzo, ESCENAS, (p) => {
      if (p.tipo === 'paso' && p.hacia) irA(ESCENAS.findIndex((s) => s.id === p.hacia));
      else {
        ficha.abrir(p);
        cursor.mudar(ficha.hoja.raiz);
      }
    });
    director.alSoltar.add(() => cursor.mudar(null));
    const cierre = new Cierre(ESCENAS.length - 1, { reservar: () => reserva.abrir(), volver: () => void director.ir(director.lugar('puerta')) });

    const invitacion = h('p', { class: 'invitacion', 'aria-hidden': 'true' }, signo('signo--late'), h('span', {}, matchMedia('(pointer: coarse)').matches ? 'Desliza para entrar' : 'Desplázate para entrar'));
    const consejo = h('p', { class: 'consejo', 'aria-hidden': 'true' }, 'Arrastra a los lados para mirar');
    const anuncio = h('p', { class: 'oculto', 'aria-live': 'polite' });
    const mapa = h('div', { class: 'mapa', 'aria-hidden': 'true', alClick: () => void menu.hoja.abrir() });
    mapa.append(planoMini.raiz);
    const barra = h('header', { class: 'barra' },
      h('a', { class: 'barra__marca', href: `#${ESCENAS[0].id}` }, ALOJAMIENTO.nombre),
      h('nav', { class: 'barra__enlaces', 'aria-label': 'Principal' },
        h('button', { type: 'button', class: 'enlace', 'aria-haspopup': 'dialog', alClick: () => void menu.hoja.abrir() }, 'Espacios'),
        h('button', { type: 'button', class: 'enlace', 'aria-haspopup': 'dialog', alClick: () => reserva.abrir() }, 'Reservar')));
    document.body.append(h('div', { class: 'interfaz' }, puntos.raiz, textos.raiz, invitacion, consejo, mapa, cierre.raiz, anuncio), barra);

    gestos(lienzo, director, cursor, { menu: () => void menu.hoja.abrir(), libre: () => !document.querySelector('dialog[open]') });

    // ── Lo que cambia en cada fotograma ──
    let abierta = false;
    let escena = -1;
    let aconsejado = false;
    const velo = { fuerza: 0 };
    director.alFotograma((e: Estado, dt) => {
      const s = ESCENAS[e.escena];
      if (e.escena !== escena) {
        escena = e.escena;
        menu.marcar(escena);
        anuncio.textContent = s.menu ? s.nombre : '';
        document.documentElement.dataset.escena = s.id;
        if (abierta) history.replaceState(null, '', `#${s.id}`);
      }
      const final = cierre.actualizar(e);
      textos.actualizar(e, director.largos);
      puntos.actualizar(e, s.recurso, e.foco > 0.02);
      planoMini.situar(e.escena, e.u, e.rumbo);
      if (menu.hoja.abierta) planoMenu.situar(e.escena, e.u, e.rumbo);
      const invita = abierta && e.s < 0.07;
      invitacion.classList.toggle('invitacion--visible', invita);
      document.documentElement.classList.toggle('con-invitacion', invita);
      document.documentElement.classList.toggle('esperando', e.esperando);
      document.documentElement.classList.toggle('en-ficha', e.foco > 0.02);
      // La penumbra va en la propia imagen, donde haga falta leer.
      const v = director.lienzo.velo;
      const vertical = innerWidth < innerHeight;
      const quiere = Math.max(textos.presencia * 0.62, final * 0.72);
      velo.fuerza += (quiere - velo.fuerza) * (1 - Math.exp(-dt * 6));
      v.fuerza = velo.fuerza;
      Object.assign(v, final ? { x: vertical ? 0.4 : 0.16, y: vertical ? 0.8 : 0.62, radio: vertical ? 0.62 : 0.8 } : { x: vertical ? 0.3 : 0.14, y: vertical ? 0.86 : 0.9, radio: vertical ? 0.42 : 0.6 });
      if (!aconsejado && s.id === 'cocina' && e.quieto > 0.9 && s.camara.mirar && !sereno) {
        aconsejado = true;
        if (document.documentElement.classList.contains('con-cursor')) cursor.avisar('Arrastra para mirar', 3.2);
        else {
          consejo.classList.add('consejo--visible');
          setTimeout(() => consejo.classList.remove('consejo--visible'), 3400);
        }
      }
    });

    await puerta.esperar(director.preparar(), () => director.cargado);
    director.empezar();
    // Dos fotogramas para que lo primero que se vea ya esté dibujado.
    await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
    document.documentElement.classList.add('dentro');
    await puerta.abrir(true);
    abierta = true;
    puntos.activos = true;
    // Por aquí manejan la página las pruebas. En la versión pública no está.
    if (import.meta.env.MODE !== 'production') Object.assign(window, { recorrido: { director, menu, ficha, reserva, puntos, ESCENAS } });
  } catch (err) {
    console.error(err);
    puerta.fallo('No hemos podido cargar el recorrido.');
  }
}
