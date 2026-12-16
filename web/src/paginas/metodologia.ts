import { rotuloEjemplo } from '../avisos.ts';
import { cargarCiudad } from '../datos.ts';
import { h, hueco } from '../dom.ts';
import { fechaLarga } from '../formato.ts';
import { t } from '../i18n/index.ts';

rotuloEjemplo();

// El texto no depende de los datos: si la edición no se puede leer, la página sigue completa y esto no aparece.
cargarCiudad()
  .then(({ meta }) =>
    hueco('edicion').replaceChildren(
      h(
        'p',
        {},
        t.metodologia.edicion(fechaLarga(meta.datos_hasta), meta.version, meta.contrato_fuente),
      ),
      h('ul', {}, ...meta.atribuciones.map((a) => h('li', {}, `${t.metodologia.atribucion(a.atribucion)} `, h('a', { href: t.metodologia.licenciaUrl(a.licencia_url) }, t.metodologia.verLicencia)))),
    ),
  )
  .catch(() => undefined);
