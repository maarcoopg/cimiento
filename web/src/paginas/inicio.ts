import { avisoError, rotuloEjemplo } from '../avisos.ts';
import { pintarFrescura, tiraDeDias } from '../calendario.ts';
import { cargarCiudad, cargarEstado } from '../datos.ts';
import { h, hueco } from '../dom.ts';
import { fechaLarga, numero } from '../formato.ts';

rotuloEjemplo();

cargarCiudad()
  .then(({ ciudad }) => {
    const m = ciudad.meses.findLast((x) => x.estado === 'con_dato');
    if (!m?.fecha_observacion || m.viviendas.estado !== 'publicado') {
      hueco('cifra').replaceChildren(h('p', {}, 'La última edición no publica el total de la ciudad.'));
      return;
    }
    hueco('cifra').replaceChildren(
      h('p', { class: 'cifra-numero' }, numero(m.viviendas.valor)),
      h(
        'p',
        { class: 'cifra-pie' },
        `viviendas turísticas inscritas en Sevilla capital el ${fechaLarga(m.fecha_observacion)}`,
        m.provisional && ' (provisional)',
      ),
    );
  })
  .catch((e: unknown) => hueco('cifra').replaceChildren(avisoError(e)));

cargarEstado()
  .then((e) => hueco('frescura').replaceChildren(pintarFrescura(e), tiraDeDias(e)))
  .catch((e: unknown) => hueco('frescura').replaceChildren(avisoError(e)));
