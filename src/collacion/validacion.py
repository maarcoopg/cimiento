"""Validaciones que deciden si una captura entra en bronce o va a cuarentena (PLAN §3.1).

Todas devuelven mensajes con recuentos e identificadores de catálogo (municipio, tipo),
nunca valores de filas ni códigos de registro.
"""

from __future__ import annotations

import statistics

import duckdb

from collacion import contrato as contrato_mod
from collacion.errores import nombres_seguros

SEP = "|"


def validar_contrato(
    con: duckdb.DuckDBPyConnection, contrato: dict, presentes: dict[str, str], comprobar_conversion: bool = True
) -> dict:
    """Contrato sobre la tabla `bronce` (ya filtrada y con tipos) y su origen `src_prov`.

    `comprobar_conversion=False` omite la comparación con el origen (p. ej. al importar un
    Parquet que ya tiene los tipos del bronce y no conserva el origen).

    Devuelve {"errores": [...], "avisos": [...], "detalle": {...}}.
    """
    errores: list[str] = []
    avisos: list[str] = []
    cols = contrato_mod.comprobar_columnas(presentes, contrato)
    if cols["faltan_requeridas"]:
        errores.append(f"contrato: faltan columnas {cols['faltan_requeridas']}")
    if cols["tipo_distinto"]:
        errores.append(f"contrato: tipo distinto en {cols['tipo_distinto']}")
    if cols["nuevas_desconocidas"]:
        avisos.append(f"contrato: columnas nuevas no clasificadas {nombres_seguros(cols['nuevas_desconocidas'])}")

    filas = con.execute("select count(*) from bronce").fetchone()[0]
    if filas == 0:
        errores.append("contrato: 0 filas en la provincia")
    en_bronce = {r[0] for r in con.execute("describe bronce").fetchall()}

    for col, spec in contrato["columns"].items():
        if col not in en_bronce:
            continue
        # Conversión fallida: había valor en origen y el tipo del bronce no lo admite.
        fallidas = 0
        if comprobar_conversion:
            expr = contrato_mod.expresion_columna(col, spec)
            fallidas = con.execute(
                f'select count(*) from src_prov where "{col}" is not null and {expr} is null'
            ).fetchone()[0]
        if fallidas:
            errores.append(f"contrato: {fallidas} valores de {col} no convierten a {spec['type']}")
        if not spec.get("nullable", True):
            nulos = con.execute(f'select count(*) from bronce where "{col}" is null').fetchone()[0]
            if nulos:
                errores.append(f"contrato: {nulos} nulos en {col} (no admite nulos)")
        if "accepted_values" in spec:
            fuera = con.execute(
                f'select count(*) from bronce where "{col}" is not null and "{col}" not in '
                f"({', '.join(repr(v) for v in spec['accepted_values'])})"
            ).fetchone()[0]
            if fuera:
                avisos.append(f"contrato: {fuera} valores no previstos en {col}")

    if "registration_code" in en_bronce:
        dup = con.execute(
            f"select count(*) from (select {contrato_mod.expresion_codigo()} k from bronce "
            "group by k having k is not null and count(*) > 1)"
        ).fetchone()[0]
        if dup:
            errores.append(f"contrato: {dup} registration_code duplicados (tras normalizar)")
    if "id" in en_bronce:
        dup_id = con.execute("select count(*) - count(distinct id) from bronce").fetchone()[0]
        if dup_id:
            avisos.append(f"contrato: {dup_id} id internos repetidos")
    srid = contrato.get("expected", {}).get("srid")
    if srid and "srid" in en_bronce:
        otro = con.execute(f"select count(*) from bronce where srid is not null and srid <> '{srid}'").fetchone()[0]
        if otro:
            errores.append(f"contrato: {otro} filas con srid distinto de {srid}")
    return {"errores": errores, "avisos": avisos, "detalle": {"filas": filas, "columnas": cols}}


def cobertura(con: duckdb.DuckDBPyConnection, tabla: str = "bronce") -> dict[str, int]:
    """Recuento por celda municipio x tipo de establecimiento: {"6372|46": 9494, ...}."""
    filas = con.execute(
        f"select municipality_id, object_type_id, count(*) from {tabla} group by all order by all"
    ).fetchall()
    return {f"{m}{SEP}{t}": n for m, t, n in filas}


def validar_cobertura(actual: dict[str, int], historicos: list[dict[str, int]], umbrales: dict) -> dict:
    """Compara cada celda y el total con la mediana de las capturas válidas anteriores."""
    if not historicos:
        return {
            "errores": [],
            "avisos": ["cobertura: sin capturas válidas previas, solo contrato"],
            "detalle": {"historicos": 0},
        }
    errores: list[str] = []
    celdas = set(actual) | {k for h in historicos for k in h}
    min_med = umbrales["celda_mediana_min"]
    for celda in sorted(celdas):
        mediana = statistics.median(h.get(celda, 0) for h in historicos)
        n = actual.get(celda, 0)
        mun, tipo = celda.split(SEP)
        if n == 0 and mediana >= umbrales["celda_desaparecida_mediana_min"]:
            errores.append(f"cobertura: desaparece la celda municipio {mun} tipo {tipo} (mediana {mediana:g})")
        elif mediana >= min_med:
            cambio = (n - mediana) / mediana
            if cambio < -umbrales["celda_caida_max"] or cambio > umbrales["celda_subida_max"]:
                errores.append(
                    f"cobertura: municipio {mun} tipo {tipo} {n} frente a mediana {mediana:g} ({cambio:+.1%})"
                )
    total = sum(actual.values())
    total_med = statistics.median(sum(h.values()) for h in historicos)
    desv = (total - total_med) / total_med if total_med else 0.0
    if total_med and abs(desv) > umbrales["total_desviacion_max"]:
        errores.append(f"cobertura: total {total} frente a mediana {total_med:g} ({desv:+.1%})")
    return {
        "errores": errores,
        "avisos": [],
        "detalle": {
            "historicos": len(historicos),
            "total": total,
            "total_mediana": total_med,
            "total_desviacion": round(desv, 4),
        },
    }
