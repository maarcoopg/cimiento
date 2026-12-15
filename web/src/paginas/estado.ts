import { avisoError, rotuloEjemplo } from '../avisos.ts';
import { glifo, pintarFrescura, SITUACION, ultimos30, type Situacion } from '../calendario.ts';
import type { Estado } from '../contrato.ts';
import { cargarEstado } from '../datos.ts';
import { h, hueco } from '../dom.ts';
import { fechaLarga, instanteLocal, mesLargo, numero } from '../formato.ts';

rotuloEjemplo();

const SEMANA = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'];

function calendario(e: Estado): HTMLElement {
  const dias = ultimos30(e);
  const primero = [...e.dias.keys()].sort()[0];
  const diaSemana = (f: string) => (new Date(`${f}T00:00:00Z`).getUTCDay() + 6) % 7;
  const celdas = [...Array.from({ length: diaSemana(dias[0]?.fecha ?? '') }, () => null), ...dias];
  while (celdas.length % 7) celdas.push(null);
  const presentes = new Set<Situacion>(dias.map((d) => d.situacion));
  const semana = (d: (typeof celdas)[number]) =>
    d
      ? h(
          'td',
          { class: `dia-${d.situacion}`, title: `${fechaLarga(d.fecha)}: ${SITUACION[d.situacion].nombre}` },
          h('time', { datetime: d.fecha }, Number(d.fecha.slice(8))),
          glifo(d.situacion),
          h('span', { class: 'solo-lectores' }, ` ${SITUACION[d.situacion].nombre}`),
        )
      : h('td', { class: 'fuera' });
  return h(
    'section',
    { class: 'seccion', 'aria-labelledby': 'dias' },
    h('h2', { id: 'dias' }, 'Los últimos 30 días'),
    primero &&
      presentes.has('antes') &&
      h('p', { class: 'entradilla' }, `Hay registro desde el ${fechaLarga(primero)}. El calendario se irá llenando.`),
    h(
      'div',
      { class: 'calendario-caja' },
      h(
        'table',
        { class: 'calendario' },
        h('caption', { class: 'solo-lectores' }, 'Resultado de la captura de cada día'),
        h('thead', {}, h('tr', {}, ...SEMANA.map((d) => h('th', { scope: 'col' }, h('abbr', { title: d }, d.slice(0, 2)))))),
        h(
          'tbody',
          {},
          ...Array.from({ length: celdas.length / 7 }, (_, f) => h('tr', {}, ...celdas.slice(f * 7, f * 7 + 7).map(semana))),
        ),
      ),
      h(
        'ul',
        { class: 'leyenda-dias' },
        ...(Object.keys(SITUACION) as Situacion[])
          .filter((k) => presentes.has(k) || ['ok', 'sin_cambios', 'cuarentena', 'error'].includes(k))
          .map((k) =>
            h(
              'li',
              {},
              h('span', { class: `muestra dia-${k}` }, glifo(k)),
              h('span', {}, h('strong', {}, SITUACION[k].nombre), `: ${SITUACION[k].detalle}.`),
            ),
          ),
      ),
    ),
  );
}

function calidad({ calidad: c }: Estado): HTMLElement {
  const frase = !(c.pasados + c.avisos + c.fallos)
    ? 'La última ejecución no informa de ningún control.'
    : c.fallos
      ? 'Hay controles que no se cumplen.'
      : c.avisos
        ? 'Los controles obligatorios se cumplen. Los avisos se revisan, pero no detienen la tubería.'
        : 'Todos los controles se cumplen.';
  const ficha = (nombre: string, n: number, clase: string) =>
    h('div', { class: n ? clase : 'nada' }, h('dt', {}, nombre), h('dd', {}, numero(n)));
  return h(
    'section',
    { 'aria-labelledby': 'calidad' },
    h('h2', { id: 'calidad' }, 'Controles de calidad'),
    h('p', {}, frase),
    h('dl', { class: 'fichas' }, ficha('Pasados', c.pasados, 'bien'), ficha('Avisos', c.avisos, 'ojo'), ficha('Fallos', c.fallos, 'mal')),
  );
}

function versiones(e: Estado): HTMLElement {
  const sha = e.versiones.codigo_sha;
  const { edicion, provisional } = e.oro;
  const nombre = !edicion ? 'Ninguna todavía' : /^\d{4}-(0[1-9]|1[0-2])$/.test(edicion) ? mesLargo(edicion) : edicion;
  const fila = (que: string, ...valor: (Node | string | false)[]) => h('div', {}, h('dt', {}, que), h('dd', {}, ...valor));
  return h(
    'section',
    { 'aria-labelledby': 'versiones' },
    h('h2', { id: 'versiones' }, 'Versiones'),
    h(
      'dl',
      { class: 'ficha' },
      fila('Fecha de la fuente', e.fecha_fuente ? fechaLarga(e.fecha_fuente) : 'No la declara'),
      fila('Edición publicada', nombre, !!edicion && provisional && ' (provisional)'),
      fila('Versión de Collación', e.versiones.collacion),
      fila('Código', h('a', { href: `https://github.com/maarcoopg/collacion/commit/${sha}` }, sha.slice(0, 7))),
      fila('Informe generado', instanteLocal(e.generado)),
    ),
  );
}

cargarEstado()
  .then((e) =>
    hueco('estado').replaceChildren(
      pintarFrescura(e),
      calendario(e),
      h('div', { class: 'seccion dos' }, calidad(e), versiones(e)),
    ),
  )
  .catch((e: unknown) => hueco('estado').replaceChildren(avisoError(e)));
