import { readFileSync } from 'node:fs';
import { defineConfig, type Plugin } from 'vite';
import { ejemplo } from './ejemplo/servidor.ts';

const PAGINAS = { index: '/', barrios: '/barrios', estado: '/estado', metodologia: '/metodologia', 404: '' };

/** Cabecera y pie comunes, puestos al construir: las páginas se leen enteras aunque no haya JavaScript. */
function parciales(): Plugin {
  const leer = (n: string) => readFileSync(new URL(`./src/parciales/${n}.html`, import.meta.url), 'utf8');
  return {
    name: 'parciales',
    transformIndexHtml: {
      order: 'pre',
      handler(html, ctx) {
        const pagina = ctx.filename.replace(/^.*[\\/]/, '').replace('.html', '') as unknown as keyof typeof PAGINAS;
        const cabecera = leer('cabecera').replace(
          `href="${PAGINAS[pagina]}"`,
          `href="${PAGINAS[pagina]}" aria-current="page"`,
        );
        return html
          .replace('<!-- comun -->', leer('comun'))
          .replace('<!-- cabecera -->', cabecera)
          .replace('<!-- pie -->', leer('pie'));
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
    rollupOptions: { input: Object.keys(PAGINAS).map((p) => `${p}.html`) },
  },
}));
