import { avisoError, rotuloEjemplo, valor } from '../avisos.ts';
import type { Barrio, Barrios, Celda, Ciudad, MesBarrios } from '../contrato.ts';
import { cargarOro } from '../datos.ts';
import { alAncho, h, hueco, s } from '../dom.ts';
import { fechaLarga, mesLargo, nombreBarrio, numero, plano } from '../formato.ts';
import { porMes, serieLarga, tramaOculta } from '../graficos.ts';
import mapa from '../mapa/barrios.json';

rotuloEjemplo();

const CORTES = [5, 25, 75, 200, 500];
const PRIMERAS = 15;
const trazados = mapa.trazados as Record<string, string>;

interface Fila {
  id: string;
  nombre: string;
  distrito: string;
  buscable: string;
}

/** Un barrio que no está ni publicado ni oculto no es un cero: no hay dato. */
function celdaDe(m: MesBarrios, id: string, campo: 'viviendas' | 'plazas'): Celda {
  const p = m.publicados.get(id);
  if (p) return { estado: 'publicado', valor: p[campo] };
  return { estado: m.suprimidos.has(id) ? 'suprimido' : 'sin_dato' };
}

const tramo = (v: number) => CORTES.findLastIndex((c) => v >= c);
const clase = (c: Celda) => (c.estado === 'publicado' ? `tramo-${tramo(c.valor)}` : `es-${c.estado}`);
const enFrase = (c: Celda) =>
  c.estado === 'publicado' ? `${numero(c.valor)} viviendas` : c.estado === 'suprimido' ? 'valor oculto' : 'sin dato';

function explorador(datos: Barrios, inicial: string): HTMLElement {
  const filas: Fila[] = datos.barrios.map((b: Barrio) => {
    const nombre = b.id === 'sin-barrio' ? 'Sin barrio asignado' : nombreBarrio(b.nombre);
    const distrito = b.distrito ?? 'Sin coordenada útil';
    return { id: b.id, nombre, distrito, buscable: plano(`${nombre} ${distrito}`) };
  });
  const porId = new Map(filas.map((f) => [f.id, f]));
  let mes = datos.meses.find((m) => m.mes === inicial) as MesBarrios;
  let orden: { campo: 'nombre' | 'viviendas' | 'plazas'; signo: 1 | -1 } = { campo: 'viviendas', signo: -1 };
  let busca = '';
  let todas = false;
  let abierto: string | null = null;
  let elegido: string | null = null;

  // ---- mapa
  const pistas = h('p', { class: 'mapa-lectura', 'aria-live': 'polite' });
  const piezas = new Map(
    Object.entries(trazados).map(([id, d]) => [id, s('path', { d, 'data-id': id, 'fill-rule': 'evenodd' })]),
  );
  const trama = tramaOculta('trama-mapa');
  const contorno = s('path', { class: 'contorno', d: '' });
  const svg = s(
    'svg',
    { viewBox: `-4 -4 ${mapa.ancho + 8} ${mapa.alto + 8}`, role: 'img', 'aria-label': 'Mapa de barrios de Sevilla coloreado por número de viviendas turísticas. Los mismos valores están en la tabla.' },
    s('defs', {}, trama),
    ...piezas.values(),
    contorno,
  );
  // En la ciudad entera el centro queda diminuto, y es donde están los barrios más pequeños.
  const vistas = (['Toda la ciudad', 'Centro y Triana'] as const).map((texto, i) =>
    h('button', { type: 'button', 'aria-pressed': String(i === 0), click: () => encuadrar(i) }, texto),
  );
  const entera = svg.getAttribute('viewBox') as string;
  function encuadrar(i: number): void {
    vistas.forEach((b, j) => b.setAttribute('aria-pressed', String(i === j)));
    if (i === 0) {
      svg.setAttribute('viewBox', entera);
      return rayar();
    }
    const cajas = [...piezas].filter(([id]) => /^0[16]-/.test(id)).map(([, p]) => p.getBBox());
    const x = Math.min(...cajas.map((c) => c.x));
    const y = Math.min(...cajas.map((c) => c.y));
    const ancho = Math.max(...cajas.map((c) => c.x + c.width)) - x;
    const alto = Math.max(...cajas.map((c) => c.y + c.height)) - y;
    // Mismas proporciones que la vista entera, para que la página no salte.
    const k = Math.max(ancho / mapa.ancho, alto / mapa.alto) * 1.08;
    const [w, a] = [mapa.ancho * k, mapa.alto * k];
    svg.setAttribute('viewBox', `${x + (ancho - w) / 2} ${y + (alto - a) / 2} ${w} ${a}`);
    rayar();
  }
  /** La trama mantiene el mismo grosor en pantalla sea cual sea el encuadre. */
  function rayar(): void {
    const escala = svg.viewBox.baseVal.width / (svg.clientWidth || mapa.ancho);
    trama.setAttribute('patternTransform', `rotate(45) scale(${escala})`);
  }
  const leer = (id: string | null) => {
    contorno.setAttribute('d', (id && trazados[id]) || '');
    const f = id && porId.get(id);
    if (!f) return pistas.replaceChildren('Elige un barrio en el mapa o en la tabla.');
    pistas.replaceChildren(
      h('strong', {}, f.nombre),
      `: ${enFrase(celdaDe(mes, f.id, 'viviendas'))}. `,
      h('button', { type: 'button', class: 'enlace', click: () => irAFila(f.id) }, 'Ver en la tabla'),
    );
  };
  const idDe = (e: Event) => (e.target as Element).getAttribute?.('data-id') ?? null;
  svg.addEventListener('pointerover', (e) => e.pointerType === 'mouse' && idDe(e) && leer(idDe(e)));
  svg.addEventListener('pointerleave', () => leer(elegido));
  svg.addEventListener('click', (e) => {
    elegido = idDe(e);
    leer(elegido);
  });
  const leyenda = h(
    'ul',
    { class: 'leyenda' },
    ...CORTES.map((c, i) => {
      const sig = CORTES[i + 1];
      return h('li', {}, h('span', { class: `muestra tramo-${i}` }), sig ? `${c} a ${sig - 1}` : `${c} o más`);
    }),
    h('li', {}, h('span', { class: 'muestra es-suprimido' }), 'Oculto'),
    h('li', {}, h('span', { class: 'muestra es-sin_dato' }), 'Sin dato'),
  );

  // ---- tabla
  const cuerpo = h('tbody');
  const recuento = h('p', { class: 'recuento', role: 'status' });
  const mas = h('button', { type: 'button', class: 'boton', click: () => ((todas = !todas), pintarTabla()) });
  const cabeceras = (['nombre', 'viviendas', 'plazas'] as const).map((campo) => {
    const texto = { nombre: 'Barrio', viviendas: 'Viviendas', plazas: 'Plazas' }[campo];
    const th = h(
      'th',
      { scope: 'col', class: campo === 'nombre' ? null : 'num' },
      h(
        'button',
        {
          type: 'button',
          click: () => {
            orden = { campo, signo: orden.campo === campo ? (-orden.signo as 1 | -1) : campo === 'nombre' ? 1 : -1 };
            pintarTabla();
          },
        },
        texto,
        s('svg', { viewBox: '0 0 10 12', class: 'flecha', 'aria-hidden': 'true' }, s('path', { d: 'M5 1v10M1.5 7.5L5 11l3.5-3.5' })),
      ),
    );
    return { campo, th };
  });

  function detalle(f: Fila): HTMLElement {
    const serie = datos.meses.map((m) => ({ mes: m.mes, celda: celdaDe(m, f.id, 'viviendas'), provisional: m.provisional }));
    return h(
      'tr',
      { class: 'detalle', id: `detalle-${f.id}` },
      h(
        'td',
        { colspan: 3 },
        h('p', {}, `${f.nombre}: viviendas en la última copia de cada mes`),
        porMes(serie, { alto: 160 }),
        datos.meses.length < 6 && h('p', { class: 'nota' }, 'Hay muy pocos meses para hablar de una evolución.'),
      ),
    );
  }

  function pintarTabla(): void {
    const { campo, signo } = orden;
    const v = (f: Fila, c: 'viviendas' | 'plazas') => {
      const x = celdaDe(mes, f.id, c);
      return x.estado === 'publicado' ? x.valor : null;
    };
    const alfabeto = (a: Fila, b: Fila) => a.nombre.localeCompare(b.nombre, 'es');
    // Lo que no tiene valor va siempre al final: colocarlo entre los números insinuaría cuánto es.
    const ordenadas = filas
      .filter((f) => f.buscable.includes(busca))
      .sort((a, b) => {
        if (campo === 'nombre') return signo * alfabeto(a, b);
        const [x, y] = [v(a, campo), v(b, campo)];
        if (x === null || y === null) return x === y ? alfabeto(a, b) : x === null ? 1 : -1;
        return signo * (x - y) || alfabeto(a, b);
      });
    const max = Math.max(1, ...[...mes.publicados.values()].map((p) => p.viviendas));
    const visibles = todas || busca ? ordenadas : ordenadas.slice(0, PRIMERAS);
    for (const c of cabeceras) {
      c.th.setAttribute('aria-sort', c.campo !== campo ? 'none' : signo === 1 ? 'ascending' : 'descending');
    }
    cuerpo.replaceChildren(
      ...visibles.flatMap((f) => {
        const viviendas = celdaDe(mes, f.id, 'viviendas');
        const barra = h('span', { class: 'barra-fila' });
        if (viviendas.estado === 'publicado') barra.style.setProperty('--parte', String(viviendas.valor / max));
        const fila = h(
          'tr',
          { id: `fila-${f.id}`, pointerenter: (e: PointerEvent) => e.pointerType === 'mouse' && leer(f.id) },
          h(
            'th',
            { scope: 'row' },
            h(
              'button',
              {
                type: 'button',
                class: 'abre',
                'aria-expanded': String(abierto === f.id),
                'aria-controls': abierto === f.id ? `detalle-${f.id}` : null,
                click: () => {
                  abierto = abierto === f.id ? null : f.id;
                  elegido = f.id;
                  leer(f.id);
                  pintarTabla();
                  document.querySelector<HTMLElement>(`#fila-${f.id} .abre`)?.focus({ preventScroll: true });
                },
              },
              f.nombre,
            ),
            h('span', { class: 'distrito' }, f.distrito),
          ),
          h('td', { class: 'num con-barra' }, valor(viviendas), viviendas.estado === 'publicado' && barra),
          h('td', { class: 'num' }, valor(celdaDe(mes, f.id, 'plazas'))),
        );
        return abierto === f.id ? [fila, detalle(f)] : [fila];
      }),
    );
    recuento.textContent = !ordenadas.length
      ? 'Ningún barrio ni distrito coincide con la búsqueda.'
      : `${visibles.length === ordenadas.length ? '' : `${visibles.length} de `}${ordenadas.length} ${ordenadas.length === 1 ? 'resultado' : busca ? 'resultados' : 'filas'}`;
    mas.hidden = !!busca || ordenadas.length <= PRIMERAS;
    mas.textContent = todas ? `Ver solo ${PRIMERAS}` : `Ver las ${ordenadas.length} filas`;
  }

  const buscador = h('input', {
    type: 'search',
    id: 'buscar',
    autocomplete: 'off',
    input: () => {
      busca = plano(buscador.value.trim());
      pintarTabla();
    },
  });

  function irAFila(id: string): void {
    busca = '';
    buscador.value = '';
    todas = true;
    abierto = elegido = id;
    pintarTabla();
    const fila = document.getElementById(`fila-${id}`);
    const suave = !matchMedia('(prefers-reduced-motion: reduce)').matches;
    fila?.scrollIntoView({ block: 'center', behavior: suave ? 'smooth' : 'auto' });
    fila?.querySelector<HTMLElement>('.abre')?.focus({ preventScroll: true });
  }

  function pintarMes(): void {
    for (const [id, p] of piezas) p.setAttribute('class', clase(celdaDe(mes, id, 'viviendas')));
    leer(elegido);
    pintarTabla();
  }

  const selector =
    datos.meses.length > 1 &&
    h(
      'label',
      { class: 'campo' },
      'Mes',
      h(
        'select',
        {
          change: (e: Event) => {
            mes = datos.meses.find((m) => m.mes === (e.target as HTMLSelectElement).value) as MesBarrios;
            pintarMes();
          },
        },
        ...[...datos.meses].reverse().map((m) =>
          h('option', { value: m.mes, selected: m === mes }, mesLargo(m.mes), m.estado === 'sin_dato' ? ' (sin dato)' : m.provisional ? ' (provisional)' : ''),
        ),
      ),
    );

  const caja = h(
    'div',
    { class: 'explorador' },
    h('div', { class: 'mapa' }, h('div', { class: 'vistas', role: 'group', 'aria-label': 'Encuadre del mapa' }, ...vistas), svg, pistas, leyenda),
    h(
      'div',
      { class: 'tabla' },
      h('div', { class: 'controles' }, h('label', { class: 'campo crece', for: 'buscar' }, 'Buscar barrio o distrito', buscador), selector),
      recuento,
      h(
        'table',
        { class: 'datos' },
        h('caption', { class: 'solo-lectores' }, 'Viviendas y plazas turísticas por barrio. Cada nombre abre sus valores por mes.'),
        h('thead', {}, h('tr', {}, ...cabeceras.map((c) => c.th))),
        cuerpo,
      ),
      mas,
      h(
        'p',
        { class: 'nota' },
        'Los valores ocultos son menores de 5, incluido el cero, o protegen a otro que lo es. ',
        h('a', { href: '/metodologia#valores-ocultos' }, 'Por qué se ocultan'),
      ),
    ),
  );
  alAncho(caja, rayar);
  pintarMes();
  return caja;
}

function observada({ meses }: Ciudad): HTMLElement {
  const datos = meses.map((m) => ({ mes: m.mes, celda: m.viviendas, provisional: m.provisional }));
  const conDato = meses.filter((m) => m.estado === 'con_dato').length;
  const columnas = [
    ['Viviendas', 'viviendas', ''],
    ['Plazas', 'plazas', ''],
    ['Con barrio', 'pct_con_barrio', ' %'],
    ['Altas observadas', 'altas_observadas', ''],
    ['Bajas inferidas', 'bajas_inferidas', ''],
    ['Ausencias sin confirmar', 'ausentes_provisionales', ''],
  ] as const;
  return h(
    'div',
    {},
    conDato < 6 &&
      h(
        'p',
        { class: 'aviso' },
        h('strong', {}, conDato === 1 ? 'Solo hay un mes observado. ' : `Solo hay ${conDato} meses observados. `),
        'Es pronto para hablar de tendencias. Los huecos del gráfico son los meses que faltan por llegar o sin dato.',
      ),
    h('h3', {}, 'Viviendas en la última copia de cada mes'),
    porMes(datos),
    h(
      'ul',
      { class: 'leyenda' },
      h('li', {}, h('span', { class: 'muestra barra-llena' }), 'Mes cerrado'),
      h('li', {}, h('span', { class: 'muestra barra-hueca' }), 'Provisional'),
      h('li', {}, h('span', { class: 'muestra es-suprimido' }), 'Oculto'),
      h('li', {}, h('span', { class: 'muestra es-sin_dato' }), 'Sin dato'),
    ),
    h('h3', {}, 'Movimientos'),
    h(
      'p',
      {},
      'Una baja inferida es una vivienda que falta en tres observaciones seguidas. No es una baja comunicada por el registro. ',
      h('a', { href: '/metodologia#baja-inferida' }, 'Cómo se infiere'),
    ),
    h('p', { class: 'pista' }, 'La tabla sigue hacia la derecha: deslízala para ver altas y bajas.'),
    h(
      'div',
      { class: 'desplaza', tabindex: 0, role: 'region', 'aria-label': 'Tabla de la ciudad por mes' },
      h(
        'table',
        { class: 'datos ancha' },
        h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Mes'), ...columnas.map(([t]) => h('th', { scope: 'col', class: 'num' }, t)))),
        h(
          'tbody',
          {},
          ...[...meses].reverse().map((m) =>
            h(
              'tr',
              {},
              h(
                'th',
                { scope: 'row' },
                mesLargo(m.mes),
                h(
                  'span',
                  { class: 'distrito' },
                  [
                    `${m.dias_observados} ${m.dias_observados === 1 ? 'día observado' : 'días observados'}`,
                    m.provisional && 'provisional',
                    m.parcial && 'mes parcial',
                  ]
                    .filter(Boolean)
                    .join(', '),
                ),
              ),
              ...columnas.map(([, campo, sufijo]) => h('td', { class: 'num' }, valor(m[campo], sufijo))),
            ),
          ),
        ),
      ),
    ),
    h(
      'p',
      { class: 'nota' },
      '«No aplica»: con las copias que hay, ese movimiento todavía no puede existir. «Oculto»: es menor de 5 o protege a otro valor.',
    ),
  );
}

function registral({ inscripciones }: Ciudad): HTMLElement {
  const { meses, fecha_observacion } = inscripciones;
  if (!meses.length) return h('p', {}, 'Esta edición no incluye la serie de inscripciones.');
  const anos = new Map<string, Map<string, Celda>>();
  for (const { mes, celda } of meses) {
    const a = mes.slice(0, 4);
    if (!anos.has(a)) anos.set(a, new Map());
    anos.get(a)?.set(mes.slice(5), celda);
  }
  const doce = Array.from({ length: 12 }, (_, i) => String(i + 1).padStart(2, '0'));
  const inicial = (m: string) => mesLargo(`2026-${m}`).split(' ')[0] ?? m;
  return h(
    'div',
    {},
    h('h3', {}, 'Viviendas inscritas el ' + fechaLarga(fecha_observacion) + ', según su mes de inscripción'),
    serieLarga(meses),
    h(
      'ul',
      { class: 'leyenda' },
      h('li', {}, h('span', { class: 'muestra barra-registral' }), 'Inscripciones de ese mes que siguen en el registro'),
      h('li', {}, h('span', { class: 'muestra es-suprimido' }), 'Oculto (puede ser cero)'),
    ),
    h(
      'details',
      {},
      h('summary', {}, 'Ver los valores en una tabla'),
      h(
        'div',
        { class: 'desplaza', tabindex: 0, role: 'region', 'aria-label': 'Tabla de inscripciones por año y mes' },
        h(
          'table',
          { class: 'datos ancha' },
          h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, 'Año'), ...doce.map((m) => h('th', { scope: 'col', class: 'num' }, h('abbr', { title: inicial(m) }, inicial(m).slice(0, 3)))))),
          h(
            'tbody',
            {},
            ...[...anos].reverse().map(([a, porMesDelAno]) =>
              h(
                'tr',
                {},
                h('th', { scope: 'row' }, a),
                ...doce.map((m) => {
                  const c = porMesDelAno.get(m);
                  return h('td', { class: 'num' }, c ? valor(c) : h('span', { class: 'solo-lectores' }, 'fuera de la serie'));
                }),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

cargarOro()
  .then(({ ciudad, barrios }) => {
    const ultimo = barrios.meses.findLast((m) => m.estado === 'con_dato');
    const contexto = hueco('contexto');
    if (!ultimo?.fecha_observacion) contexto.textContent = 'La edición publicada todavía no tiene ninguna observación válida.';
    else {
      contexto.replaceChildren(
        `Edición de ${mesLargo(ultimo.mes)}, con la copia del ${fechaLarga(ultimo.fecha_observacion)}.`,
        ultimo.provisional && ultimo.parcial
          ? ' Es provisional: el mes sigue abierto y la historia acaba de empezar.'
          : ultimo.provisional
            ? ' Es provisional: el mes sigue abierto.'
            : '',
      );
    }
    const inicial = (ultimo ?? (barrios.meses.at(-1) as MesBarrios)).mes;
    hueco('barrios').replaceChildren(explorador(barrios, inicial));
    hueco('observada').replaceChildren(observada(ciudad));
    hueco('registro').replaceChildren(registral(ciudad));
    hueco('seccion-ciudad').hidden = false;
    hueco('seccion-registral').hidden = false;
  })
  .catch((e: unknown) => {
    hueco('contexto').textContent = 'Ahora mismo no se puede mostrar ninguna cifra.';
    hueco('barrios').replaceChildren(avisoError(e));
  });
