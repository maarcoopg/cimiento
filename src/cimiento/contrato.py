"""Carga del contrato de datos (`contracts/openrta.yml`) y comprobación de columnas."""

from __future__ import annotations

from pathlib import Path

import duckdb
import yaml

from cimiento import raiz

# Tipos de DuckDB aceptados para cada `source_type` del contrato (tipo JSON observado).
TIPOS_FUENTE = {
    "int": {"BIGINT", "INTEGER", "SMALLINT", "TINYINT", "UBIGINT", "UINTEGER", "HUGEINT"},
    "str": {"VARCHAR"},
}


def ruta_contrato() -> Path:
    return raiz() / "contracts" / "openrta.yml"


def cargar_contrato(ruta: Path | None = None) -> dict:
    with open(ruta or ruta_contrato(), encoding="utf-8") as f:
        return yaml.safe_load(f)


def columnas_fuente(con: duckdb.DuckDBPyConnection, tabla: str = "src") -> dict[str, str]:
    return {r[0]: r[1] for r in con.execute(f"describe {tabla}").fetchall()}


def comprobar_columnas(presentes: dict[str, str], contrato: dict) -> dict:
    """Compara las columnas de la fuente con el contrato (lista blanca + conocidas).

    - `faltan_requeridas`: columnas de la lista blanca ausentes (fallo de contrato).
    - `tipo_distinto`: columnas de la lista blanca con tipo de origen inesperado (fallo).
    - `nuevas_desconocidas`: columnas que no están en ninguna lista (solo aviso).
    """
    requeridas = {**contrato["columns"], **contrato["geo_columns"]}
    conocidas = set(requeridas) | {c for lista in contrato["excluded"].values() for c in lista}
    opcionales = set(contrato["excluded"].get("personal_optional", []))
    tipo_distinto = {}
    for col, spec in requeridas.items():
        if col not in presentes:
            continue
        aceptados = TIPOS_FUENTE.get(spec.get("source_type", ""), set())
        # Una columna enteramente nula la infiere DuckDB como JSON/NULL: no es un cambio de tipo.
        if aceptados and presentes[col] not in aceptados and presentes[col] not in ("JSON", '"NULL"', "NULL"):
            tipo_distinto[col] = presentes[col]
    return {
        "columnas_fuente": len(presentes),
        "faltan_requeridas": sorted(set(requeridas) - set(presentes)),
        "tipo_distinto": tipo_distinto,
        "nuevas_desconocidas": sorted(set(presentes) - conocidas),
        "conocidas_ausentes": sorted(conocidas - set(presentes) - set(requeridas) - opcionales),
    }


def expresion_columna(c: str, spec: dict) -> str:
    """Expresión SQL que convierte la columna de origen al tipo del bronce (nulo si no convierte)."""
    t = spec["type"]
    if t == "DATE":
        return f"try_strptime(cast(\"{c}\" as varchar), '{spec['format']}')::date"
    if t == "DOUBLE":
        return f"try_cast(replace(cast(\"{c}\" as varchar), ',', '.') as double)"
    return f'try_cast("{c}" as {t})'


def expresion_select(cols: dict, presentes: set[str] | None = None) -> str:
    """SELECT de la lista blanca con los tipos del bronce.

    Si `presentes` se indica, se omiten las columnas que no existan (para poder archivar en
    cuarentena una fuente a la que le falta alguna columna).
    """
    return ", ".join(
        f'{expresion_columna(c, spec)} as "{c}"' for c, spec in cols.items() if presentes is None or c in presentes
    )
