// Valida una salida de la tubería con el lector de la web. Lo usa tests/test_produccion.py:
//   node web/pruebas/validar_salida.ts <directorio con estado.json y, si hay edición, oro/>
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { leerBarrios, leerCiudad, leerEstado, leerMeta } from '../src/contrato.ts';

const raiz = process.argv[2] ?? '.';
const leer = (n: string): unknown => JSON.parse(readFileSync(join(raiz, n), 'utf8'));

const estado = leerEstado(leer('estado.json'));
if (estado.oro.edicion !== null || existsSync(join(raiz, 'oro'))) {
  leerCiudad(leer('oro/ciudad.json'));
  leerBarrios(leer('oro/barrios.json'));
  leerMeta(leer('oro/meta.json'));
}
console.log(`valido ${estado.oro.edicion ?? 'sin edición'}`);
