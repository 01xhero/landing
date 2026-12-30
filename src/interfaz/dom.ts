type Hijo = Node | string | null | undefined | false;
type Atributos = Record<string, string | number | boolean | ((e: Event) => void) | undefined>;

/** Crea un elemento. Los atributos que empiezan por «al» son escuchas: { alClick: f }. */
export function h<K extends keyof HTMLElementTagNameMap>(etiqueta: K, atributos: Atributos = {}, ...hijos: Hijo[]): HTMLElementTagNameMap[K] {
  const e = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(atributos)) {
    if (typeof v === 'function') e.addEventListener(k.slice(2).toLowerCase(), v);
    else if (v === true) e.setAttribute(k, '');
    else if (v !== false && v !== undefined) e.setAttribute(k, String(v));
  }
  e.append(...hijos.filter((x): x is Node | string => !!x));
  return e;
}

/** La señal de la casa: dos hojas de puerta que se separan para enseñar algo. */
export function signo(clase = ''): HTMLElement {
  return h('span', { class: `signo ${clase}`.trim(), 'aria-hidden': 'true' }, h('i'), h('i'));
}

/** Letras de tablero: cada una queda puesta a mano, un poco torcida. */
export function letrero(texto: string): HTMLElement {
  let semilla = 7;
  const azar = () => ((semilla = (semilla * 16807) % 2147483647) / 2147483647) * 2 - 1;
  const palabras = texto.toUpperCase().split(' ').map((p) =>
    h('span', { class: 'letrero__palabra' }, ...[...p].map((l) => h('i', { style: `--giro:${(azar() * 1.5).toFixed(2)}deg;--alza:${(azar() * 0.022).toFixed(3)}em` }, l))));
  return h('span', { class: 'letrero' }, h('span', { class: 'oculto' }, texto), h('span', { 'aria-hidden': 'true' }, ...palabras.flatMap((p, i) => (i ? [' ', p] : [p]))));
}

const NS = 'http://www.w3.org/2000/svg';
export function svg(etiqueta: string, atributos: Record<string, string | number> = {}, ...hijos: Node[]): SVGElement {
  const e = document.createElementNS(NS, etiqueta);
  for (const [k, v] of Object.entries(atributos)) e.setAttribute(k, String(v));
  e.append(...hijos);
  return e;
}
