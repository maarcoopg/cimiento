import { readFileSync } from 'node:fs';
import type { Connect, Plugin } from 'vite';

/**
 * Sirve datos de ejemplo en `/ejemplo/<caso>/` con `npm run dev` y `npm run ejemplo`. Nunca se copian a `dist/`.
 * Se elige con `?caso=`: lanzamiento (por defecto), meses, viejo, corrupto, mezclado, ausente y sin-estado.
 */
const H = 3_600_000;

function estado(caso: string): string {
  const ahora = Date.now();
  const antiguedad = caso === 'viejo' ? 75 * H : 5 * H;
  const exito = new Date(ahora - antiguedad);
  const fecha = (ms: number) => new Date(ms).toISOString().slice(0, 10);
  const total = caso === 'meses' || caso === 'viejo' ? 40 : 2;
  const raros: Record<number, string> = { 4: 'sin_cambios', 9: 'cuarentena', 10: 'cuarentena', 16: 'error', 17: 'sin_ejecucion', 23: 'sin_cambios' };
  const dias = Array.from({ length: total }, (_, i) => {
    const atras = total - 1 - i;
    return { fecha: fecha(exito.getTime() - atras * 24 * H), estado: total > 2 ? (raros[atras] ?? 'ok') : 'ok' };
  });
  return JSON.stringify({
    generado_utc: exito.toISOString(),
    ultimo_exito_utc: exito.toISOString(),
    fecha_fuente: fecha(exito.getTime()),
    dias,
    calidad: { pasados: 212, avisos: 1, fallos: 0 },
    versiones: { cimiento: '0.4.0', codigo_sha: '9528b77247f933ced0b9ba4375a5e80ff08b9c64' },
    oro: { edicion: caso === 'meses' ? '2026-04' : '2026-12', provisional: true },
  });
}

const responder: Connect.NextHandleFunction = (req, res, next) => {
  const m = /^\/ejemplo\/([a-z-]+)\/([a-z]+\.json)/.exec(req.url ?? '');
  if (!m) return next();
  const [, caso = '', nombre = ''] = m;
  const carpeta = caso === 'meses' || caso === 'viejo' ? 'meses' : 'lanzamiento';
  let cuerpo: string | undefined;
  if (caso === 'ausente' || (caso === 'sin-estado' && nombre === 'estado.json')) cuerpo = undefined;
  else if (nombre === 'estado.json') cuerpo = estado(caso);
  else cuerpo = readFileSync(new URL(`./${carpeta}/${nombre}`, import.meta.url), 'utf8');
  if (cuerpo && caso === 'corrupto') cuerpo = cuerpo.slice(0, cuerpo.length / 2);
  if (cuerpo && caso === 'mezclado' && nombre !== 'meta.json') cuerpo = `${cuerpo.trimEnd()} \n`;
  res.statusCode = cuerpo === undefined ? 404 : 200;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.end(cuerpo ?? '');
};

export const ejemplo = (): Plugin => ({
  name: 'datos-de-ejemplo',
  configureServer: (s) => void s.middlewares.use(responder),
  configurePreviewServer: (s) => void s.middlewares.use(responder),
});
