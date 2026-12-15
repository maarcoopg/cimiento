type Hijo = Node | string | number | null | undefined | false;
type Atributos = Record<string, string | number | boolean | null | undefined | ((e: never) => void)>;

const SVG = 'http://www.w3.org/2000/svg';

function rellenar<E extends Element>(el: E, atributos: Atributos, hijos: Hijo[]): E {
  for (const [k, v] of Object.entries(atributos)) {
    if (v === null || v === undefined || v === false) continue;
    if (typeof v === 'function') el.addEventListener(k, v as EventListener);
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  el.append(...hijos.filter((x): x is Node | string | number => x !== null && x !== undefined && x !== false).map((x) => (x instanceof Node ? x : String(x))));
  return el;
}

/** Crea HTML sin cadenas: los textos que vienen de los datos nunca se interpretan como código. */
export const h = <K extends keyof HTMLElementTagNameMap>(tag: K, atributos: Atributos = {}, ...hijos: Hijo[]) =>
  rellenar(document.createElement(tag), atributos, hijos);

export const s = <K extends keyof SVGElementTagNameMap>(tag: K, atributos: Atributos = {}, ...hijos: Hijo[]) =>
  rellenar(document.createElementNS(SVG, tag) as SVGElementTagNameMap[K], atributos, hijos);

export function hueco(id: string): HTMLElement {
  const el = document.getElementById(id);
  if (!el) throw new Error(`falta #${id}`);
  return el;
}

/** Repinta cuando cambia el ancho: los gráficos se dibujan a tamaño real y el texto nunca se encoge. */
export function alAncho(el: HTMLElement, pintar: (ancho: number) => void): void {
  let ultimo = 0;
  new ResizeObserver(([e]) => {
    const ancho = Math.floor(e?.contentRect.width ?? 0);
    if (!ancho || ancho === ultimo) return;
    ultimo = ancho;
    requestAnimationFrame(() => pintar(ancho));
  }).observe(el);
}
