import { avisoError, rotuloEjemplo } from '../avisos.ts';
import { pintarFrescura, tiraDeDias } from '../calendario.ts';
import { cargarCiudad, cargarEstado } from '../datos.ts';
import { h, hueco } from '../dom.ts';
import { fechaLarga, numero } from '../formato.ts';
import { t } from '../i18n/index.ts';

rotuloEjemplo();

cargarCiudad()
  .then(({ ciudad }) => {
    const m = ciudad.meses.findLast((x) => x.estado === 'con_dato');
    if (!m?.fecha_observacion || m.viviendas.estado !== 'publicado') {
      hueco('cifra').replaceChildren(h('p', {}, t.inicio.sinTotal));
      return;
    }
    hueco('cifra').replaceChildren(
      h('p', { class: 'cifra-numero' }, numero(m.viviendas.valor)),
      h(
        'p',
        { class: 'cifra-pie' },
        t.inicio.pie(fechaLarga(m.fecha_observacion)),
        m.provisional && t.provisional,
      ),
    );
  })
  .catch((e: unknown) => hueco('cifra').replaceChildren(avisoError(e)));

cargarEstado()
  .then((e) => hueco('frescura').replaceChildren(pintarFrescura(e), tiraDeDias(e)))
  .catch((e: unknown) => hueco('frescura').replaceChildren(avisoError(e)));
