# Web de Collación

Web estática (Vite, TypeScript, sin librerías en el navegador) que lee al abrirse los JSON publicados en
`maarcoopg/collacion-publico`: `oro/ciudad.json`, `oro/barrios.json`, `oro/meta.json` y `estado.json`.

```bash
npm ci
npm run dev        # http://localhost:5188, con datos de ejemplo rotulados
npm run ejemplo    # http://localhost:5189, construida y con la misma CSP que producción
npm test
npm run build      # dist/: solo acepta datos publicados; falla si se cuela algo de ejemplo
```

Con datos de ejemplo se elige la situación con `?caso=`: `lanzamiento` (por defecto), `meses`, `viejo`, `corrupto`,
`mezclado`, `ausente` o `sin-estado`. `python scripts/demo.py`, desde la raíz, añade `demo`: los ficheros recién generados por
la tubería.

- **Idiomas:** español en las rutas de siempre e inglés en las mismas con `/en` delante. Cada página tiene su HTML en los
  dos (`barrios.html` y `en/barrios.html`; la portada inglesa es `en.html`) y lo que pinta el navegador sale de
  `src/i18n/`. Si a un idioma le falta una clave no compila, y las pruebas comparan la estructura de cada pareja de páginas.
- **Origen de los datos:** `VITE_DATOS_URL` al construir. Si cambia, hay que cambiar `connect-src` en `netlify.toml`.
- **Antes de pintar:** cada fichero se valida (`src/contrato.ts`) y `ciudad.json` y `barrios.json` deben coincidir con las
  huellas de `meta.json`. Si algo falla, sale un mensaje y ninguna cifra.
- **Datos de ejemplo:** los genera la propia tubería con datos sintéticos (`ejemplo/generar.py`); `estado.json` lo simula
  `ejemplo/servidor.ts`.
- **Mapa:** `src/mapa/barrios.json` sale de la cartografía del repositorio con `scripts/generar_mapa.py`.
- **Netlify:** el directorio base del sitio es `web/`.
