"""Descarga de OpenRTA (con reintentos) y carga del JSON en DuckDB."""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import duckdb
import requests

from collacion.errores import ErrorCaptura

CHUNK = 1 << 20
URL_ULTIMA_ACTUALIZACION = "https://datos.juntadeandalucia.es/api/v0/openrta/search/lastUpdateData"
URL_RECUENTO = "https://datos.juntadeandalucia.es/api/v0/openrta/count"
CABECERAS = {"User-Agent": "collacion-captura/0.1 (datos abiertos; uso no comercial)"}
REDIRECCIONES = {301, 302, 303, 307, 308}
# Barras invertidas, espacios y controles: cada analizador de URL los interpreta a su manera.
RE_URL_AMBIGUA = re.compile(r"[\\\s\x00-\x1f\x7f]")


@dataclass(frozen=True)
class Politica:
    """A qué direcciones se puede conectar: https, sin credenciales y host exacto de la lista."""

    hosts: frozenset[str]
    max_saltos: int

    @classmethod
    def desde_config(cls, config: dict) -> Politica:
        """Lee `fuente` de config/captura.yml. Sin lista de hosts no se descarga nada."""
        cfg = config.get("fuente") or {}
        hosts, max_saltos = cfg.get("hosts_permitidos"), cfg.get("max_saltos")
        if not hosts or not isinstance(hosts, list) or not isinstance(max_saltos, int):
            raise ErrorCaptura("E_CONFIG", "falta fuente.hosts_permitidos o fuente.max_saltos en la configuración")
        return cls(frozenset(hosts), max_saltos)

    def comprobar(self, url: str) -> None:
        """Error si la dirección no cumple. El mensaje nunca incluye la URL (puede llevar credenciales)."""
        motivo = None
        try:
            u = urlsplit(url)
            if RE_URL_AMBIGUA.search(url):
                motivo = "caracteres no admitidos en la URL"
            elif u.scheme != "https":
                motivo = "esquema distinto de https"
            elif "@" in u.netloc:
                motivo = "credenciales en la URL"
            elif u.hostname not in self.hosts:
                motivo = "host fuera de la lista permitida"
            elif u.port not in (None, 443):
                motivo = "puerto distinto de 443"
        except ValueError:
            motivo = "URL no válida"
        if motivo:
            raise ErrorCaptura("E_REDIRECCION", f"dirección de la fuente rechazada: {motivo}")


@contextmanager
def _abrir(url: str, politica: Politica, **opciones) -> Iterator[tuple[requests.Response, list[int]]]:
    """GET que sigue las redirecciones a mano: cada dirección se comprueba ANTES de conectar.

    Entrega la respuesta final (200) y los códigos de las redirecciones seguidas. Un destino no
    permitido es `ErrorCaptura`, que los reintentos no capturan: se aborta a la primera.
    """
    saltos: list[int] = []
    while True:
        politica.comprobar(url)
        with requests.get(url, allow_redirects=False, headers=CABECERAS, **opciones) as r:
            # Segunda barrera: la dirección que dice haber servido la respuesta también debe cumplir.
            politica.comprobar(r.url)
            if r.status_code not in REDIRECCIONES:
                r.raise_for_status()
                if r.status_code != 200:
                    raise requests.HTTPError("respuesta sin contenido completo")
                yield r, saltos
                return
            destino = r.headers.get("Location")
            if not destino:
                raise ErrorCaptura("E_REDIRECCION", "redirección sin destino")
            saltos.append(r.status_code)
            if len(saltos) > politica.max_saltos:
                raise ErrorCaptura("E_REDIRECCION", f"más de {politica.max_saltos} redirecciones")
            if RE_URL_AMBIGUA.search(destino):  # antes de urljoin, que borraría algunos en silencio
                raise ErrorCaptura("E_REDIRECCION", "destino de redirección no válido")
            try:
                url = urljoin(url, destino)
            except ValueError:
                raise ErrorCaptura("E_REDIRECCION", "destino de redirección no válido") from None


def sha256_fichero(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(CHUNK), b""):
            h.update(trozo)
    return h.hexdigest()


def descargar(url: str, destino: Path, politica: Politica, reintentos: int = 3, espera_s: float = 20.0) -> dict:
    """Descarga en streaming con reintentos y backoff; devuelve metadatos HTTP y sha256.

    Un fallo de red se reintenta; una dirección no permitida aborta sin reintentar.
    """
    ultimo_error: Exception | None = None
    for intento in range(1, reintentos + 1):
        try:
            return _descargar_una_vez(url, destino, politica) | {"intentos": intento}
        except (requests.RequestException, OSError) as e:
            ultimo_error = e
            if intento < reintentos:
                time.sleep(espera_s * intento)
    raise ErrorCaptura("E_DESCARGA", f"descarga fallida tras {reintentos} intentos ({type(ultimo_error).__name__})")


def _descargar_una_vez(url: str, destino: Path, politica: Politica) -> dict:
    h = hashlib.sha256()
    n = 0
    with _abrir(url, politica, stream=True, timeout=(30, 300)) as (r, saltos):
        with open(destino, "wb") as f:
            for trozo in r.iter_content(CHUNK):
                f.write(trozo)
                h.update(trozo)
                n += len(trozo)
        cab = r.headers
        meta = {
            "url": url,
            "url_final": r.url,
            "redirecciones": saltos,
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


def consultar_json(url: str, politica: Politica, reintentos: int = 3) -> dict | int | None:
    """Petición pequeña de control (fecha de datos, recuento). Devuelve None si falla la red.

    Una dirección no permitida no es un fallo de red: se propaga y la captura termina en error.
    """
    for intento in range(reintentos):
        try:
            with _abrir(url, politica, timeout=30) as (r, _saltos):
                return r.json()
        except (requests.RequestException, ValueError):
            time.sleep(5 * (intento + 1))
    return None


def fecha_fuente(politica: Politica) -> str | None:
    """`lastUpdateData`: hora de actualización de los datos según la propia API."""
    dato = consultar_json(URL_ULTIMA_ACTUALIZACION, politica)
    return dato.get("date") if isinstance(dato, dict) else None


def recuento_fuente(politica: Politica) -> int | None:
    """Registros que dice tener la API en toda Andalucía (control de transporte)."""
    dato = consultar_json(URL_RECUENTO, politica)
    # Forma observada: {"count": {"result": N}}. Cualquier otra se trata como «sin recuento».
    for clave in ("count", "result"):
        dato = dato.get(clave) if isinstance(dato, dict) else None
    return dato if isinstance(dato, int) and not isinstance(dato, bool) else None


def cargar_json(con: duckdb.DuckDBPyConnection, ruta: Path, tabla: str = "src") -> None:
    # sample_size=-1: las claves guide_* solo aparecen en ~1.500 registros.
    ruta_sql = str(ruta).replace("\\", "/").replace("'", "''")
    con.execute(
        f"""create or replace table {tabla} as select * from read_json('{ruta_sql}',
        format='array', sample_size=-1, maximum_object_size=1000000000)"""
    )
