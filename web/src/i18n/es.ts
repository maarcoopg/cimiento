const numeroDias = (n: number) => (n === 1 ? 'día' : 'días');

/** Textos que pinta el navegador. El inglés (`en.ts`) tiene que tener exactamente las mismas claves. */
export const es = {
  local: 'es-ES',
  /** Prefijo de las rutas de este idioma. */
  base: '',

  errores: {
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
  },
  errorFichero: (fichero: string) => ` Fichero: ${fichero}.`,
  reintentar: 'Volver a intentarlo',
  ejemplo: 'Datos de ejemplo, sintéticos. Ninguna cifra es real.',

  sinValor: {
    suprimido: { nombre: 'Oculto', motivo: 'No se publica: son menos de 5, o permitiría deducir otro valor que sí es menor de 5.' },
    sin_dato: { nombre: 'Sin dato', motivo: 'No hubo ninguna observación válida ese mes.' },
    no_aplica: { nombre: 'No aplica', motivo: 'Con las observaciones que hay, todavía no puede existir un movimiento de este tipo.' },
  },
  etiqueta: { suprimido: 'oculto', sin_dato: 'sin dato', no_aplica: 'no aplica' },
  provisional: ' (provisional)',

  situacion: {
    ok: { nombre: 'Correcta', detalle: 'copia nueva archivada' },
    sin_cambios: { nombre: 'Sin cambios', detalle: 'la fuente publicó lo mismo que en la copia anterior' },
    cuarentena: { nombre: 'Cuarentena', detalle: 'copia sospechosa, apartada hasta revisarla' },
    error: { nombre: 'Error', detalle: 'la captura falló' },
    sin_ejecucion: { nombre: 'Sin ejecución', detalle: 'ese día no llegó a lanzarse' },
    sin_noticia: { nombre: 'Sin noticias', detalle: 'el informe de estado no llega hasta ese día' },
    pendiente: { nombre: 'Hoy, pendiente', detalle: 'todavía no consta la captura de hoy' },
    antes: { nombre: 'Antes del inicio', detalle: 'el informe no cubre ese día' },
  },

  frescura: {
    ninguna: 'Sin ninguna captura correcta todavía',
    reloj: 'No se puede calcular: la hora de este equipo y la de los datos no concuerdan',
    menosDeUnaHora: 'Datos de hace menos de una hora',
    horas: (n: number) => `Datos de hace ${n} ${n === 1 ? 'hora' : 'horas'}`,
    dias: (n: number) => `Datos de hace ${n} días`,
    ultima: (cuando: string) => `Última captura correcta: ${cuando}. `,
    enPlazo: 'En plazo: se avisa a partir de 36 horas.',
    vieja: 'Han pasado más de 36 horas sin una captura correcta. Lo publicado es lo último válido y puede estar desfasado.',
  },
  diasValidos: (buenos: number, total: number) => `${buenos} de ${total} ${numeroDias(total)} con captura válida`,
  desdeElInicio: ' desde que empezó la historia.',
  ultimoMes: ' en el último mes.',

  grafico: {
    viviendas: (n: string) => `${n} viviendas`,
    lectura: 'Pasa por el gráfico para leer cada mes.',
    inscripciones: (desde: string, hasta: string) =>
      `Inscripciones por mes, de ${desde} a ${hasta}. Los valores están en la tabla de debajo.`,
    inscritas: (n: string) => `${n} inscripciones`,
  },

  inicio: {
    sinTotal: 'La última edición no publica el total de la ciudad.',
    pie: (fecha: string) => `viviendas turísticas inscritas en Sevilla capital el ${fecha}`,
  },

  barrios: {
    valorOculto: 'valor oculto',
    sinDato: 'sin dato',
    sinBarrio: 'Sin barrio asignado',
    sinCoordenada: 'Sin coordenada útil',
    mapa: 'Mapa de barrios de Sevilla coloreado por número de viviendas turísticas. Los mismos valores están en la tabla.',
    encuadre: 'Encuadre del mapa',
    todaLaCiudad: 'Toda la ciudad',
    centro: 'Centro y Triana',
    elige: 'Elige un barrio en el mapa o en la tabla.',
    verEnTabla: 'Ver en la tabla',
    tramo: (desde: number, hasta: number) => `${desde} a ${hasta}`,
    tramoFinal: (desde: number) => `${desde} o más`,
    columnas: { nombre: 'Barrio', viviendas: 'Viviendas', plazas: 'Plazas' },
    detalle: (barrio: string) => `${barrio}: viviendas en la última copia de cada mes`,
    pocosMeses: 'Hay muy pocos meses para hablar de una evolución.',
    sinResultados: 'Ningún barrio ni distrito coincide con la búsqueda.',
    recuento: (visibles: number, total: number, buscando: boolean) =>
      `${visibles === total ? '' : `${visibles} de `}${total} ${total === 1 ? 'resultado' : buscando ? 'resultados' : 'filas'}`,
    verSolo: (n: number) => `Ver solo ${n}`,
    verTodas: (n: number) => `Ver las ${n} filas`,
    mes: 'Mes',
    mesSinDato: ' (sin dato)',
    buscar: 'Buscar barrio o distrito',
    tabla: 'Viviendas y plazas turísticas por barrio. Cada nombre abre sus valores por mes.',
    notaOcultos: 'Los valores ocultos son menores de 5, incluido el cero, o protegen a otro que lo es. ',
    porQueOcultos: 'Por qué se ocultan',
    sinObservacion: 'La edición publicada todavía no tiene ninguna observación válida.',
    edicion: (mes: string, fecha: string) => `Edición de ${mes}, con la copia del ${fecha}.`,
    provisionalInicio: ' Es provisional: el mes sigue abierto y la historia acaba de empezar.',
    provisionalAbierto: ' Es provisional: el mes sigue abierto.',
    sinCifras: 'Ahora mismo no se puede mostrar ninguna cifra.',
  },

  ciudad: {
    columnas: {
      viviendas: 'Viviendas',
      plazas: 'Plazas',
      pct_con_barrio: 'Con barrio',
      altas_observadas: 'Altas observadas',
      bajas_inferidas: 'Bajas inferidas',
      ausentes_provisionales: 'Ausencias sin confirmar',
    },
    porCiento: ' %',
    pocosMeses: (n: number) => (n === 1 ? 'Solo hay un mes observado. ' : `Solo hay ${n} meses observados. `),
    pronto: 'Es pronto para hablar de tendencias. Los huecos del gráfico son los meses que faltan por llegar o sin dato.',
    grafico: 'Viviendas en la última copia de cada mes',
    mesCerrado: 'Mes cerrado',
    provisional: 'Provisional',
    movimientos: 'Movimientos',
    queEsBaja: 'Una baja inferida es una vivienda que falta en tres observaciones seguidas. No es una baja comunicada por el registro. ',
    comoSeInfiere: 'Cómo se infiere',
    desliza: 'La tabla sigue hacia la derecha: deslízala para ver altas y bajas.',
    tabla: 'Tabla de la ciudad por mes',
    mes: 'Mes',
    diasObservados: (n: number) => `${n} ${n === 1 ? 'día observado' : 'días observados'}`,
    mesProvisional: 'provisional',
    mesParcial: 'mes parcial',
    nota: '«No aplica»: con las copias que hay, ese movimiento todavía no puede existir. «Oculto»: es menor de 5 o protege a otro valor.',
  },

  registral: {
    sinSerie: 'Esta edición no incluye la serie de inscripciones.',
    titulo: (fecha: string) => `Viviendas inscritas el ${fecha}, según su mes de inscripción`,
    siguen: 'Inscripciones de ese mes que siguen en el registro',
    oculto: 'Oculto (puede ser cero)',
    verTabla: 'Ver los valores en una tabla',
    tabla: 'Tabla de inscripciones por año y mes',
    ano: 'Año',
    fuera: 'fuera de la serie',
  },

  estado: {
    semana: ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo'],
    dias: 'Los últimos 30 días',
    desde: (fecha: string) => `Hay registro desde el ${fecha}. El calendario se irá llenando.`,
    tabla: 'Resultado de la captura de cada día',
    calidad: 'Controles de calidad',
    sinControles: 'La última ejecución no informa de ningún control.',
    conFallos: 'Hay controles que no se cumplen.',
    conAvisos: 'Los controles obligatorios se cumplen. Los avisos se revisan, pero no detienen la tubería.',
    todoBien: 'Todos los controles se cumplen.',
    pasados: 'Pasados',
    avisos: 'Avisos',
    fallos: 'Fallos',
    versiones: 'Versiones',
    sinEdicion: 'Ninguna todavía',
    fechaFuente: 'Fecha de la fuente',
    noDeclarada: 'No la declara',
    edicion: 'Edición publicada',
    version: 'Versión de Collación',
    codigo: 'Código',
    generado: 'Informe generado',
  },

  metodologia: {
    edicion: (fecha: string, version: string, contrato: number) =>
      `La edición publicada llega hasta el ${fecha} (Collación ${version}, contrato de la fuente ${contrato}). Declara estas atribuciones:`,
    verLicencia: 'Ver licencia',
    /** Las atribuciones vienen en español en `meta.json`. */
    atribucion: (texto: string): string => texto,
    licenciaUrl: (url: string): string => url,
  },
};

export type Textos = typeof es;
