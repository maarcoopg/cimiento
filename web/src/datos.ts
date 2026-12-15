import {
  FormatoInvalido,
  leerBarrios,
  leerCiudad,
  leerEstado,
  leerMeta,
  type Barrios,
  type Ciudad,
  type Estado,
  type Meta,
} from './contrato.ts';
import { RUTAS, type Fichero } from './rutas.ts';

const OFICIAL = 'https://raw.githubusercontent.com/maarcoopg/collacion-publico/main/';
const configurada = import.meta.env.VITE_DATOS_URL ?? OFICIAL;

/** Solo fuera de la web publicada: al construir para producción, todo lo que depende de esto desaparece. */
export const EJEMPLO = import.meta.env.MODE !== 'production' && configurada.startsWith('/');

function base(): string {
  if (!EJEMPLO) return configurada;
  const pedido = new URLSearchParams(location.search).get('caso');
  if (pedido) sessionStorage.setItem('caso', pedido);
  return `${configurada}${sessionStorage.getItem('caso') ?? import.meta.env.VITE_CASO ?? 'lanzamiento'}/`;
}

export type Motivo = 'conexion' | 'ausente' | 'invalido' | 'mezclado';

export class ErrorDatos extends Error {
  motivo: Motivo;
  fichero: string;
  constructor(motivo: Motivo, fichero: string, detalle = '') {
    super(`${fichero}: ${motivo} ${detalle}`);
    this.motivo = motivo;
    this.fichero = fichero;
  }
}

async function bajar(fichero: Fichero): Promise<string> {
  let r: Response;
  try {
    r = await fetch(base() + RUTAS[fichero], { signal: AbortSignal.timeout(15_000), credentials: 'omit' });
    if (r.ok) return await r.text();
  } catch {
    throw new ErrorDatos('conexion', fichero);
  }
  throw new ErrorDatos(r.status === 404 ? 'ausente' : 'conexion', fichero, String(r.status));
}

function interpretar<T>(fichero: string, texto: string, leer: (x: unknown) => T): T {
  try {
    return leer(JSON.parse(texto));
  } catch (e) {
    if (e instanceof FormatoInvalido || e instanceof SyntaxError) throw new ErrorDatos('invalido', fichero, e.message);
    throw e;
  }
}

async function sha256(texto: string): Promise<string> {
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(texto));
  return [...new Uint8Array(bytes)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

/** Baja un fichero de la edición y comprueba que es justo el que describe `meta.json`. */
async function deLaEdicion<T>(
  fichero: 'ciudad.json' | 'barrios.json',
  leer: (x: unknown) => T,
  meta: Promise<Meta>,
): Promise<T> {
  const [texto, m] = await Promise.all([bajar(fichero), meta]);
  const datos = interpretar(fichero, texto, leer);
  if ((await sha256(texto)) !== m.huellas[fichero]) throw new ErrorDatos('mezclado', fichero);
  return datos;
}

const cargarMeta = async () => interpretar('meta.json', await bajar('meta.json'), leerMeta);

export async function cargarCiudad(): Promise<{ ciudad: Ciudad; meta: Meta }> {
  const meta = cargarMeta();
  const ciudad = await deLaEdicion('ciudad.json', leerCiudad, meta);
  return { ciudad, meta: await meta };
}

export async function cargarOro(): Promise<{ ciudad: Ciudad; barrios: Barrios; meta: Meta }> {
  const meta = cargarMeta();
  const [ciudad, barrios] = await Promise.all([
    deLaEdicion('ciudad.json', leerCiudad, meta),
    deLaEdicion('barrios.json', leerBarrios, meta),
  ]);
  return { ciudad, barrios, meta: await meta };
}

export const cargarEstado = async (): Promise<Estado> =>
  interpretar('estado.json', await bajar('estado.json'), leerEstado);
