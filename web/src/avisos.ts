import type { Celda } from './contrato.ts';
import { EJEMPLO, ErrorDatos } from './datos.ts';
import { h } from './dom.ts';
import { numero } from './formato.ts';
import { t } from './i18n/index.ts';

export function avisoError(e: unknown): HTMLElement {
  const conocido = e instanceof ErrorDatos ? e : null;
  if (!conocido) console.error(e);
  const { titulo, detalle } = t.errores[conocido?.motivo ?? 'invalido'];
  return h(
    'div',
    { class: 'fallo', role: 'alert' },
    h('p', { class: 'fallo-titulo' }, titulo),
    h('p', {}, detalle, conocido && t.errorFichero(conocido.fichero)),
    h('button', { type: 'button', class: 'boton', click: () => location.reload() }, t.reintentar),
  );
}

export function rotuloEjemplo(): void {
  if (!EJEMPLO) return;
  document.body.prepend(h('p', { class: 'ejemplo' }, t.ejemplo));
}

/** Un valor o el motivo por el que no lo hay. Cada motivo tiene su trama y su palabra; un cero es un cero. */
export function valor(c: Celda, sufijo = ''): HTMLElement {
  if (c.estado === 'publicado') return h('span', { class: 'valor' }, numero(c.valor), sufijo);
  const { nombre, motivo } = t.sinValor[c.estado];
  return h('span', { class: `sin-valor es-${c.estado}`, title: motivo }, nombre);
}
