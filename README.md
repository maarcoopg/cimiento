# Cimiento

Tubería de datos abiertos sobre las viviendas y alojamientos turísticos de la provincia de Sevilla. Toma cada día una foto completa del Registro de Turismo de Andalucía (OpenRTA), la valida contra un contrato de datos y la archiva de forma inmutable para construir, con el tiempo, una historia observada de altas, cambios y bajas inferidas.

**Estado: en construcción (fase F2, captura diaria).** Todavía no hay modelado ni web. Lo que existe hoy:

- `contracts/openrta.yml`: contrato de datos v1 (lista blanca de columnas, tipos, claves).
- `docs/diccionario.md`: diccionario de datos de la fuente, perfilada el 14/12/2026.
- `docs/decisiones.md`: decisiones de arquitectura y su porqué.
- `src/cimiento/`: paquete Python: descarga con reintentos, contrato, validaciones de cobertura, cuarentena, archivo inmutable con manifiesto, rama de coordenadas con retención y registro de ejecuciones.
- `datos-plantilla/`: workflow programado que ejecuta la captura dentro del repositorio privado de datos.

## Fuente y licencia de los datos

Registro de Turismo de Andalucía (OpenRTA), Junta de Andalucía, licencia CC BY 4.0. Se usa la variante JSON de la descarga completa (la CSV oficial cambia de columnas a mitad de fichero; ver el diccionario).

## Privacidad

Se aplica una lista blanca: los nombres de titulares, direcciones, referencias catastrales y datos de contacto se descartan en la ingesta y nunca se guardan. Los códigos de registro y las coordenadas se tratan como potencialmente personales: viven solo en un almacén privado y nunca aparecen en este repositorio, en los registros de ejecución ni en lo que se publique. Lo publicable serán únicamente agregados por barrio y mes.

Este repositorio no contiene datos. Los datos viven en un repositorio privado aparte (ver `docs/decisiones.md`).

## Uso local

```bash
python -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"     # Windows: .venv\Scripts\python.exe
.venv/bin/python -m pre_commit install
.venv/bin/python -m pytest                      # datos sintéticos, sin red
.venv/bin/python -m cimiento perfilar --informe perfil.json   # descarga ~333 MB y perfila
.venv/bin/python -m cimiento capturar --datos ../cimiento-datos  # captura real en un repo git de datos
```

Con Docker: `docker compose run --rm test`.

## Pila

Python 3.13, DuckDB, Parquet, GitHub Actions, Docker. Previstas: dbt-duckdb para el modelado y una web estática con el estado de la tubería y los agregados.
