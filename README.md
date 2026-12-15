# Cimiento

Tubería de datos abiertos sobre las viviendas y alojamientos turísticos de la provincia de Sevilla. Toma cada día una foto completa del Registro de Turismo de Andalucía (OpenRTA), la valida contra un contrato de datos y la archiva de forma inmutable para construir, con el tiempo, una historia observada de altas, cambios y bajas inferidas.

**Estado: en construcción (fase F7, producción).** La web está en el repositorio, sin desplegar. Lo que existe hoy:

- `contracts/openrta.yml`: contrato de datos v1 (lista blanca de columnas, tipos, claves).
- `docs/diccionario.md`: diccionario de datos de la fuente, perfilada el 14/12/2026.
- `docs/decisiones.md`: decisiones de arquitectura y su porqué.
- `src/cimiento/`: paquete Python: descarga con reintentos, contrato, validaciones de cobertura, cuarentena, archivo inmutable con manifiesto, rama de coordenadas con retención y registro de ejecuciones.
- `dbt/`: capa plata con dbt y DuckDB: observación efectiva por fecha, versiones SCD2, bajas inferidas, reapariciones y estado actual, reconstruibles desde el bronce.
- `dbt/models/oro/` y `contracts/oro/v1/`: agregados publicables por barrio y mes y de ciudad, con supresión estadística, contratos de modelo y esquemas JSON. Un ataque de deducción automático impide exportar si puede despejar un valor suprimido (alcance y límites en `docs/decisiones.md`, D9).
- `cartografia/barrios/`: capa oficial de barrios de Sevilla, versionada por hash, con su manifiesto y su licencia. La captura asigna cada alojamiento de la capital a su barrio y guarda solo el resultado, nunca la ubicación.
- `datos-plantilla/`: workflow programado que ejecuta la tubería dentro del repositorio privado de datos: captura, `dbt build`, edición mensual del oro y publicación.
- `contracts/estado/v1/`: esquema de `estado.json`, el estado diario de la tubería, sin recuentos de alojamientos.
- `.github/workflows/vigilancia.yml`: vigilancia independiente; abre un issue si la tubería lleva más de 36 h sin éxito y lo cierra al recuperarse.
- `publico-plantilla/`: README propuesto para el repositorio público de datos.
- `web/`: web estática que lee lo publicado (ver `web/README.md`).
- `docs/operacion.md`: guía de operación (fallos, cuarentenas, correcciones, publicación).

## Fuente y licencia de los datos

Registro de Turismo de Andalucía (OpenRTA), Junta de Andalucía, licencia CC BY 4.0. Se usa la variante JSON de la descarga completa (la CSV oficial cambia de columnas a mitad de fichero; ver el diccionario).

Barrios de Sevilla: IDE.SEVILLA, Gerencia de Urbanismo, Ayuntamiento de Sevilla, licencia CC BY 4.0. La copia de este repositorio está transformada: coordenadas redondeadas al milímetro, orden normalizado y campos renombrados.

## Privacidad

Se aplica una lista blanca: los nombres de titulares, direcciones, referencias catastrales y datos de contacto se descartan en la ingesta y nunca se guardan. Los códigos de registro y las coordenadas se tratan como potencialmente personales: viven solo en un almacén privado y nunca aparecen en este repositorio, en los registros de ejecución ni en lo que se publique. Lo publicable serán únicamente agregados por barrio y mes.

Este repositorio no contiene datos del registro: solo la cartografía pública de barrios. Los datos viven en un repositorio privado aparte (ver `docs/decisiones.md`).

## Uso local

```bash
python -m venv .venv
.venv/bin/python -m pip install -e ".[dev,modelado]"     # Windows: .venv\Scripts\python.exe
.venv/bin/python -m pre_commit install
.venv/bin/python -m pytest -n auto              # datos sintéticos, sin red
.venv/bin/python -m cimiento perfilar --informe perfil.json   # descarga ~333 MB y perfila
.venv/bin/python -m cimiento capturar --datos ../cimiento-datos  # captura real en un repo git de datos
.venv/bin/python -m cimiento asignar-barrios --datos ../cimiento-datos  # calcula o repara barrios sin capturar
.venv/bin/python -m cimiento descargar-barrios  # baja y valida la capa oficial; no la activa
```

La capa plata se construye con rutas absolutas en variables de entorno. La salida es un fichero DuckDB con datos por alojamiento: es privada y nunca va en este repositorio.

```bash
make plata-demo                                  # historia sintética de 13 días y dbt build
CIMIENTO_DATOS=/ruta/cimiento-datos CIMIENTO_PLATA=/ruta/plata.duckdb \
  .venv/bin/dbt build --project-dir dbt --profiles-dir dbt
```

La capa oro se exporta a tres JSON para una web estática (`ciudad.json`, `barrios.json` y `meta.json`). Si falla cualquier comprobación, la salida anterior se conserva:

```bash
.venv/bin/python -m cimiento exportar-oro --datos ../cimiento-datos --salida ../oro
.venv/bin/python -m cimiento comprobar-oro --salida ../oro  # antes de desplegar: conjunto completo y coherente
make oro-demo                                    # lo mismo con una historia sintética de cuatro meses
```

Con Docker: `docker compose run --rm test`.

## Pila

Python 3.13, DuckDB, dbt, shapely, Parquet, GitHub Actions, Docker. Web: TypeScript y Vite.
