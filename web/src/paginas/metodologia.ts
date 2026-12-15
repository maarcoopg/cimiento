import { rotuloEjemplo } from '../avisos.ts';
import { cargarCiudad } from '../datos.ts';
import { h, hueco } from '../dom.ts';
import { fechaLarga } from '../formato.ts';

rotuloEjemplo();

// El texto no depende de los datos: si la edición no se puede leer, la página sigue completa y esto no aparece.
cargarCiudad()
  .then(({ meta }) =>
    hueco('edicion').replaceChildren(
      h(
        'p',
        {},
        `La edición publicada llega hasta el ${fechaLarga(meta.datos_hasta)} (Collación ${meta.version}, contrato de la fuente ${meta.contrato_fuente}). Declara estas atribuciones:`,
      ),
      h('ul', {}, ...meta.atribuciones.map((a) => h('li', {}, `${a.atribucion} `, h('a', { href: a.licencia_url }, 'Ver licencia')))),
    ),
  )
  .catch(() => undefined);
