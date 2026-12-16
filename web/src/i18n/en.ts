import type { Textos } from './es.ts';

/** Lo que no se conozca se enseña tal cual llega: mejor en español que sin atribución. */
const ATRIBUCIONES: Record<string, string> = {
  'Registro de Turismo de Andalucía (OpenRTA), Junta de Andalucía, CC BY 4.0. Datos transformados.':
    'Andalusian Tourism Register (OpenRTA), Junta de Andalucía, CC BY 4.0. Transformed data.',
  'Barrios de Sevilla: IDE.SEVILLA, Gerencia de Urbanismo, Ayuntamiento de Sevilla, CC BY 4.0. Datos transformados.':
    'Neighbourhoods of Seville: IDE.SEVILLA, Gerencia de Urbanismo, Ayuntamiento de Sevilla, CC BY 4.0. Transformed data.',
};

export const en: Textos = {
  local: 'en-GB',
  base: '/en',

  errores: {
    conexion: {
      titulo: 'The data could not be downloaded',
      detalle: 'It may be the connection or the GitHub server where the data is hosted. The rest of the page is still valid.',
    },
    ausente: {
      titulo: 'No data has been published yet',
      detalle: 'The file does not exist in the data repository yet. As soon as an edition is published, it will appear here.',
    },
    invalido: {
      titulo: 'The data arrived damaged',
      detalle: 'The file does not have the agreed structure, so no figures are shown.',
    },
    mezclado: {
      titulo: 'A new edition is being published',
      detalle: 'The downloaded files belong to different editions and are not shown together. This usually clears up within a few minutes.',
    },
  },
  errorFichero: (fichero) => ` File: ${fichero}.`,
  reintentar: 'Try again',
  ejemplo: 'Synthetic sample data. None of the figures are real.',

  sinValor: {
    suprimido: { nombre: 'Hidden', motivo: 'Not published: it is below 5, or it would allow another value that is below 5 to be worked out.' },
    sin_dato: { nombre: 'No data', motivo: 'There was no valid observation that month.' },
    no_aplica: { nombre: 'Not applicable', motivo: 'With the observations available so far, a change of this kind cannot exist yet.' },
  },
  etiqueta: { suprimido: 'hidden', sin_dato: 'no data', no_aplica: 'not applicable' },
  provisional: ' (provisional)',

  situacion: {
    ok: { nombre: 'Successful', detalle: 'new copy archived' },
    sin_cambios: { nombre: 'No changes', detalle: 'the source published the same as in the previous copy' },
    cuarentena: { nombre: 'Quarantine', detalle: 'suspicious copy, set aside until it is reviewed' },
    error: { nombre: 'Error', detalle: 'the capture failed' },
    sin_ejecucion: { nombre: 'Not run', detalle: 'the capture was not launched that day' },
    sin_noticia: { nombre: 'No news', detalle: 'the status report does not reach that day' },
    pendiente: { nombre: 'Today, pending', detalle: 'today’s capture has not been recorded yet' },
    antes: { nombre: 'Before the start', detalle: 'the report does not cover that day' },
  },

  frescura: {
    ninguna: 'No successful capture yet',
    reloj: 'Cannot be calculated: the clock on this device and the time in the data do not agree',
    menosDeUnaHora: 'Data from less than an hour ago',
    horas: (n) => `Data from ${n} ${n === 1 ? 'hour' : 'hours'} ago`,
    dias: (n) => `Data from ${n} days ago`,
    ultima: (cuando) => `Last successful capture: ${cuando}. `,
    enPlazo: 'On schedule: a warning appears after 36 hours.',
    vieja: 'More than 36 hours have passed without a successful capture. What is published is the latest valid data and may be out of date.',
  },
  diasValidos: (buenos, total) => `${buenos} of ${total} ${total === 1 ? 'day' : 'days'} with a valid capture`,
  desdeElInicio: ' since the history began.',
  ultimoMes: ' in the last month.',

  grafico: {
    viviendas: (n) => `${n} homes`,
    lectura: 'Move over the chart to read each month.',
    inscripciones: (desde, hasta) => `Registrations per month, from ${desde} to ${hasta}. The values are in the table below.`,
    inscritas: (n) => `${n} registrations`,
  },

  inicio: {
    sinTotal: 'The latest edition does not publish the city total.',
    pie: (fecha) => `tourist rental homes registered in the city of Seville on ${fecha}`,
  },

  barrios: {
    valorOculto: 'hidden value',
    sinDato: 'no data',
    sinBarrio: 'No neighbourhood assigned',
    sinCoordenada: 'No usable coordinates',
    mapa: 'Map of Seville’s neighbourhoods coloured by number of tourist rental homes. The same values are in the table.',
    encuadre: 'Map view',
    todaLaCiudad: 'Whole city',
    centro: 'Centre and Triana',
    elige: 'Choose a neighbourhood on the map or in the table.',
    verEnTabla: 'See in the table',
    tramo: (desde, hasta) => `${desde} to ${hasta}`,
    tramoFinal: (desde) => `${desde} or more`,
    columnas: { nombre: 'Neighbourhood', viviendas: 'Homes', plazas: 'Bed places' },
    detalle: (barrio) => `${barrio}: homes in the last copy of each month`,
    pocosMeses: 'There are too few months to speak of a trend.',
    sinResultados: 'No neighbourhood or district matches the search.',
    recuento: (visibles, total, buscando) =>
      `${visibles === total ? '' : `${visibles} of `}${total} ${total === 1 ? 'result' : buscando ? 'results' : 'rows'}`,
    verSolo: (n) => `Show only ${n}`,
    verTodas: (n) => `Show all ${n} rows`,
    mes: 'Month',
    mesSinDato: ' (no data)',
    buscar: 'Search neighbourhood or district',
    tabla: 'Tourist rental homes and bed places by neighbourhood. Each name opens its monthly values.',
    notaOcultos: 'Hidden values are below 5, including zero, or protect another value that is. ',
    porQueOcultos: 'Why they are hidden',
    sinObservacion: 'The published edition does not have any valid observations yet.',
    edicion: (mes, fecha) => `${mes} edition, based on the copy from ${fecha}.`,
    provisionalInicio: ' It is provisional: the month is still open and the history has only just begun.',
    provisionalAbierto: ' It is provisional: the month is still open.',
    sinCifras: 'No figures can be shown right now.',
  },

  ciudad: {
    columnas: {
      viviendas: 'Homes',
      plazas: 'Bed places',
      pct_con_barrio: 'With neighbourhood',
      altas_observadas: 'Observed additions',
      bajas_inferidas: 'Inferred removals',
      ausentes_provisionales: 'Unconfirmed absences',
    },
    porCiento: '%',
    pocosMeses: (n) => (n === 1 ? 'Only one month has been observed. ' : `Only ${n} months have been observed. `),
    pronto: 'It is too early to speak of trends. The gaps in the chart are months still to come or without data.',
    grafico: 'Homes in the last copy of each month',
    mesCerrado: 'Closed month',
    provisional: 'Provisional',
    movimientos: 'Changes',
    queEsBaja: 'An inferred removal is a home that is missing from three observations in a row. It is not a removal reported by the register. ',
    comoSeInfiere: 'How it is inferred',
    desliza: 'The table continues to the right: swipe it to see additions and removals.',
    tabla: 'City table by month',
    mes: 'Month',
    diasObservados: (n) => `${n} ${n === 1 ? 'day observed' : 'days observed'}`,
    mesProvisional: 'provisional',
    mesParcial: 'partial month',
    nota: '“Not applicable”: with the copies available so far, that change cannot exist yet. “Hidden”: it is below 5 or protects another value.',
  },

  registral: {
    sinSerie: 'This edition does not include the registration series.',
    titulo: (fecha) => `Homes on the register on ${fecha}, by month of registration`,
    siguen: 'Registrations from that month that are still on the register',
    oculto: 'Hidden (may be zero)',
    verTabla: 'See the values in a table',
    tabla: 'Table of registrations by year and month',
    ano: 'Year',
    fuera: 'outside the series',
  },

  estado: {
    semana: ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'],
    dias: 'The last 30 days',
    desde: (fecha) => `Records begin on ${fecha}. The calendar will gradually fill up.`,
    tabla: 'Result of each day’s capture',
    calidad: 'Quality checks',
    sinControles: 'The last run does not report any checks.',
    conFallos: 'Some checks are not met.',
    conAvisos: 'The mandatory checks are met. Warnings are reviewed, but they do not stop the pipeline.',
    todoBien: 'All checks are met.',
    pasados: 'Passed',
    avisos: 'Warnings',
    fallos: 'Failures',
    versiones: 'Versions',
    sinEdicion: 'None yet',
    fechaFuente: 'Source date',
    noDeclarada: 'Not stated by the source',
    edicion: 'Published edition',
    version: 'Collación version',
    codigo: 'Code',
    generado: 'Report generated',
  },

  metodologia: {
    edicion: (fecha, version, contrato) =>
      `The published edition runs up to ${fecha} (Collación ${version}, source contract ${contrato}). It states these attributions:`,
    verLicencia: 'View licence',
    atribucion: (texto) => ATRIBUCIONES[texto] ?? texto,
    licenciaUrl: (url) => url.replace(/\/deed\.es$/, '/deed.en'),
  },
};
