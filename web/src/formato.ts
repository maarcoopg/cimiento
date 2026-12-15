/** Textos de fechas, números y frescura. Sin acceso al documento, para poder probarlo. */

const numeros = new Intl.NumberFormat('es-ES', { useGrouping: 'always' as never, maximumFractionDigits: 1 });
export const numero = (n: number): string => numeros.format(n);

const utc = (opciones: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('es-ES', { timeZone: 'UTC', ...opciones });
const largo = utc({ day: 'numeric', month: 'long', year: 'numeric' });
const mesLargoF = utc({ month: 'long', year: 'numeric' });
const mesCortoF = utc({ month: 'short' });

export const fechaLarga = (f: string): string => largo.format(new Date(`${f.slice(0, 10)}T00:00:00Z`));
export const mesLargo = (m: string): string => mesLargoF.format(new Date(`${m}-01T00:00:00Z`));
export const mesCorto = (m: string): string => mesCortoF.format(new Date(`${m}-01T00:00:00Z`)).replace('.', '').slice(0, 3);

export const instanteLocal = (d: Date): string =>
  new Intl.DateTimeFormat('es-ES', { dateStyle: 'long', timeStyle: 'short', timeZone: 'Europe/Madrid' }).format(d);

/** Fecha de hoy en Sevilla, como AAAA-MM-DD. */
export const hoyEnSevilla = (ahora: Date): string =>
  new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/Madrid' }).format(ahora);

export function sumarDias(f: string, n: number): string {
  const d = new Date(`${f}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export function sumarMeses(m: string, n: number): string {
  const total = Number(m.slice(0, 4)) * 12 + Number(m.slice(5)) - 1 + n;
  return `${Math.floor(total / 12)}-${String((total % 12) + 1).padStart(2, '0')}`;
}

export const HORAS_AVISO = 36;

export interface Frescura {
  horas: number | null;
  viejo: boolean;
  texto: string;
}

export function frescura(exito: Date | null, ahora: Date): Frescura {
  if (!exito) return { horas: null, viejo: true, texto: 'Sin ninguna captura correcta todavía' };
  const horas = (ahora.getTime() - exito.getTime()) / 3_600_000;
  // Más de una hora «en el futuro» solo puede ser un reloj mal puesto, aquí o allí: no se presume de frescura.
  if (horas < -1) return { horas: null, viejo: true, texto: 'No se puede calcular: la hora de este equipo y la de los datos no concuerdan' };
  const enteras = Math.max(0, Math.floor(horas));
  const cuanto =
    enteras < 1
      ? 'menos de una hora'
      : enteras < 72
        ? `${enteras} ${enteras === 1 ? 'hora' : 'horas'}`
        : `${Math.floor(enteras / 24)} días`;
  return { horas, viejo: horas > HORAS_AVISO, texto: `Datos de hace ${cuanto}` };
}

const MENORES = new Set(['de', 'del', 'la', 'las', 'los', 'el', 'y', 'en']);
const ROMANO = /^(x{0,3})(ix|iv|v?i{0,3})$/;
/** La capa oficial, en mayúsculas, se deja muchas tildes. Solo se corrige lo que se ve, nunca el identificador. */
const TILDES: Record<string, string> = Object.fromEntries(
  (
    'árbol atlántico bartolomé cantábrico consolación guadaíra heliópolis híspalis jardín jerónimo josé julián león ' +
    'letanías línea marañón maría matías nervión nicolás ordás pájaros pío policlínico polígono príncipes rocío romería tardón torrejón'
  )
    .split(' ')
    .map((p) => [p.normalize('NFD').replace(/[\u0300\u0301]/g, '').normalize('NFC'), p]),
);

/** «CRUZ ROJA-CAPUCHINOS» pasa a «Cruz Roja-Capuchinos». */
export function nombreBarrio(nombre: string): string {
  return nombre.toLocaleLowerCase('es').replace(/[\p{L}\d]+/gu, (p, i: number, todo: string) => {
    if (ROMANO.test(p)) return p.toLocaleUpperCase('es');
    const bien = TILDES[p] ?? p;
    const inicio = i === 0 || todo[i - 1] === '-';
    return MENORES.has(p) && !inicio ? bien : bien.charAt(0).toLocaleUpperCase('es') + bien.slice(1);
  });
}

/** Para buscar sin tildes ni mayúsculas. */
export const plano = (t: string): string =>
  t.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase('es');
