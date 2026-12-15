/** Formas de los cuatro ficheros publicados y comprobación de lo esencial. Nada se pinta sin pasar por aquí. */

export type Celda =
  | { estado: 'publicado'; valor: number }
  | { estado: 'suprimido' | 'sin_dato' | 'no_aplica' };

export interface Mes {
  mes: string;
  estado: 'con_dato' | 'sin_dato';
  fecha_observacion: string | null;
  dias_observados: number;
  dias_desconocidos: number;
  provisional: boolean;
  parcial: boolean;
}
export interface MesCiudad extends Mes {
  bajas_cerradas: boolean;
  viviendas: Celda;
  plazas: Celda;
  pct_con_barrio: Celda;
  altas_observadas: Celda;
  bajas_inferidas: Celda;
  ausentes_provisionales: Celda;
}
export interface Ciudad {
  meses: MesCiudad[];
  inscripciones: { fecha_observacion: string; meses: { mes: string; celda: Celda }[] };
}
export interface Barrio {
  id: string;
  nombre: string;
  distrito: string | null;
}
export interface MesBarrios extends Mes {
  publicados: Map<string, { viviendas: number; plazas: number }>;
  suprimidos: Set<string>;
}
export interface Barrios {
  barrios: Barrio[];
  meses: MesBarrios[];
}
export interface Meta {
  datos_hasta: string;
  version: string;
  contrato_fuente: number;
  atribuciones: { atribucion: string; licencia: string; licencia_url: string }[];
  huellas: Record<'ciudad.json' | 'barrios.json', string>;
}
export const ESTADOS_DIA = ['ok', 'sin_cambios', 'cuarentena', 'error', 'sin_ejecucion'] as const;
export type EstadoDia = (typeof ESTADOS_DIA)[number];
export interface Estado {
  generado: Date;
  ultimo_exito: Date | null;
  fecha_fuente: string | null;
  dias: Map<string, EstadoDia>;
  calidad: { pasados: number; avisos: number; fallos: number };
  versiones: { collacion: string; codigo_sha: string };
  oro: { edicion: string | null; provisional: boolean };
}

export class FormatoInvalido extends Error {}

type Objeto = Record<string, unknown>;
const falla = (donde: string): never => {
  throw new FormatoInvalido(donde);
};
const objeto = (x: unknown, d: string): Objeto =>
  typeof x === 'object' && x !== null && !Array.isArray(x) ? (x as Objeto) : falla(d);
const lista = (x: unknown, d: string): unknown[] => (Array.isArray(x) ? x : falla(d));
const texto = (x: unknown, d: string, forma?: RegExp): string =>
  typeof x === 'string' && x.length <= 400 && (!forma || forma.test(x)) ? x : falla(d);
const entero = (x: unknown, d: string, min = 0): number =>
  typeof x === 'number' && Number.isInteger(x) && x >= min ? x : falla(d);
const booleano = (x: unknown, d: string): boolean => (typeof x === 'boolean' ? x : falla(d));
const uno = <T extends string>(x: unknown, opciones: readonly T[], d: string): T =>
  opciones.includes(x as T) ? (x as T) : falla(d);

const MES = /^\d{4}-(0[1-9]|1[0-2])$/;
const ID = /^(sin-barrio|\d{2}-[a-z0-9-]{1,80})$/;
const fecha = (x: unknown, d: string): string => {
  const t = texto(x, d, /^\d{4}-\d{2}-\d{2}$/);
  const f = new Date(`${t}T00:00:00Z`);
  return !Number.isNaN(f.getTime()) && f.toISOString().startsWith(t) ? t : falla(d);
};
const instante = (x: unknown, d: string): Date => {
  const f = new Date(texto(x, d, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}.*(Z|[+-]\d{2}:\d{2})$/));
  return Number.isNaN(f.getTime()) ? falla(d) : f;
};
const esquema = (o: Objeto, d: string) => {
  if (o.esquema !== 1) falla(`${d}: versión de esquema desconocida`);
};

function celda(x: unknown, d: string, { min = 5, max = Infinity } = {}): Celda {
  const o = objeto(x, d);
  const estado = uno(o.estado, ['publicado', 'suprimido', 'sin_dato', 'no_aplica'] as const, d);
  if (estado !== 'publicado') return 'valor' in o ? falla(`${d}: valor en una celda no publicada`) : { estado };
  const v = o.valor;
  return typeof v === 'number' && v >= min && v <= max ? { estado, valor: v } : falla(d);
}

function mesComun(o: Objeto, d: string): Mes {
  const estado = uno(o.estado, ['con_dato', 'sin_dato'] as const, d);
  const observada = o.fecha_observacion === null ? null : fecha(o.fecha_observacion, d);
  if ((estado === 'con_dato') !== (observada !== null)) falla(`${d}: estado y fecha no concuerdan`);
  return {
    mes: texto(o.mes, d, MES),
    estado,
    fecha_observacion: observada,
    dias_observados: entero(o.dias_observados, d),
    dias_desconocidos: entero(o.dias_desconocidos, d),
    provisional: booleano(o.provisional, d),
    parcial: booleano(o.parcial, d),
  };
}

function enOrden<T extends { mes: string }>(meses: T[], d: string): T[] {
  meses.forEach((m, i) => i > 0 && m.mes <= (meses[i - 1] as T).mes && falla(`${d}: meses desordenados`));
  return meses;
}

export function leerCiudad(x: unknown): Ciudad {
  const o = objeto(x, 'ciudad');
  esquema(o, 'ciudad');
  const meses = lista(o.meses, 'ciudad.meses').map((v, i) => {
    const d = `ciudad.meses[${i}]`;
    const m = objeto(v, d);
    return {
      ...mesComun(m, d),
      bajas_cerradas: booleano(m.bajas_cerradas, d),
      viviendas: celda(m.viviendas, `${d}.viviendas`),
      plazas: celda(m.plazas, `${d}.plazas`, { min: 0 }),
      pct_con_barrio: celda(m.pct_con_barrio, `${d}.pct_con_barrio`, { min: 0, max: 100 }),
      altas_observadas: celda(m.altas_observadas, `${d}.altas_observadas`),
      bajas_inferidas: celda(m.bajas_inferidas, `${d}.bajas_inferidas`),
      ausentes_provisionales: celda(m.ausentes_provisionales, `${d}.ausentes_provisionales`),
    };
  });
  if (!meses.length) falla('ciudad.meses: vacío');
  const r = objeto(o.inscripciones_registrales, 'ciudad.inscripciones_registrales');
  return {
    meses: enOrden(meses, 'ciudad.meses'),
    inscripciones: {
      fecha_observacion: fecha(r.fecha_observacion, 'inscripciones.fecha_observacion'),
      meses: enOrden(
        lista(r.meses, 'inscripciones.meses').map((v, i) => {
          const d = `inscripciones.meses[${i}]`;
          const m = objeto(v, d);
          return { mes: texto(m.mes, d, MES), celda: celda(m, d) };
        }),
        'inscripciones.meses',
      ),
    },
  };
}

export function leerBarrios(x: unknown): Barrios {
  const o = objeto(x, 'barrios');
  esquema(o, 'barrios');
  const barrios = lista(o.barrios, 'barrios.barrios').map((v, i) => {
    const d = `barrios.barrios[${i}]`;
    const b = objeto(v, d);
    return {
      id: texto(b.id, d, ID),
      nombre: texto(b.nombre, d),
      distrito: b.distrito === null ? null : texto(b.distrito, d),
    };
  });
  const conocidos = new Set(barrios.map((b) => b.id));
  if (!barrios.length || conocidos.size !== barrios.length) falla('barrios.barrios: vacío o repetido');
  const meses = lista(o.meses, 'barrios.meses').map((v, i) => {
    const d = `barrios.meses[${i}]`;
    const m = objeto(v, d);
    const publicados = new Map(
      Object.entries(objeto(m.publicados, d)).map(([id, c]) => {
        const b = objeto(c, `${d}.${id}`);
        return [id, { viviendas: entero(b.viviendas, `${d}.${id}`, 5), plazas: entero(b.plazas, `${d}.${id}`) }];
      }),
    );
    const suprimidos = new Set(lista(m.suprimidos, d).map((id) => texto(id, d, ID)));
    for (const id of [...publicados.keys(), ...suprimidos]) if (!conocidos.has(id)) falla(`${d}: barrio desconocido`);
    for (const id of suprimidos) if (publicados.has(id)) falla(`${d}: barrio publicado y suprimido a la vez`);
    return { ...mesComun(m, d), publicados, suprimidos };
  });
  if (!meses.length) falla('barrios.meses: vacío');
  return { barrios, meses: enOrden(meses, 'barrios.meses') };
}

export function leerMeta(x: unknown): Meta {
  const o = objeto(x, 'meta');
  esquema(o, 'meta');
  const ficheros = objeto(o.ficheros, 'meta.ficheros');
  const huella = (n: string) => texto(objeto(ficheros[n], `meta.${n}`).sha256, `meta.${n}`, /^[0-9a-f]{64}$/);
  const versiones = objeto(o.versiones, 'meta.versiones');
  return {
    datos_hasta: fecha(o.datos_hasta, 'meta.datos_hasta'),
    version: texto(versiones.collacion, 'meta.versiones'),
    contrato_fuente: entero(versiones.contrato_fuente, 'meta.versiones'),
    atribuciones: [...lista(o.atribuciones, 'meta.atribuciones'), ...lista(o.cartografias, 'meta.cartografias')].map((v) => {
      const a = objeto(v, 'meta.atribuciones');
      return {
        atribucion: texto(a.atribucion, 'meta.atribuciones'),
        licencia: texto(a.licencia, 'meta.atribuciones'),
        licencia_url: texto(a.licencia_url, 'meta.atribuciones', /^https:\/\/creativecommons\.org\//),
      };
    }),
    huellas: { 'ciudad.json': huella('ciudad.json'), 'barrios.json': huella('barrios.json') },
  };
}

export function leerEstado(x: unknown): Estado {
  const o = objeto(x, 'estado');
  const calidad = objeto(o.calidad, 'estado.calidad');
  const versiones = objeto(o.versiones, 'estado.versiones');
  const oro = objeto(o.oro, 'estado.oro');
  return {
    generado: instante(o.generado_utc, 'estado.generado_utc'),
    ultimo_exito: o.ultimo_exito_utc === null ? null : instante(o.ultimo_exito_utc, 'estado.ultimo_exito_utc'),
    fecha_fuente: o.fecha_fuente === null ? null : texto(o.fecha_fuente, 'estado.fecha_fuente', /^\d{4}-\d{2}-\d{2}/),
    dias: new Map(
      lista(o.dias, 'estado.dias').map((v, i) => {
        const d = objeto(v, `estado.dias[${i}]`);
        return [fecha(d.fecha, `estado.dias[${i}]`), uno(d.estado, ESTADOS_DIA, `estado.dias[${i}]`)];
      }),
    ),
    calidad: {
      pasados: entero(calidad.pasados, 'estado.calidad'),
      avisos: entero(calidad.avisos, 'estado.calidad'),
      fallos: entero(calidad.fallos, 'estado.calidad'),
    },
    versiones: {
      collacion: texto(versiones.collacion, 'estado.versiones'),
      codigo_sha: texto(versiones.codigo_sha, 'estado.versiones', /^[0-9a-f]{7,64}$/),
    },
    oro: {
      edicion: oro.edicion === null ? null : texto(oro.edicion, 'estado.oro'),
      provisional: booleano(oro.provisional, 'estado.oro'),
    },
  };
}
