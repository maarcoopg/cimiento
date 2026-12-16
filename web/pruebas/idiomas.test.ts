import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { frescura } from '../src/formato.ts';
import { en } from '../src/i18n/en.ts';
import { es } from '../src/i18n/es.ts';

const leer = (f: string) => readFileSync(new URL(`../${f}`, import.meta.url), 'utf8');
const PAREJAS = [
  ['index.html', 'en.html'],
  ...['barrios', 'estado', 'metodologia', '404'].map((p) => [`${p}.html`, `en/${p}.html`]),
  ['src/parciales/cabecera.html', 'src/parciales/cabecera.en.html'],
  ['src/parciales/pie.html', 'src/parciales/pie.en.html'],
] as [string, string][];

/** Etiquetas, clases, identificadores y enlaces, sin el texto. Un enlace interno inglés vale por el suyo en español. */
const esqueleto = (html: string) =>
  [...html.replace(/<i lang="es">(.*?)<\/i>/g, '$1').matchAll(/<(\/?[a-z][a-z0-9]*)([^>]*)>/g)].map(([, tag, atributos = '']) => {
    const a = (n: string) => new RegExp(`\\s${n}="([^"]*)"`).exec(atributos)?.[1];
    const href = a('href')?.replace(/^\/en(?=\/|$)/, '').replace('deed.en', 'deed.es').replace('maarcoopg.es/en', 'maarcoopg.es') || (a('href') && '/');
    return [tag, a('class'), a('id'), href, a('src')].filter(Boolean).join(' ');
  });

for (const [espanol, ingles] of PAREJAS)
  test(`${ingles} tiene la misma estructura que ${espanol}`, () => {
    assert.deepEqual(esqueleto(leer(ingles)), esqueleto(leer(espanol)));
    const internos = [...leer(ingles).matchAll(/href="(\/[^"]*)"/g)].map((m) => m[1] ?? '');
    for (const ruta of internos) assert.match(ruta, /^\/en(\/|$)/, 'un enlace interno se sale del inglés');
    if (leer(espanol).startsWith('<!doctype')) {
      assert.match(leer(espanol), /<html lang="es">/);
      assert.match(leer(ingles), /<html lang="en">/);
    }
  });

/** Todos los textos de un diccionario; las funciones se llaman con argumentos de muestra. */
function textos(x: unknown, donde = ''): [string, string][] {
  if (typeof x === 'string') return [[donde, x]];
  if (typeof x === 'function') return [1, 2].map((n) => [`${donde}(${n})`, String(x(...(/atribucion|licenciaUrl/.test(donde) ? ['x'] : [n, 7, 3])))]);
  return Object.entries(x as object).flatMap(([k, v]) => textos(v, `${donde}.${k}`));
}

test('el diccionario inglés está completo y no deja español', () => {
  const [a, b] = [textos(es), textos(en)];
  assert.deepEqual(b.map(([k]) => k), a.map(([k]) => k));
  for (const [k, v] of b) {
    if (k !== '.base') assert.ok(v.trim(), `${k} vacío`);
    assert.doesNotMatch(v.replaceAll('Collación', ''), /[áéíóúñ¿¡«»]|\b(de|el|los|las|con|sin|mes|barrios?|viviendas?)\b/i, k);
  }
});

test('las atribuciones que publica la tubería tienen traducción', () => {
  const meta = JSON.parse(leer('ejemplo/lanzamiento/meta.json'));
  for (const { atribucion, licencia_url } of [...meta.atribuciones, ...meta.cartografias]) {
    assert.notEqual(en.metodologia.atribucion(atribucion), atribucion);
    assert.equal(es.metodologia.atribucion(atribucion), atribucion);
    assert.match(en.metodologia.licenciaUrl(licencia_url), /deed\.en$/);
  }
  assert.equal(en.metodologia.atribucion('Otra fuente'), 'Otra fuente');
});

test('la frescura también se dice en inglés', () => {
  const exito = new Date('2026-12-20T13:00:00Z');
  const tras = (h: number) => frescura(exito, new Date(exito.getTime() + h * 3_600_000), en.frescura).texto;
  assert.equal(tras(1.2), 'Data from 1 hour ago');
  assert.equal(tras(80), 'Data from 3 days ago');
});
