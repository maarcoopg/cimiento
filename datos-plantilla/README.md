# Plantilla del repositorio privado de datos (`collacion-datos`)

Estos ficheros no se usan en el repo de código: se copian al repositorio **privado** de datos, donde vive la tubería diaria (decisiones D2 y D10 en `docs/decisiones.md`). La operación del día a día está en `docs/operacion.md`.

| Fichero | Destino en `collacion-datos` |
|---|---|
| `.github/workflows/captura.yml` | `.github/workflows/captura.yml` |
| `.gitignore` | `.gitignore` (la propia captura lo crea si falta) |
| `.gitattributes` | `.gitattributes` (finales de línea LF, Parquet binario) |
| — | `codigo.ref`: SHA del commit revisado del repo de código que ejecuta el workflow (ver abajo) |

## Estructura que genera la captura

```
bronze/openrta/capture_date=AAAA-MM-DD/rev=NN/{openrta.parquet, manifest.json}   capturas válidas (inmutables)
quarantine/openrta/capture_date=AAAA-MM-DD/rev=NN/{openrta.parquet, manifest.json}   capturas apartadas, con motivos
asignacion_barrio/capture_date=AAAA-MM-DD/rev=NN/cartografia=<version>/{asignacion.parquet, manifest.json}   código, barrio y estado (inmutable)
ops/pipeline_runs.jsonl        una línea por ejecución (estado, recuentos, hashes, versiones; sin filas)
ops/calidad.jsonl              una línea por `dbt build`: tests pasados, avisos y fallos
ops/ediciones.jsonl            ediciones del oro generadas, con su motivo si se rehicieron
ediciones/mes=AAAA-MM/rev=NN/{ciudad,barrios,meta}.json   ediciones del oro (inmutables)
rama geo (huérfana)            geo/capture_date=.../rev=NN/geo.parquet: coordenadas de los últimos 90 días
```

- Una captura solo existe si tiene `manifest.json` (se escribe lo último).
- Una re-ejecución el mismo día con una fuente distinta crea `rev` nueva; si la fuente y la versión de procesamiento no han cambiado se registra `sin_cambios` y no se crea nada. Si coinciden con una captura en cuarentena, la ejecución sigue en cuarentena (salida 3) hasta liberarla.
- La rama `geo` se reescribe como un único commit en cada ejecución (capturas nuevas, reparación de la última válida, caducidad a 90 días) y se sube en el mismo push atómico que `main`, con `--force-with-lease` sobre el SHA remoto leído al empezar. Si alguna de las dos ha cambiado, se combina (`docs/operacion.md`, «Rama de rescate»). Los commits antiguos quedan inalcanzables y GitHub los purga a su ritmo.

- El barrio de los alojamientos de la capital se asigna en cada ejecución, sin guardar coordenadas en `main`. Si falla, la captura sigue siendo válida, queda un aviso en `ops/pipeline_runs.jsonl` y la siguiente ejecución lo repara (margen: los 90 días que duran las coordenadas). A mano: `python -m collacion asignar-barrios --datos .` y commit.

## Liberar una cuarentena

Tras revisar el motivo (`quarantine/.../manifest.json`), si el cambio es real:

```bash
python -m collacion liberar-cuarentena --datos . --fecha AAAA-MM-DD --rev NN --motivo "explicación breve"
```

Crea una revisión válida nueva con `liberada_de` y el motivo, deja la cuarentena intacta y registra la liberación en `ops/pipeline_runs.jsonl`. Después, commit y push de `main` y `geo` (mismo comando atómico que el workflow).

## Puesta en marcha

1. Crear el repositorio privado `collacion-datos` (vacío) en GitHub.
2. Escribir en `codigo.ref` el SHA del commit de `main` del repo de código que se quiere ejecutar y hacer commit.
3. Subir el repo local ya inicializado: `git remote add origin <url>`, `git push -u origin main` y `git push origin geo`.
4. Comprobar en *Settings > Actions > General* que los workflows pueden usar el `GITHUB_TOKEN` con escritura (el workflow pide `contents: write`).
5. Lanzar una vez a mano (*Actions > captura-diaria > Run workflow*) y revisar `ops/pipeline_runs.jsonl`.
6. Para publicar, dar de alta la clave `COLLACION_PUBLICO_CLAVE` (`docs/operacion.md`). Sin ella, todo lo demás funciona.

## Qué código se ejecuta (`codigo.ref`)

El workflow nunca ejecuta la rama `main` del repo de código tal como esté: lee `codigo.ref` (un SHA de 40 caracteres) y descarga exactamente ese commit de `maarcoopg/collacion`, que debe ser público. Así un cambio en el código no llega a la captura hasta que alguien lo revisa y lo fija aquí.

Tras cada fusión revisada en el repo de código:

```bash
git -C ../collacion rev-parse origin/main > codigo.ref   # o copiar el SHA desde GitHub
git add codigo.ref && git commit -m "código: fijar <sha corto>" && git push
```

Si el cambio toca `captura.yml`, copiarlo en el mismo commit que `codigo.ref`.

Las dependencias se instalan desde `requirements/captura.lock` y `requirements/modelado.lock` del propio commit, con `--require-hashes`. Si cambia el nombre del repo de código, actualizar `repository:` en el workflow.

## Códigos de salida

`0` correcta o sin cambios · `3` cuarentena (el job falla para que llegue el aviso por correo) · `1` error.
