import { ALOJAMIENTO } from '../contenido/alojamiento';
import { h } from './dom';
import { Hoja } from './Hoja';

const dia = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const leer = (s: string) => new Date(`${s}T12:00:00`).toLocaleDateString('es', { day: 'numeric', month: 'long', year: 'numeric' });

/**
 * Pide las fechas y prepara el mensaje. Lo envía por WhatsApp o por correo, según lo que
 * haya en contenido/alojamiento.ts; si no hay ninguno, deja copiarlo.
 */
export class Reserva {
  readonly hoja: Hoja;

  constructor(o: { reducido: () => boolean; alAbrir: () => void; alCerrar: () => void }) {
    this.hoja = new Hoja({ lado: 'derecha', clase: 'reserva', nombre: 'Pedir fechas', ...o });
    const { whatsapp, correo, telefono } = ALOJAMIENTO.contacto as Record<string, string>;
    const hoy = new Date();
    const llegada = h('input', { type: 'date', name: 'llegada', required: true, min: dia(hoy) });
    const salida = h('input', { type: 'date', name: 'salida', required: true, min: dia(new Date(hoy.getTime() + 864e5)) });
    const personas = h('input', { type: 'number', name: 'personas', required: true, min: 1, max: 12, value: 2, inputmode: 'numeric' });
    const nombre = h('input', { type: 'text', name: 'nombre', required: true, autocomplete: 'name' });
    const nota = h('textarea', { name: 'nota', rows: 2 });
    const aviso = h('p', { class: 'reserva__aviso', role: 'status' });
    llegada.addEventListener('change', () => {
      if (!llegada.value) return;
      const sig = dia(new Date(new Date(`${llegada.value}T12:00:00`).getTime() + 864e5));
      salida.min = sig;
      if (salida.value && salida.value < sig) salida.value = sig;
    });
    const campo = (texto: string, e: HTMLElement, clase = '') => h('label', { class: `campo ${clase}`.trim() }, h('span', {}, texto), e);
    const mensaje = () => {
      const noches = Math.round((new Date(salida.value).getTime() - new Date(llegada.value).getTime()) / 864e5);
      const p = Number(personas.value);
      return [`Hola, soy ${nombre.value.trim()}.`, `Quiero reservar en ${ALOJAMIENTO.nombre} del ${leer(llegada.value)} al ${leer(salida.value)}: ${noches} ${noches === 1 ? 'noche' : 'noches'}, ${p} ${p === 1 ? 'persona' : 'personas'}.`, nota.value.trim()].filter(Boolean).join('\n');
    };
    const canal = whatsapp ? 'Enviar por WhatsApp' : correo ? 'Enviar por correo' : 'Copiar la solicitud';
    const form = h('form', { class: 'reserva__form' },
      h('h2', {}, 'Pedir fechas'),
      h('div', { class: 'reserva__par' }, campo('Llegada', llegada), campo('Salida', salida)),
      h('div', { class: 'reserva__par' }, campo('Personas', personas, 'campo--corto'), campo('Tu nombre', nombre)),
      campo('Algo que debamos saber (opcional)', nota),
      h('button', { type: 'submit', class: 'accion' }, canal),
      aviso);
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const m = mensaje();
      if (whatsapp) {
        window.open(`https://wa.me/${whatsapp}?text=${encodeURIComponent(m)}`, '_blank', 'noopener');
        aviso.textContent = 'Se ha abierto WhatsApp con tu mensaje. Solo falta que lo envíes.';
      } else if (correo) {
        location.href = `mailto:${correo}?subject=${encodeURIComponent(`Reserva en ${ALOJAMIENTO.nombre}`)}&body=${encodeURIComponent(m)}`;
        aviso.textContent = 'Se ha abierto tu correo con el mensaje. Solo falta que lo envíes.';
      } else {
        void navigator.clipboard.writeText(m).then(
          () => (aviso.textContent = 'Solicitud copiada. Pégala en el chat o el correo del alojamiento.'),
          () => aviso.replaceChildren('Copia este texto: ', h('span', { class: 'reserva__copia' }, m)),
        );
      }
    });
    this.hoja.contenido.append(form);
    if (!whatsapp && !correo) form.append(h('p', { class: 'reserva__nota' }, 'El alojamiento todavía no ha publicado un teléfono ni un correo en esta página.'));
    if (telefono) form.append(h('p', { class: 'reserva__nota' }, 'También por teléfono: ', h('a', { href: `tel:${telefono.replace(/[^+\d]/g, '')}` }, telefono)));
  }

  abrir(): void {
    const { reservas } = ALOJAMIENTO.contacto as Record<string, string>;
    if (reservas) window.open(reservas, '_blank', 'noopener');
    else void this.hoja.abrir();
  }
}
