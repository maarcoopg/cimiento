# Desarrollo

Para ver el recorrido completo sin preparar nada, la demo del [README](../README.md#pruébalo). Esto es para trabajar en el código.

## Preparar el entorno

Python 3.13 y Git; para la web, Node 22.18 o posterior. En macOS y Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements/dev.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/python -m pre_commit install
```

En Windows, `python` para crear el entorno y `.venv\Scripts\python.exe` en lugar de `.venv/bin/python`. Donde haya `make`, `make instalar` hace lo mismo.

## Pruebas y estilo

```bash
.venv/bin/python -m pytest -n auto              # datos sintéticos, sin red
.venv/bin/python -m pre_commit run --all-files  # ruff, formato, secretos y ningún fichero de datos
docker compose run --rm test                    # las pruebas, en Docker y sin red
```

Las de la web, en [`web/README.md`](../web/README.md). La CI ejecuta todo esto, `dbt build` sobre datos sintéticos, la construcción de la web y la demo en Linux, Windows y macOS.

## Datos reales

La captura escribe en otro repositorio Git, privado (aquí, `../collacion-datos`). Cómo montarlo: [`datos-plantilla/README.md`](../datos-plantilla/README.md).

```bash
.venv/bin/python -m collacion perfilar --informe perfil.json             # descarga ~333 MB y perfila
.venv/bin/python -m collacion capturar --datos ../collacion-datos         # captura real
.venv/bin/python -m collacion asignar-barrios --datos ../collacion-datos  # calcula o repara barrios sin capturar
.venv/bin/python -m collacion descargar-barrios                          # baja y valida la capa oficial; no la activa
```

El resto de órdenes (`python -m collacion --help`) son de operación: [`operacion.md`](operacion.md).

## Plata y oro

`dbt build` recibe las rutas, absolutas, en variables de entorno. La base DuckDB que escribe tiene datos por alojamiento: es privada y nunca va en este repositorio.

```bash
COLLACION_DATOS=/ruta/collacion-datos COLLACION_PLATA=/ruta/plata.duckdb \
  .venv/bin/dbt build --project-dir dbt --profiles-dir dbt
```

El oro son tres JSON (`ciudad.json`, `barrios.json` y `meta.json`). Si falla cualquier comprobación, se conserva la salida anterior:

```bash
.venv/bin/python -m collacion exportar-oro --datos ../collacion-datos --salida ../oro
.venv/bin/python -m collacion comprobar-oro --salida ../oro  # conjunto completo y de la misma edición
```

Con datos sintéticos: `make plata-demo` (13 días con todos los casos: cuarentena, errores, bajas, reapariciones) y `make oro-demo` (cuatro meses).
