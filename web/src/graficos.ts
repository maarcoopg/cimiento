import type { Celda } from './contrato.ts';
import { alAncho, h, s } from './dom.ts';
import { mesCorto, mesLargo, numero, sumarMeses } from './formato.ts';

export interface Columna {
  mes: string;
  celda: Celda;
  provisional?: boolean;
}

function techo(max: number): { tope: number; paso: number } {
  const bruto = Math.max(max, 1) / 3;
  const escala = 10 ** Math.floor(Math.log10(bruto));
  const paso = Math.max(1, ([1, 2, 2.5, 5, 10].find((k) => k * escala >= bruto) ?? 10) * escala);
  return { tope: Math.ceil(max / paso) * paso || paso, paso };
}

const columna = (x: number, y: number, w: number, alto: number) => {
  const r = Math.min(3, w / 2, alto);
  return `M${x} ${y + alto}V${y + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${y + alto}z`;
};

export const tramaOculta = (id: string) =>
  s(
    'pattern',
    { id, width: 5, height: 5, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' },
    s('rect', { width: 5, height: 5, class: 'trama-fondo' }),
    s('rect', { width: 1.6, height: 5, class: 'trama-raya' }),
  );

let cuenta = 0;

/**
 * Un año de meses desde el primero con dato, o los últimos 24 si ya hay más. Los huecos por llegar se ven:
 * la serie es corta y el dibujo lo dice sin estirarla.
 */
export function porMes(datos: Columna[], { alto = 190, que = 'viviendas' } = {}): HTMLElement {
  const trama = `trama-${++cuenta}`;
  const caja = h('div', { class: 'grafico' });
  const primero = (datos[0] as Columna).mes;
  const visibles = datos.slice(-24);
  const meses =
    datos.length <= 12 ? Array.from({ length: 12 }, (_, i) => sumarMeses(primero, i)) : visibles.map((d) => d.mes);
  const porClave = new Map(visibles.map((d) => [d.mes, d]));
  const max = Math.max(...visibles.map((d) => (d.celda.estado === 'publicado' ? d.celda.valor : 0)));
  const { tope, paso } = techo(max);
  const resumen = visibles
    .map((d) => `${mesLargo(d.mes)}: ${d.celda.estado === 'publicado' ? `${numero(d.celda.valor)} ${que}` : ETIQUETA[d.celda.estado]}`)
    .join('; ');

  alAncho(caja, (ancho) => {
    const izq = String(numero(tope)).length * 7.5 + 10;
    const base = alto - 26;
    const arriba = 22;
    const y = (v: number) => base - (v / tope) * (base - arriba);
    const banda = (ancho - izq) / meses.length;
    const w = Math.min(24, Math.max(3, banda * 0.62));
    const svg = s('svg', { width: ancho, height: alto, role: 'img', 'aria-label': resumen }, s('defs', {}, tramaOculta(trama)));
    for (let v = 0; v <= tope + 1e-9; v += paso) {
      svg.append(
        s('line', { x1: izq, x2: ancho, y1: y(v), y2: y(v), class: v === 0 ? 'eje' : 'guia' }),
        s('text', { x: izq - 8, y: y(v) + 4, class: 'marca fin' }, numero(v)),
      );
    }
    meses.forEach((m, i) => {
      const cx = izq + banda * (i + 0.5);
      const d = porClave.get(m);
      const x = cx - w / 2;
      if (meses.length <= 12 || i % 3 === 0)
        svg.append(s('text', { x: cx, y: alto - 9, class: d ? 'marca medio' : 'marca medio futuro' }, banda < 24 ? mesCorto(m).charAt(0) : mesCorto(m)));
      if (!d) return void svg.append(s('rect', { x, y: base - 5, width: w, height: 3, class: 'por-llegar' }));
      const c = d.celda;
      if (c.estado === 'publicado') {
        const barra = s('path', { d: columna(x, y(c.valor), w, base - y(c.valor)), class: d.provisional ? 'barra provisional' : 'barra' });
        svg.append(barra);
        if (visibles.length <= 4 || i === meses.length - 1 || c.valor === max)
          svg.append(s('text', { x: cx, y: y(c.valor) - 7, class: 'marca medio fuerte' }, numero(c.valor)));
      } else if (c.estado === 'suprimido') {
        svg.append(s('rect', { x, y: base - 14, width: w, height: 13, fill: `url(#${trama})` }));
      } else {
        svg.append(s('rect', { x: x + 0.5, y: base - 14, width: w - 1, height: 13, class: 'vacio' }));
      }
      svg.append(
        s('rect', { x: cx - banda / 2, y: 0, width: banda, height: base, class: 'zona' },
          s('title', {}, `${mesLargo(m)}: ${c.estado === 'publicado' ? `${numero(c.valor)} ${que}${d.provisional ? ' (provisional)' : ''}` : ETIQUETA[c.estado]}`)),
      );
    });
    caja.replaceChildren(svg);
  });
  return caja;
}

export const ETIQUETA = { suprimido: 'oculto', sin_dato: 'sin dato', no_aplica: 'no aplica' } as const;

/** Serie larga de inscripciones: una columna fina por mes y una lectura al pasar por encima. */
export function serieLarga(datos: Columna[]): HTMLElement {
  const trama = `trama-${++cuenta}`;
  const lectura = h('p', { class: 'lectura', 'aria-hidden': 'true' }, 'Pasa por el gráfico para leer cada mes.');
  const lienzo = h('div', { class: 'grafico' });
  const publicadas = datos.flatMap((d) => (d.celda.estado === 'publicado' ? [d.celda.valor] : []));
  const { tope, paso } = techo(Math.max(0, ...publicadas));
  const alto = 220;
  alAncho(lienzo, (ancho) => {
    const izq = String(numero(tope)).length * 7.5 + 10;
    const base = alto - 34;
    const arriba = 10;
    const y = (v: number) => base - (v / tope) * (base - arriba);
    const banda = (ancho - izq) / datos.length;
    const w = Math.max(1, Math.min(24, banda * 0.72));
    const primero = datos[0]?.mes ?? '';
    const ultimo = datos.at(-1)?.mes ?? '';
    const svg = s(
      'svg',
      {
        width: ancho,
        height: alto,
        role: 'img',
        'aria-label': `Inscripciones por mes, de ${mesLargo(primero)} a ${mesLargo(ultimo)}. Los valores están en la tabla de debajo.`,
      },
      s('defs', {}, tramaOculta(trama)),
    );
    for (let v = 0; v <= tope + 1e-9; v += paso)
      svg.append(
        s('line', { x1: izq, x2: ancho, y1: y(v), y2: y(v), class: v === 0 ? 'eje' : 'guia' }),
        s('text', { x: izq - 8, y: y(v) + 4, class: 'marca fin' }, numero(v)),
      );
    const cadaAnos = Math.ceil(44 / (banda * 12));
    datos.forEach((d, i) => {
      const x = izq + banda * i + (banda - w) / 2;
      if (d.celda.estado === 'publicado')
        svg.append(s('path', { d: columna(x, y(d.celda.valor), w, base - y(d.celda.valor)), class: 'barra registral' }));
      else svg.append(s('rect', { x: izq + banda * i, y: base + 2, width: banda + 0.4, height: 6, fill: `url(#${trama})` }));
      const ano = Number(d.mes.slice(0, 4));
      if (d.mes.endsWith('-01') && ano % cadaAnos === 0) {
        svg.append(s('line', { x1: izq + banda * i, x2: izq + banda * i, y1: base, y2: base + 12, class: 'eje' }));
        if (izq + banda * i + 34 < ancho) svg.append(s('text', { x: izq + banda * i + 4, y: alto - 8, class: 'marca' }, ano));
      }
    });
    const cursor = s('rect', { y: arriba, width: Math.max(banda, 3), height: base - arriba + 8, class: 'cursor', visibility: 'hidden' });
    svg.append(cursor);
    svg.addEventListener('pointermove', (e) => {
      const i = Math.floor((e.clientX - svg.getBoundingClientRect().left - izq) / banda);
      const d = datos[i];
      if (!d) return;
      cursor.setAttribute('x', String(izq + banda * i));
      cursor.setAttribute('visibility', 'visible');
      lectura.textContent = `${mesLargo(d.mes)}: ${d.celda.estado === 'publicado' ? `${numero(d.celda.valor)} inscripciones` : ETIQUETA[d.celda.estado]}`;
    });
    lienzo.replaceChildren(svg);
  });
  return h('div', {}, lectura, lienzo);
}
