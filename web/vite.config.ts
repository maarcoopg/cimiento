import { readFileSync } from 'node:fs';
import { relative } from 'node:path';
import { defineConfig, type Plugin } from 'vite';
import { ejemplo } from './ejemplo/servidor.ts';

const SITIO = 'https://collacion.netlify.app';

/** Cada página en los dos idiomas: fichero y ruta. El inglés cuelga de `/en`; `en.html` es su portada. */
const PAGINAS = [
  { es: { fichero: 'index.html', ruta: '/' }, en: { fichero: 'en.html', ruta: '/en' } },
  { es: { fichero: 'barrios.html', ruta: '/barrios' }, en: { fichero: 'en/barrios.html', ruta: '/en/barrios' } },
  { es: { fichero: 'estado.html', ruta: '/estado' }, en: { fichero: 'en/estado.html', ruta: '/en/estado' } },
  { es: { fichero: 'metodologia.html', ruta: '/metodologia' }, en: { fichero: 'en/metodologia.html', ruta: '/en/metodologia' } },
  { es: { fichero: '404.html', ruta: '/404' }, en: { fichero: 'en/404.html', ruta: '/en/404' } },
];

/** Cabecera y pie comunes, puestos al construir: las páginas se leen enteras aunque no haya JavaScript. */
function parciales(): Plugin {
  const leer = (n: string) => readFileSync(new URL(`./src/parciales/${n}.html`, import.meta.url), 'utf8');
  return {
    name: 'parciales',
    transformIndexHtml: {
      order: 'pre',
      handler(html, ctx) {
        const fichero = relative(import.meta.dirname, ctx.filename).replaceAll('\\', '/');
        const pagina = PAGINAS.find((p) => p.es.fichero === fichero || p.en.fichero === fichero);
        if (!pagina) throw new Error(`página sin declarar en PAGINAS: ${fichero}`);
        const ingles = pagina.en.fichero === fichero;
        const [esta, otra] = ingles ? [pagina.en, pagina.es] : [pagina.es, pagina.en];
        const alternativas = [['es', pagina.es], ['en', pagina.en], ['x-default', pagina.es]] as const;
        const comun = esta.ruta.endsWith('/404')
          ? leer('comun')
          : leer('comun') +
            alternativas.map(([l, p]) => `    <link rel="alternate" hreflang="${l}" href="${SITIO}${p.ruta}" />\n`).join('');
        const cabecera = leer(ingles ? 'cabecera.en' : 'cabecera')
          .replace(`href="${esta.ruta}"`, `href="${esta.ruta}" aria-current="page"`)
          .replace('{{otra}}', otra.ruta);
        return html
          .replace('<!-- comun -->', comun)
          .replace('<!-- cabecera -->', cabecera)
          .replace('<!-- pie -->', leer(ingles ? 'pie.en' : 'pie'));
      },
    },
  };
}

/** La vista previa lleva la misma CSP que producción, salvo que los datos vienen de aquí. */
const csp = (/Content-Security-Policy = "(.*)"/.exec(readFileSync(new URL('./netlify.toml', import.meta.url), 'utf8'))?.[1] ?? '')
  .replace(/connect-src [^;]+/, "connect-src 'self'")
  .replace('; upgrade-insecure-requests', '');

export default defineConfig(({ mode }) => ({
  appType: 'mpa',
  plugins: [parciales(), ejemplo()],
  server: { port: 5188, strictPort: true },
  preview: { port: 5189, strictPort: true, headers: { 'Content-Security-Policy': csp } },
  build: {
    target: 'es2022',
    outDir: mode === 'ejemplo' ? 'dist-ejemplo' : 'dist',
    // Nada incrustado: la CSP no admite «data:» en fuentes ni scripts en línea.
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    rollupOptions: { input: PAGINAS.flatMap((p) => [p.es.fichero, p.en.fichero]) },
  },
}));
