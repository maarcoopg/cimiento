// Último control antes de publicar: en `dist/` no puede haber datos de ejemplo ni código en línea que la CSP bloquee.
import { readdirSync, readFileSync } from 'node:fs';

const ficheros = readdirSync('dist', { recursive: true, withFileTypes: true }).filter((f) => f.isFile());
const fallos = [];
for (const f of ficheros) {
  const ruta = `${f.parentPath}/${f.name}`;
  if (!/\.(html|js|css|json)$/.test(f.name)) continue;
  const texto = readFileSync(ruta, 'utf8');
  if (texto.includes('/ejemplo/')) fallos.push(`${ruta}: menciona los datos de ejemplo`);
  if (f.name.endsWith('.json')) fallos.push(`${ruta}: no se publica ningún JSON con la web`);
  if (f.name.endsWith('.html') && /<script(?![^>]*\ssrc=)|\sstyle=|\son[a-z]+="/.test(texto))
    fallos.push(`${ruta}: hay código o estilo en línea`);
}
if (fallos.length) {
  console.error(fallos.join('\n'));
  process.exit(1);
}
console.log(`dist/ comprobado: ${ficheros.length} ficheros, sin datos de ejemplo.`);
