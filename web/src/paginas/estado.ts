import { avisoError, rotuloEjemplo } from '../avisos.ts';
import { glifo, pintarFrescura, SITUACION, ultimos30, type Situacion } from '../calendario.ts';
import type { Estado } from '../contrato.ts';
import { cargarEstado } from '../datos.ts';
import { h, hueco } from '../dom.ts';
import { fechaLarga, instanteLocal, mesLargo, numero } from '../formato.ts';
import { t } from '../i18n/index.ts';

rotuloEjemplo();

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
    h('h2', { id: 'dias' }, t.estado.dias),
    primero &&
      presentes.has('antes') &&
      h('p', { class: 'entradilla' }, t.estado.desde(fechaLarga(primero))),
    h(
      'div',
      { class: 'calendario-caja' },
      h(
        'table',
        { class: 'calendario' },
        h('caption', { class: 'solo-lectores' }, t.estado.tabla),
        h('thead', {}, h('tr', {}, ...t.estado.semana.map((d) => h('th', { scope: 'col' }, h('abbr', { title: d }, d.slice(0, 2)))))),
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
    ? t.estado.sinControles
    : c.fallos
      ? t.estado.conFallos
      : c.avisos
        ? t.estado.conAvisos
        : t.estado.todoBien;
  const ficha = (nombre: string, n: number, clase: string) =>
    h('div', { class: n ? clase : 'nada' }, h('dt', {}, nombre), h('dd', {}, numero(n)));
  return h(
    'section',
    { 'aria-labelledby': 'calidad' },
    h('h2', { id: 'calidad' }, t.estado.calidad),
    h('p', {}, frase),
    h('dl', { class: 'fichas' }, ficha(t.estado.pasados, c.pasados, 'bien'), ficha(t.estado.avisos, c.avisos, 'ojo'), ficha(t.estado.fallos, c.fallos, 'mal')),
  );
}

function versiones(e: Estado): HTMLElement {
  const sha = e.versiones.codigo_sha;
  const { edicion, provisional } = e.oro;
  const nombre = !edicion ? t.estado.sinEdicion : /^\d{4}-(0[1-9]|1[0-2])$/.test(edicion) ? mesLargo(edicion) : edicion;
  const fila = (que: string, ...valor: (Node | string | false)[]) => h('div', {}, h('dt', {}, que), h('dd', {}, ...valor));
  return h(
    'section',
    { 'aria-labelledby': 'versiones' },
    h('h2', { id: 'versiones' }, t.estado.versiones),
    h(
      'dl',
      { class: 'ficha' },
      fila(t.estado.fechaFuente, e.fecha_fuente ? fechaLarga(e.fecha_fuente) : t.estado.noDeclarada),
      fila(t.estado.edicion, nombre, !!edicion && provisional && t.provisional),
      fila(t.estado.version, e.versiones.collacion),
      fila(t.estado.codigo, h('a', { href: `https://github.com/maarcoopg/collacion/commit/${sha}` }, sha.slice(0, 7))),
      fila(t.estado.generado, instanteLocal(e.generado)),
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
