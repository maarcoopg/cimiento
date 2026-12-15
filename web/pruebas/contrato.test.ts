import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { ultimos30 } from '../src/calendario.ts';
import { FormatoInvalido, leerBarrios, leerCiudad, leerEstado, leerMeta } from '../src/contrato.ts';
import { RUTAS } from '../src/rutas.ts';
import { frescura, hoyEnSevilla, nombreBarrio, sumarMeses } from '../src/formato.ts';

const leer = (caso: string, n: string) =>
  JSON.parse(readFileSync(new URL(`../ejemplo/${caso}/${n}.json`, import.meta.url), 'utf8'));
const estado = () => ({
  generado_utc: '2026-12-20T13:00:00+00:00',
  ultimo_exito_utc: '2026-12-20T13:00:00+00:00',
  fecha_fuente: '2026-12-20',
  dias: [
    { fecha: '2026-12-14', estado: 'ok' },
    { fecha: '2026-12-16', estado: 'cuarentena' },
  ],
  calidad: { pasados: 10, avisos: 0, fallos: 0 },
  versiones: { collacion: '0.4.0', codigo_sha: '9528b77' },
  oro: { edicion: null, provisional: false },
});

for (const caso of ['meses', 'lanzamiento'])
  test(`la salida de la tubería (${caso}) se entiende`, () => {
    assert.ok(leerCiudad(leer(caso, 'ciudad')).meses.length);
    assert.equal(leerBarrios(leer(caso, 'barrios')).barrios.length, 110);
    assert.equal(leerMeta(leer(caso, 'meta')).atribuciones.length, 2);
  });

test('la web pide los ficheros donde la tubería los publica', () => {
  const guia = readFileSync(new URL('../../publico-plantilla/README.md', import.meta.url), 'utf8');
  const publicados = [...guia.matchAll(/^\| `([^`]+\.json)`/gm)].map((m) => m[1]);
  assert.deepEqual(Object.values(RUTAS).sort(), publicados.sort());
});

test('el mapa cubre exactamente los barrios publicados', () => {
  const mapa = JSON.parse(readFileSync(new URL('../src/mapa/barrios.json', import.meta.url), 'utf8'));
  const ids = leerBarrios(leer('lanzamiento', 'barrios')).barrios.map((b) => b.id).filter((b) => b !== 'sin-barrio');
  assert.deepEqual(Object.keys(mapa.trazados).sort(), ids.sort());
});

test('una forma inesperada se rechaza, no se interpreta', () => {
  const rotos: [string, (o: any) => void, (x: unknown) => unknown][] = [
    ['ciudad', (o) => (o.esquema = 2), leerCiudad],
    ['ciudad', (o) => (o.meses = []), leerCiudad],
    ['ciudad', (o) => (o.meses[0].viviendas.valor = '119'), leerCiudad],
    ['ciudad', (o) => (o.meses[0].viviendas = { estado: 'suprimido', valor: 3 }), leerCiudad],
    ['ciudad', (o) => (o.meses[0].viviendas = { estado: 'publicado' }), leerCiudad],
    ['ciudad', (o) => (o.meses[0].fecha_observacion = '2026-02-31'), leerCiudad],
    ['barrios', (o) => o.meses[0].suprimidos.push(Object.keys(o.meses[0].publicados)[0]), leerBarrios],
    ['barrios', (o) => o.meses[0].suprimidos.push('99-inventado'), leerBarrios],
    ['meta', (o) => (o.atribuciones[0].licencia_url = 'javascript:alert(1)'), leerMeta],
  ];
  for (const [fichero, romper, validar] of rotos) {
    const o = leer('meses', fichero);
    romper(o);
    assert.throws(() => validar(o), FormatoInvalido, romper.toString());
  }
  for (const x of [null, [], 'x', {}]) assert.throws(() => leerEstado(x), FormatoInvalido);
  assert.throws(() => leerEstado({ ...estado(), ultimo_exito_utc: 'ayer' }), FormatoInvalido);
  assert.throws(() => leerEstado({ ...estado(), dias: [{ fecha: '2026-12-14', estado: 'bien' }] }), FormatoInvalido);
});

test('la frescura avisa pasadas 36 horas y desconfía del futuro', () => {
  const exito = new Date('2026-12-20T13:00:00Z');
  const tras = (h: number) => frescura(exito, new Date(exito.getTime() + h * 3_600_000));
  assert.equal(tras(0.5).texto, 'Datos de hace menos de una hora');
  assert.equal(tras(1.2).texto, 'Datos de hace 1 hora');
  assert.equal(tras(36).viejo, false);
  assert.equal(tras(36.1).viejo, true);
  assert.equal(tras(80).texto, 'Datos de hace 3 días');
  assert.equal(tras(-5).viejo, true);
  assert.equal(frescura(null, exito).viejo, true);
});

test('el calendario no da por bueno un día que falta', () => {
  const dias = ultimos30(leerEstado(estado()), new Date('2026-12-17T12:00:00Z'));
  assert.equal(dias.length, 30);
  assert.deepEqual(dias.slice(-5).map((d) => d.situacion), ['antes', 'ok', 'sin_noticia', 'cuarentena', 'pendiente']);
});

test('fechas y nombres', () => {
  assert.equal(hoyEnSevilla(new Date('2026-12-14T23:30:00Z')), '2026-12-15');
  assert.equal(sumarMeses('2026-12', 1), '2027-01');
  assert.equal(sumarMeses('2027-01', -1), '2026-12');
  assert.equal(nombreBarrio('LEON XIII-LOS NARANJOS'), 'León XIII-Los Naranjos');
  assert.equal(nombreBarrio('CAMPOS DE SORIA'), 'Campos de Soria');
});
