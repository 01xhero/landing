// Portada: el scroll mueve la cámara y lleva de un ambiente a otro (sobre las fotos 360).
(() => {
  const casa = INMUEBLES.find((i) => i.id === DESTACADO);
  // desde/hasta = hacia dónde mira la cámara al entrar y al salir. "puerta" = hace zoom para cruzar.
  const PASOS = [
    { id: "casa-sala",       desde: [45, 0],  hasta: [-37, -5],  puerta: true },
    { id: "casa-habitacion", desde: [30, -3], hasta: [-82, -10], puerta: true },
    { id: "casa-bano",       desde: [30, -10], hasta: [-62, -12] }
  ];
  const viaje = $("viaje"), capas = $("portada360"), tarjeta = $("tarjeta"), intro = $("intro");
  const INTRO = 0.6; // cuánto scroll (en pasos) dura el titular
  const total = INTRO + PASOS.length;
  const visores = [];
  let actualPaso = -1, objetivo = 0, suave = 0, corriendo = false;

  const limitar = (x) => Math.min(1, Math.max(0, x));
  const curva = (x) => x * x * (3 - 2 * x);
  const mezcla = (a, b, t) => a + (b - a) * t;

  PASOS.forEach((p, n) => {
    const div = document.createElement("div");
    div.id = `capa-${n}`;
    div.style.opacity = n ? 0 : 1;
    div.style.zIndex = PASOS.length - n;
    capas.append(div);
    cargarPano(p.id).then(() => {
      visores[n] = pannellum.viewer(div.id, {
        type: "equirectangular", panorama: PANOS[p.id], autoLoad: true,
        yaw: p.desde[0], pitch: p.desde[1], minHfov: 30, showControls: false,
        draggable: false, mouseZoom: false, keyboardZoom: false, disableKeyboardCtrl: true
      });
      visores[n].on("load", () => dibujar(suave));
    });
  });

  function dibujar(avance) {
    const t = avance * total - INTRO; // 0..3 : ambiente + avance dentro de él
    const n = Math.min(PASOS.length - 1, Math.max(0, Math.floor(t)));
    const local = limitar(t - n);
    const vertical = innerHeight > innerWidth ? 0.8 : 1;

    PASOS.forEach((p, k) => {
      // cada ambiente se desvanece al final para revelar el siguiente
      const fuera = p.puerta ? limitar((t - k - 0.86) / 0.14) : 0;
      const capa = $(`capa-${k}`);
      capa.style.opacity = k < n ? 0 : 1 - fuera;
      const v = visores[k];
      if (!v || Math.abs(k - n) > 1) return;
      const l = limitar(t - k);
      const giro = curva(limitar(l / (p.puerta ? 0.65 : 0.9)));
      const cruce = p.puerta ? curva(limitar((l - 0.6) / 0.4)) : 0;
      v.setYaw(mezcla(p.desde[0], p.hasta[0], giro), false);
      v.setPitch(mezcla(p.desde[1], p.hasta[1], giro), false);
      v.setHfov(mezcla(mezcla(112, 100, giro), 38, cruce) * vertical, false);
    });

    const enIntro = limitar(1 - (avance * total) / INTRO);
    intro.style.opacity = enIntro;
    viaje.style.setProperty("--velo", mezcla(0.35, 1, enIntro));
    intro.style.visibility = enIntro ? "visible" : "hidden";

    if (n !== actualPaso) {
      actualPaso = n;
      const amb = casa.ambientes.find((a) => a.id === PASOS[n].id);
      $("t-paso").textContent = `${casa.titulo} · ${n + 1} de ${PASOS.length}`;
      $("t-nombre").textContent = amb.nombre;
      $("t-nota").textContent = amb.nota;
      $("t-area").textContent = `${amb.area} m²`;
      $("explorar").onclick = () => abrir(casa.id, amb.id);
    }
    const ver = t > 0.05 && !(PASOS[n].puerta && local > 0.82);
    tarjeta.classList.toggle("visible", ver);
    $("avance").style.width = `${avance * 100}%`;
  }

  function cuadro() {
    suave = calma ? objetivo : suave + (objetivo - suave) * 0.12;
    if (Math.abs(objetivo - suave) < 0.0005) suave = objetivo;
    dibujar(suave);
    corriendo = suave !== objetivo;
    if (corriendo) requestAnimationFrame(cuadro);
  }
  const calma = matchMedia("(prefers-reduced-motion: reduce)").matches;
  function medir() {
    const recorrido = viaje.offsetHeight - viaje.firstElementChild.offsetHeight;
    objetivo = limitar(-viaje.getBoundingClientRect().top / recorrido);
    if (!corriendo) { corriendo = true; requestAnimationFrame(cuadro); }
  }
  addEventListener("scroll", medir, { passive: true });
  addEventListener("resize", medir);
  medir();

  // "Recorrer esta casa" baja hasta el primer ambiente
  $("recorrer").onclick = () => {
    const recorrido = viaje.offsetHeight - viaje.firstElementChild.offsetHeight;
    scrollTo({ top: viaje.offsetTop + recorrido * (INTRO + 0.15) / total, behavior: "smooth" });
  };
})();
