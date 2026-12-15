import type { Celda } from './contrato.ts';
import { EJEMPLO, ErrorDatos, type Motivo } from './datos.ts';
import { h } from './dom.ts';
import { numero } from './formato.ts';

const TEXTOS: Record<Motivo, { titulo: string; detalle: string }> = {
  conexion: {
    titulo: 'No se han podido descargar los datos',
    detalle: 'Puede ser la conexión o el servidor de GitHub, donde se alojan. El resto de la página sigue siendo válido.',
  },
  ausente: {
    titulo: 'Todavía no hay datos publicados',
    detalle: 'El fichero aún no existe en el repositorio de datos. En cuanto se publique una edición, aparecerá aquí.',
  },
  invalido: {
    titulo: 'Los datos han llegado dañados',
    detalle: 'El fichero no tiene la forma acordada, así que no se muestra ninguna cifra.',
  },
  mezclado: {
    titulo: 'Se está publicando una edición nueva',
    detalle: 'Los ficheros descargados son de ediciones distintas y no se muestran juntos. Suele resolverse en unos minutos.',
  },
};

export function avisoError(e: unknown): HTMLElement {
  const conocido = e instanceof ErrorDatos ? e : null;
  if (!conocido) console.error(e);
  const { titulo, detalle } = TEXTOS[conocido?.motivo ?? 'invalido'];
  return h(
    'div',
    { class: 'fallo', role: 'alert' },
    h('p', { class: 'fallo-titulo' }, titulo),
    h('p', {}, detalle, conocido && ` Fichero: ${conocido.fichero}.`),
    h('button', { type: 'button', class: 'boton', click: () => location.reload() }, 'Volver a intentarlo'),
  );
}

export function rotuloEjemplo(): void {
  if (!EJEMPLO) return;
  document.body.prepend(h('p', { class: 'ejemplo' }, 'Datos de ejemplo, sintéticos. Ninguna cifra es real.'));
}

const NOMBRES = {
  suprimido: ['Oculto', 'No se publica: son menos de 5, o permitiría deducir otro valor que sí es menor de 5.'],
  sin_dato: ['Sin dato', 'No hubo ninguna observación válida ese mes.'],
  no_aplica: ['No aplica', 'Con las observaciones que hay, todavía no puede existir un movimiento de este tipo.'],
} as const;

/** Un valor o el motivo por el que no lo hay. Cada motivo tiene su trama y su palabra; un cero es un cero. */
export function valor(c: Celda, sufijo = ''): HTMLElement {
  if (c.estado === 'publicado') return h('span', { class: 'valor' }, numero(c.valor), sufijo);
  const [nombre, porque] = NOMBRES[c.estado];
  return h('span', { class: `sin-valor es-${c.estado}`, title: porque }, nombre);
}
