# Plantilla del repositorio privado de datos (`cimiento-datos`)

Estos ficheros no se usan en el repo de código: se copian al repositorio **privado** de datos, donde vive la captura diaria (decisión D2 en `docs/decisiones.md`).

| Fichero | Destino en `cimiento-datos` |
|---|---|
| `.github/workflows/captura.yml` | `.github/workflows/captura.yml` |
| `.gitignore` | `.gitignore` (la propia captura lo crea si falta) |
| `.gitattributes` | `.gitattributes` (finales de línea LF, Parquet binario) |

## Estructura que genera la captura

```
bronze/openrta/capture_date=AAAA-MM-DD/rev=NN/{openrta.parquet, manifest.json}   capturas válidas (inmutables)
quarantine/openrta/capture_date=AAAA-MM-DD/rev=NN/{openrta.parquet, manifest.json}   capturas apartadas, con motivos
ops/pipeline_runs.jsonl        una línea por ejecución (estado, recuentos, hashes, versiones; sin filas)
rama geo (huérfana)            geo/capture_date=.../rev=NN/geo.parquet: coordenadas, últimas 90 capturas
```

- Una captura solo existe si tiene `manifest.json` (se escribe lo último).
- Una re-ejecución el mismo día con una fuente distinta crea `rev` nueva; si la fuente no ha cambiado (mismo sha256) se registra `sin_cambios` y no se crea nada.
- La rama `geo` se reescribe en cada captura válida como un único commit y se sube con `--force`. Los commits antiguos quedan inalcanzables y GitHub los purga a su ritmo.

## Puesta en marcha

1. Crear el repositorio privado `cimiento-datos` (vacío) en GitHub.
2. Subir el repo local ya inicializado: `git remote add origin <url>`, `git push -u origin main` y `git push origin geo`.
3. Comprobar en *Settings > Actions > General* que los workflows pueden usar el `GITHUB_TOKEN` con escritura (el workflow pide `contents: write`).
4. Lanzar una vez a mano (*Actions > captura-diaria > Run workflow*) y revisar `ops/pipeline_runs.jsonl`.

El workflow descarga el código de `maarcoopg/cimiento` (rama `main`), que debe ser público y contener ya la orden `capturar`. Si cambia el nombre del repo de código, actualizar `repository:` en el workflow.

## Códigos de salida

`0` correcta o sin cambios · `3` cuarentena (el job falla para que llegue el aviso por correo) · `1` error.
