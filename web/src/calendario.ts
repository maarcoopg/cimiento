import type { Estado, EstadoDia } from './contrato.ts';
import { h, s } from './dom.ts';
import { fechaLarga, frescura, hoyEnSevilla, instanteLocal, sumarDias } from './formato.ts';
import { t } from './i18n/index.ts';

export type Situacion = EstadoDia | 'antes' | 'sin_noticia' | 'pendiente';

export const SITUACION: Record<Situacion, { nombre: string; detalle: string; trazo: string }> = {
  ok: { ...t.situacion.ok, trazo: 'M4 8.5l3 3 5.5-7' },
  sin_cambios: { ...t.situacion.sin_cambios, trazo: 'M4 6h8M4 10h8' },
  cuarentena: { ...t.situacion.cuarentena, trazo: 'M6 4v8M10 4v8' },
  error: { ...t.situacion.error, trazo: 'M4.5 4.5l7 7M11.5 4.5l-7 7' },
  sin_ejecucion: { ...t.situacion.sin_ejecucion, trazo: 'M5 8h6' },
  sin_noticia: { ...t.situacion.sin_noticia, trazo: 'M8 4v5M8 11.6v.4' },
  pendiente: { ...t.situacion.pendiente, trazo: '' },
  antes: { ...t.situacion.antes, trazo: '' },
};

export const glifo = (x: Situacion) =>
  s('svg', { viewBox: '0 0 16 16', class: 'glifo', 'aria-hidden': 'true' }, s('path', { d: SITUACION[x].trazo }));

export interface Dia {
  fecha: string;
  situacion: Situacion;
}

/** Los 30 días hasta hoy. Un día que falta en el informe se dice; no se da por bueno. */
export function ultimos30(e: Estado, ahora = new Date()): Dia[] {
  const hoy = hoyEnSevilla(ahora);
  const primero = [...e.dias.keys()].sort()[0];
  return Array.from({ length: 30 }, (_, i) => {
    const fecha = sumarDias(hoy, i - 29);
    const dicho = e.dias.get(fecha);
    if (dicho) return { fecha, situacion: dicho };
    if (!primero || fecha < primero) return { fecha, situacion: 'antes' as const };
    return { fecha, situacion: fecha === hoy ? ('pendiente' as const) : ('sin_noticia' as const) };
  });
}

export function pintarFrescura(e: Estado): HTMLElement {
  const caja = h('div', { class: 'frescura' });
  let anterior = '';
  const pintar = () => {
    const f = frescura(e.ultimo_exito, new Date());
    if (f.texto === anterior) return;
    anterior = f.texto;
    caja.classList.toggle('viejo', f.viejo);
    caja.replaceChildren(
      h('p', { class: 'frescura-titulo' }, f.texto),
      h(
        'p',
        {},
        e.ultimo_exito && t.frescura.ultima(instanteLocal(e.ultimo_exito)),
        !f.viejo
          ? t.frescura.enPlazo
          : f.horas !== null && t.frescura.vieja,
      ),
    );
  };
  pintar();
  setInterval(pintar, 60_000);
  return caja;
}

/** Versión compacta para la portada: los 30 días en una línea y su resumen en texto. */
export function tiraDeDias(e: Estado): HTMLElement {
  const dias = ultimos30(e);
  const vividos = dias.filter((d) => d.situacion !== 'antes' && d.situacion !== 'pendiente');
  const buenos = vividos.filter((d) => d.situacion === 'ok' || d.situacion === 'sin_cambios').length;
  return h(
    'div',
    { class: 'tira' },
    h(
      'div',
      { class: 'tira-dias', 'aria-hidden': 'true' },
      ...dias.map((d) =>
        h('span', { class: `dia-${d.situacion}`, title: `${fechaLarga(d.fecha)}: ${SITUACION[d.situacion].nombre}` }),
      ),
    ),
    h(
      'p',
      {},
      t.diasValidos(buenos, vividos.length),
      vividos.length < 29 ? t.desdeElInicio : t.ultimoMes,
    ),
  );
}
