window.PANOS = {};
const $ = (id) => document.getElementById(id);
const pesos = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 });
const ficha = $("ficha"), filtros = $("filtros");
let visor = null, actual = null, turno = 0;

$("marca").textContent = CONFIG.marca;
for (const t of document.querySelectorAll(".gigante text")) t.textContent = CONFIG.logotipo;
$("contacto").href = `https://wa.me/${CONFIG.whatsapp}?text=${encodeURIComponent("Hola, quiero agendar una visita.")}`;

for (const campo of ["tipo", "ciudad"])
  for (const v of new Set(INMUEBLES.map((i) => i[campo])))
    filtros[campo].add(new Option(v, v));

const datos = (i) => `${i.habitaciones} hab · ${i.banos} baño${i.banos > 1 ? "s" : ""} · ${i.area} m²`;

function pintar() {
  const f = Object.fromEntries(new FormData(filtros));
  const lista = INMUEBLES.filter((i) =>
    (!f.tipo || i.tipo === f.tipo) && (!f.ciudad || i.ciudad === f.ciudad) &&
    i.habitaciones >= +f.hab && (!+f.precio || i.precio <= +f.precio));
  $("grid").innerHTML = lista.map((i) => `
    <button class="card" data-id="${i.id}">
      <span class="portada"><img src="img/${i.ambientes[0].id}-1.jpg" alt="${i.titulo}"><b class="mono">Recorrer 360° →</b></span>
      <span class="cuerpo">
        <strong>${i.titulo}</strong>
        <span class="precio mono">${pesos.format(i.precio)}</span>
        <small class="mono">${i.tipo} · ${i.ciudad} · ${datos(i)}</small>
      </span>
    </button>`).join("");
  $("conteo").textContent = `${lista.length} de ${INMUEBLES.length}`;
  $("vacio").hidden = lista.length > 0;
}

// Las imágenes 360 se cargan solo cuando se necesitan.
// (Van como .js para que la demo abra con doble clic, sin servidor.)
function cargarPano(id) {
  if (PANOS[id]) return Promise.resolve();
  return new Promise((ok, mal) => {
    const s = document.createElement("script");
    s.src = `panos/${id}.js`;
    s.onload = ok;
    s.onerror = mal;
    document.head.append(s);
  });
}

function limpiar() {
  turno++;
  if (visor) { visor.destroy(); visor = null; }
  $("visor").innerHTML = "";
  $("video").pause();
  for (const id of ["visor", "foto", "video"]) $(id).hidden = true;
  $("tira").innerHTML = "";
}

function boton(texto, activo, alPulsar) {
  const b = document.createElement("button");
  b.textContent = texto;
  b.className = activo ? "activo" : "";
  b.onclick = alPulsar;
  return b;
}

function pestanas(activa) {
  const lista = [["360", "Recorrido 360°", ver360], ["fotos", "Fotos", verFotos]];
  if (actual.video) lista.push(["video", "Video", verVideo]);
  $("tabs").replaceChildren(...lista.map(([k, t, fn]) => boton(t, k === activa, () => fn())));
}

async function ver360(ambienteId = actual.ambientes[0].id) {
  limpiar(); pestanas("360");
  const miTurno = turno;
  const amb = actual.ambientes.find((a) => a.id === ambienteId);
  $("visor").hidden = false;
  $("tira").replaceChildren(...actual.ambientes.map((a) => boton(a.nombre, a.id === amb.id, () => ver360(a.id))));
  try { await cargarPano(amb.id); }
  catch { $("visor").textContent = "No se pudo cargar la imagen 360."; return; }
  if (miTurno !== turno) return; // el usuario ya cambió de vista
  visor = pannellum.viewer("visor", {
    type: "equirectangular",
    panorama: PANOS[amb.id],
    autoLoad: true,
    yaw: amb.yaw,
    hfov: 100,
    autoRotate: -2,
    hotSpots: amb.puntos.map((p) => {
      const destino = actual.ambientes.find((a) => a.id === p.a);
      return { type: "scene", yaw: p.yaw, pitch: p.pitch, text: `Ir a ${destino.nombre}`,
               clickHandlerFunc: () => ver360(p.a) };
    })
  });
}

function verFotos() {
  limpiar(); pestanas("fotos");
  const fotos = actual.ambientes.flatMap((a) =>
    Array.from({ length: a.fotos }, (_, n) => ({ src: `img/${a.id}-${n + 1}.jpg`, nombre: a.nombre })));
  const foto = $("foto");
  foto.hidden = false;
  const elegir = (f, b) => {
    foto.src = f.src; foto.alt = f.nombre;
    for (const x of $("tira").children) x.classList.toggle("activo", x === b);
  };
  $("tira").replaceChildren(...fotos.map((f) => {
    const b = document.createElement("button");
    b.innerHTML = `<img src="${f.src}" alt="${f.nombre}">`;
    b.onclick = () => elegir(f, b);
    return b;
  }));
  elegir(fotos[0], $("tira").firstChild);
}

function verVideo() {
  limpiar(); pestanas("video");
  $("video").hidden = false;
  $("video").src = actual.video;
}

function abrir(id) {
  actual = INMUEBLES.find((i) => i.id === id);
  if (!actual) return;
  const texto = encodeURIComponent(`Hola, me interesa "${actual.titulo}" en ${actual.ciudad} (${pesos.format(actual.precio)}).`);
  $("info").innerHTML = `
    <div>
      <h2>${actual.titulo}</h2>
      <p class="precio">${pesos.format(actual.precio)}</p>
      <p>${actual.ciudad} · ${datos(actual)}</p>
      <p>${actual.descripcion}</p>
    </div>
    <a class="wa" target="_blank" rel="noopener" href="https://wa.me/${CONFIG.whatsapp}?text=${texto}">Preguntar por WhatsApp</a>`;
  history.replaceState(null, "", `#${id}`); // enlace que se puede compartir
  portada?.stopAutoRotate();
  ficha.showModal();
  ver360();
}

filtros.addEventListener("change", pintar);
$("grid").addEventListener("click", (e) => { const c = e.target.closest(".card"); if (c) abrir(c.dataset.id); });
$("cerrar").onclick = () => ficha.close();
ficha.addEventListener("close", () => { limpiar(); history.replaceState(null, "", location.pathname + location.search); if (girando) portada?.startAutoRotate(-3); });

// Portada: el primer ambiente de la casa, girando solo.
const DESTACADO = "casa-campestre";
let portada = null;
let girando = !matchMedia("(prefers-reduced-motion: reduce)").matches;
function pintarGiro() {
  $("giro").setAttribute("aria-pressed", girando);
  $("giro").textContent = girando ? "Giro activo" : "Giro pausado";
}
$("giro").onclick = () => {
  girando = !girando; pintarGiro();
  if (girando) portada?.startAutoRotate(-3); else portada?.stopAutoRotate();
};
pintarGiro();
cargarPano("casa-sala").then(() => {
  portada = pannellum.viewer("portada360", {
    type: "equirectangular", panorama: PANOS["casa-sala"], autoLoad: true,
    yaw: 20, hfov: 110, autoRotate: -3,
    showControls: false, mouseZoom: false, keyboardZoom: false,
    draggable: matchMedia("(pointer: fine)").matches // en celular deja hacer scroll
  });
  if (ficha.open || !girando) portada.stopAutoRotate();
});
$("recorrer").onclick = () => abrir(DESTACADO);
// Bajar al catálogo sin tocar el # que se usa para compartir inmuebles.
for (const a of document.querySelectorAll("[data-ir]"))
  a.onclick = (e) => { e.preventDefault(); $("catalogo").scrollIntoView({ behavior: "smooth" }); };

pintar();
if (location.hash) abrir(location.hash.slice(1));
