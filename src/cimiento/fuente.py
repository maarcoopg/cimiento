"""Descarga de OpenRTA (con reintentos) y carga del JSON en DuckDB."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import duckdb
import requests

from cimiento.errores import ErrorCaptura

CHUNK = 1 << 20
URL_ULTIMA_ACTUALIZACION = "https://datos.juntadeandalucia.es/api/v0/openrta/search/lastUpdateData"
URL_RECUENTO = "https://datos.juntadeandalucia.es/api/v0/openrta/count"
CABECERAS = {"User-Agent": "cimiento-captura/0.1 (datos abiertos; uso no comercial)"}


def sha256_fichero(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(CHUNK), b""):
            h.update(trozo)
    return h.hexdigest()


def descargar(url: str, destino: Path, reintentos: int = 3, espera_s: float = 20.0) -> dict:
    """Descarga en streaming con reintentos y backoff; devuelve metadatos HTTP y sha256."""
    ultimo_error: Exception | None = None
    for intento in range(1, reintentos + 1):
        try:
            return _descargar_una_vez(url, destino) | {"intentos": intento}
        except (requests.RequestException, OSError) as e:
            ultimo_error = e
            if intento < reintentos:
                time.sleep(espera_s * intento)
    raise ErrorCaptura("E_DESCARGA", f"descarga fallida tras {reintentos} intentos ({type(ultimo_error).__name__})")


def _descargar_una_vez(url: str, destino: Path) -> dict:
    h = hashlib.sha256()
    n = 0
    with requests.get(url, stream=True, timeout=(30, 300), allow_redirects=True, headers=CABECERAS) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for trozo in r.iter_content(CHUNK):
                f.write(trozo)
                h.update(trozo)
                n += len(trozo)
        cab = r.headers
        meta = {
            "url": url,
            "url_final": r.url,
            "redirecciones": [x.status_code for x in r.history],
            "status": r.status_code,
            "last_modified": cab.get("Last-Modified"),
            "etag": (cab.get("ETag") or "").strip('"') or None,
            "content_length": int(cab["Content-Length"]) if cab.get("Content-Length") else None,
            "content_type": cab.get("Content-Type"),
            "content_encoding": cab.get("Content-Encoding"),
        }
    # Content-Length mide los bytes transmitidos; si hay compresión HTTP, requests entrega los
    # bytes descomprimidos y la comparación no tiene sentido (solo se compara sin codificación).
    if comparar_longitud(meta["content_length"], meta["content_encoding"], n) is False:
        raise OSError("tamaño recibido distinto de Content-Length")
    meta["bytes_recibidos"] = n
    meta["sha256"] = h.hexdigest()
    return meta


def comparar_longitud(content_length: int | None, content_encoding: str | None, recibidos: int) -> bool | None:
    """True/False si se puede comparar; None si no aplica (sin cabecera o con compresión)."""
    if content_length is None or (content_encoding or "identity").strip().lower() != "identity":
        return None
    return content_length == recibidos


def consultar_json(url: str, reintentos: int = 3) -> dict | int | None:
    """Petición pequeña de control (fecha de datos, recuento). Devuelve None si falla."""
    for intento in range(reintentos):
        try:
            r = requests.get(url, timeout=30, headers=CABECERAS)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            time.sleep(5 * (intento + 1))
    return None


def fecha_fuente() -> str | None:
    """`lastUpdateData`: hora de actualización de los datos según la propia API."""
    dato = consultar_json(URL_ULTIMA_ACTUALIZACION)
    return dato.get("date") if isinstance(dato, dict) else None


def recuento_fuente() -> int | None:
    dato = consultar_json(URL_RECUENTO)
    if isinstance(dato, int):
        return dato
    if isinstance(dato, dict):
        for v in dato.values():
            if isinstance(v, int):
                return v
    return None


def cargar_json(con: duckdb.DuckDBPyConnection, ruta: Path, tabla: str = "src") -> None:
    # sample_size=-1: las claves guide_* solo aparecen en ~1.500 registros.
    ruta_sql = str(ruta).replace("\\", "/").replace("'", "''")
    con.execute(
        f"""create or replace table {tabla} as select * from read_json('{ruta_sql}',
        format='array', sample_size=-1, maximum_object_size=1000000000)"""
    )
