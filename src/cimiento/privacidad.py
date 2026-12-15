"""Pruebas de privacidad sobre salidas (Parquet) y registros (logs).

Lo que nunca debe aparecer:
- En el bronce: columnas fuera de la lista blanca, ni valores con forma de correo o teléfono.
- En los registros de ejecución y en la salida estándar (públicos si el repo lo fuera):
  correos, teléfonos, códigos de registro ni coordenadas. Solo recuentos y estados.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb

RE_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Teléfono español: 9 cifras empezando por 6-9, con prefijo +34/0034 opcional y separadores
# espacio, guion o punto entre cifras («600 111 222», «600-11-12-22», «+34 600.111.222»).
SEP_TEL = r"[ .\-]?"
PATRON_TELEFONO = rf"(?:(?:\+|00)34{SEP_TEL})?[6789](?:{SEP_TEL}[0-9]){{8}}"
RE_TELEFONO = re.compile(rf"(?<![0-9]){PATRON_TELEFONO}(?![0-9])")
# Versión para DuckDB (RE2, sin lookbehind).
RE2_TELEFONO = rf"(^|[^0-9+]){PATRON_TELEFONO}([^0-9]|$)"
# Códigos de registro de OpenRTA: «VUT/SE/NNNNN», «H/SE/NNNNN», «CTC-2016...»...
RE_CODIGO = re.compile(r"\b[A-Za-z.]{1,6}/[A-Za-z]{1,3}/\d{2,}")
# Coordenadas UTM de Sevilla (x ~ 200.000-300.000, y ~ 4.100.000-4.200.000) con decimales.
RE_COORDENADA = re.compile(r"(?<!\d)(?:[1-3]\d{5}|4[01]\d{5})[.,]\d+(?!\d)")

COLUMNAS_PROHIBIDAS = {"holder", "email", "phone", "mobile", "url", "establishment_address", "catastral_ref"}


def problemas_texto(texto: str) -> list[str]:
    """Tipos de dato sensible encontrados en un texto (sin devolver el dato)."""
    tipos = []
    for nombre, patron in (
        ("correo", RE_EMAIL),
        ("telefono", RE_TELEFONO),
        ("codigo_registro", RE_CODIGO),
        ("coordenada", RE_COORDENADA),
    ):
        if patron.search(texto):
            tipos.append(nombre)
    return tipos


RE_HASH = re.compile(r"^[0-9a-f]{32,64}$")


def problemas_registro(obj, _clave: str = "") -> list[str]:
    """Recorre un registro (dict/list) y revisa sus textos. Los hashes hexadecimales se omiten
    (pueden contener 9 dígitos seguidos y no son datos personales)."""
    if isinstance(obj, dict):
        return sorted({p for k, v in obj.items() for p in problemas_registro(v, str(k))})
    if isinstance(obj, list | tuple):
        return sorted({p for v in obj for p in problemas_registro(v, _clave)})
    if isinstance(obj, str) and not RE_HASH.match(obj):
        return problemas_texto(obj)
    return []


def problemas_parquet(ruta: Path, permitidas: set[str]) -> list[str]:
    """Columnas no permitidas o valores con forma de correo/teléfono en un Parquet de bronce."""
    con = duckdb.connect()
    ruta_sql = str(ruta).replace("\\", "/").replace("'", "''")
    con.execute(f"create view p as select * from read_parquet('{ruta_sql}', hive_partitioning = false)")
    tipos = {r[0]: r[1] for r in con.execute("describe p").fetchall()}
    problemas = []
    fuera = sorted(set(tipos) - permitidas)
    if fuera:
        problemas.append(f"columnas fuera de la lista blanca: {fuera}")
    prohibidas = sorted(c for c in tipos if c in COLUMNAS_PROHIBIDAS or c.startswith("guide_"))
    if prohibidas:
        problemas.append(f"columnas personales: {prohibidas}")
    for col, tipo in tipos.items():
        if tipo != "VARCHAR":
            continue
        n_correo, n_tel = con.execute(
            f"""select count(*) filter (where regexp_matches("{col}", '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\\.')),
                       count(*) filter (where regexp_matches("{col}", '{RE2_TELEFONO}'))
                from p"""
        ).fetchone()
        if n_correo:
            problemas.append(f"{col}: {n_correo} valores con forma de correo")
        if n_tel:
            problemas.append(f"{col}: {n_tel} valores con forma de teléfono")
    con.close()
    return problemas
