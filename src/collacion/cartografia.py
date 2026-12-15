"""Cartografía oficial de barrios (IDE.SEVILLA): descarga, validación y lectura de la copia versionada.

La capa vive en este repositorio, en `cartografia/barrios/<version>/`:
    barrios.geojson   110 polígonos en EPSG:25830, en forma canónica (orden, anillos y milímetros)
    manifest.json     origen, fechas, sha256, licencia, atribución y resultado de la validación
    licencia.json     copia de los metadatos de la ficha oficial que declaran la licencia

`orden_activacion` (en el manifiesto) es un entero revisado que ordena las cartografías: no se cambia ni se
repite, porque las versiones del alojamiento se deciden con la más antigua que compartan dos capturas.

`version_cartografia` es el hash del contenido canónico: mismas geometrías y nombres, misma versión.
La descarga es una orden aparte (`descargar-barrios`); la captura diaria solo lee la copia, cuya
versión vigente se fija a mano en `barrios.version` de config/captura.yml.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import shapely
from shapely.geometry import mapping, shape

import collacion
from collacion import fuente, privacidad
from collacion.errores import ErrorCaptura

CRS = "EPSG:25830"
FICHERO = "barrios.geojson"
RE_VERSION = re.compile(r"^[0-9a-f]{16,64}$")
DECIMALES = 3  # milímetros: elimina el ruido de coma flotante de la reproyección del servidor


@dataclass(frozen=True)
class Cartografia:
    """Polígonos ordenados por `barrio_id`; un barrio puede tener varios."""

    version: str
    sha256: str
    orden: int
    barrio_ids: tuple[str, ...]
    geometrias: tuple[shapely.Geometry, ...]


def id_barrio(distrito: int, nombre: str) -> str:
    """Clave legible y estable: distrito y nombre. El FID de la capa puede cambiar al reeditarla."""
    ascii_ = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return f"{distrito:02d}-{re.sub(r'[^a-z0-9]+', '-', ascii_).strip('-')}"


def canonico(capa: dict) -> bytes:
    """GeoJSON propio a partir del de la fuente: mismo contenido, mismos bytes."""
    _comprobar_crs(capa)
    elementos = []
    for f in capa.get("features") or []:
        p = f.get("properties") or {}
        nombre, distrito, distrito_nombre = p.get("Barrio"), p.get("DISTRITO"), p.get("DISTRITO_N")
        if not (nombre and distrito_nombre and isinstance(distrito, int | float) and distrito == int(distrito)):
            raise ErrorCaptura("E_CARTOGRAFIA", "hay polígonos sin nombre o sin distrito")
        nombre = " ".join(str(nombre).split())
        geom = shapely.transform(shape(f["geometry"]), lambda c: c.round(DECIMALES))
        elementos.append(
            {
                "type": "Feature",
                "properties": {
                    "barrio_id": id_barrio(int(distrito), nombre),
                    "barrio": nombre,
                    "distrito_id": int(distrito),
                    "distrito": " ".join(str(distrito_nombre).split()),
                },
                "geometry": mapping(shapely.normalize(geom)),
            }
        )
    lineas = sorted((e["properties"]["barrio_id"], json.dumps(e, ensure_ascii=False)) for e in elementos)
    cabecera = '{"type": "FeatureCollection", "crs": {"type": "name", "properties": {"name": "' + CRS + '"}}, '
    return (cabecera + '"features": [\n' + ",\n".join(x for _, x in lineas) + "\n]}\n").encode()


def version_de(contenido: bytes) -> str:
    """Prefijo del sha256. Se alarga si por azar parece un teléfono: esta versión sale en los registros."""
    h = hashlib.sha256(contenido).hexdigest()
    return next(h[:n] for n in range(16, 65) if not privacidad.problemas_texto(h[:n]))


def _comprobar_crs(capa: dict) -> None:
    nombre = ((capa.get("crs") or {}).get("properties") or {}).get("name")
    if nombre != CRS:
        raise ErrorCaptura("E_CARTOGRAFIA", f"la capa no declara el sistema de referencia {CRS}")


def validar(contenido: bytes, cfg: dict) -> tuple[tuple[str, ...], tuple[shapely.Geometry, ...], dict]:
    """Comprueba la capa canónica. Devuelve claves, geometrías y un resumen; error si algo no cumple."""
    capa = json.loads(contenido)
    _comprobar_crs(capa)
    fs = capa["features"]
    ids = tuple(f["properties"]["barrio_id"] for f in fs)
    geoms = tuple(shape(f["geometry"]) for f in fs)
    fallos = []
    if len(fs) != cfg["poligonos"]:
        fallos.append(f"{len(fs)} polígonos en vez de {cfg['poligonos']}")
    if list(ids) != sorted(ids):
        fallos.append("los polígonos no están ordenados por barrio_id")
    malas = sum(not (g.geom_type in ("Polygon", "MultiPolygon") and g.is_valid and not g.is_empty) for g in geoms)
    if malas:
        fallos.append(f"{malas} geometrías no válidas")
    nombres = {(f["properties"]["distrito_id"], f["properties"]["barrio"]) for f in fs}
    if len(nombres) != len(set(ids)):
        fallos.append("dos barrios distintos comparten barrio_id")
    # Un nombre repetido en el mismo distrito es un barrio en varias piezas, pero solo si ya se revisó.
    repetidos = {i for i in ids if ids.count(i) > 1}
    if repetidos != set(cfg.get("multiparte") or []):
        fallos.append(f"barrios con varios polígonos distintos de los revisados: {sorted(repetidos)}")
    (x0, x1), (y0, y1) = cfg["rango_x"], cfg["rango_y"]
    if any(b[0] < x0 or b[2] > x1 or b[1] < y0 or b[3] > y1 for b in (g.bounds for g in geoms if not g.is_empty)):
        fallos.append("hay geometrías fuera del entorno de Sevilla (¿otro sistema de referencia?)")
    solape = 0.0
    if not malas:
        a, b = shapely.STRtree(geoms).query(geoms, predicate="intersects")
        solape = max((geoms[i].intersection(geoms[j]).area for i, j in zip(a, b, strict=True) if i < j), default=0.0)
        if solape > cfg["solape_max_m2"]:
            fallos.append(f"hay barrios que se solapan {solape:.1f} m2 (máximo {cfg['solape_max_m2']})")
    if fallos:
        raise ErrorCaptura("E_CARTOGRAFIA", "; ".join(fallos))
    resumen = {"poligonos": len(fs), "barrios": len(set(ids)), "multiparte": sorted(repetidos)}
    return ids, geoms, resumen | {"solape_maximo_m2": round(solape, 3)}


def directorio(cfg: dict) -> Path:
    return collacion.raiz() / cfg["directorio"]


def ordenes_activacion(cfg: dict) -> dict[str, int]:
    """Orden de activación de cada cartografía guardada; error si falta, no es un entero positivo o se repite."""
    ordenes = {}
    for m in sorted(directorio(cfg).glob("*/manifest.json")):
        orden = json.loads(m.read_text(encoding="utf-8")).get("orden_activacion")
        if not isinstance(orden, int) or isinstance(orden, bool) or orden < 1:
            raise ErrorCaptura("E_CARTOGRAFIA", "hay una cartografía sin orden_activacion válido")
        ordenes[m.parent.name] = orden
    if len(set(ordenes.values())) != len(ordenes):
        raise ErrorCaptura("E_CARTOGRAFIA", "dos cartografías tienen el mismo orden_activacion")
    return ordenes


def cargar(cfg: dict) -> Cartografia:
    """Lee la versión vigente y comprueba su hash y su validez."""
    version = str(cfg["version"])
    if not RE_VERSION.match(version):
        raise ErrorCaptura("E_CONFIG", "barrios.version no tiene forma de versión de cartografía")
    ruta = directorio(cfg) / version / FICHERO
    if not ruta.is_file():
        raise ErrorCaptura("E_CARTOGRAFIA", f"no existe la cartografía {version}")
    contenido = ruta.read_bytes()
    if version_de(contenido) != version:
        raise ErrorCaptura("E_CARTOGRAFIA", f"el contenido de la cartografía {version} no coincide con su hash")
    ids, geoms, _ = validar(contenido, cfg)
    orden = ordenes_activacion(cfg).get(version)
    if orden is None:
        raise ErrorCaptura("E_CARTOGRAFIA", f"la cartografía {version} no tiene manifiesto")
    return Cartografia(version, hashlib.sha256(contenido).hexdigest(), orden, ids, geoms)


def guardar(capa: dict, cfg: dict, origen: dict, licencia: dict | None = None) -> dict:
    """Valida la capa y la escribe como versión nueva. Si esa versión ya existe no toca nada."""
    contenido = canonico(capa)
    _, _, resumen = validar(contenido, cfg)
    version = version_de(contenido)
    destino = directorio(cfg) / version
    if (destino / "manifest.json").is_file():
        return {"estado": "sin_cambios", "version_cartografia": version} | resumen
    orden = max(ordenes_activacion(cfg).values(), default=0) + 1
    destino.mkdir(parents=True, exist_ok=True)
    (destino / FICHERO).write_bytes(contenido)
    if licencia is not None:
        _escribir_json(destino / "licencia.json", licencia)
    manifiesto = {
        "version_cartografia": version,
        "orden_activacion": orden,
        "fichero": FICHERO,
        "sha256": hashlib.sha256(contenido).hexdigest(),
        "bytes": len(contenido),
        "crs": CRS,
        "validacion": resumen,
    }
    _escribir_json(destino / "manifest.json", manifiesto | origen)
    return {"estado": "ok", "version_cartografia": version} | resumen


def _escribir_json(ruta: Path, obj: dict) -> None:
    ruta.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def descargar(cfg: dict) -> dict:
    """Descarga la capa oficial y la ficha con su licencia. No cambia la versión vigente."""
    o = cfg["origen"]
    politica = fuente.Politica(frozenset(o["hosts_permitidos"]), 5)
    url_capa = f"{o['url_capa']}/query?where=1%3D1&outFields=Barrio,DISTRITO,DISTRITO_N&outSR=25830&f=geojson"
    with tempfile.TemporaryDirectory(prefix="collacion_barrios_") as tmp:

        def pedir(url: str) -> tuple[dict, str]:
            ruta = Path(tmp) / "respuesta.json"
            meta = fuente.descargar(url, ruta, politica)
            try:
                return json.loads(ruta.read_text(encoding="utf-8")), meta["sha256"]
            except ValueError:
                raise ErrorCaptura("E_CARTOGRAFIA", "la respuesta de la fuente no es JSON") from None

        capa, sha_capa = pedir(url_capa)
        info, _ = pedir(f"{o['url_capa']}?f=json")
        ficha, sha_ficha = pedir(o["url_ficha"])
    if capa.get("exceededTransferLimit") or (capa.get("properties") or {}).get("exceededTransferLimit"):
        raise ErrorCaptura("E_CARTOGRAFIA", "la fuente ha devuelto la capa incompleta")
    texto_licencia = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", ficha.get("licenseInfo") or "")).split())
    if "CC BY 4.0" not in texto_licencia or info.get("serviceItemId") != ficha.get("id"):
        raise ErrorCaptura("E_LICENCIA", "la ficha oficial ya no declara CC BY 4.0 para esta capa: revisar a mano")
    ahora = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    editada = (info.get("editingInfo") or {}).get("dataLastEditDate")
    origen = {
        "fuente": "IDE.SEVILLA, capa «Barrios» (Gerencia de Urbanismo, Ayuntamiento de Sevilla)",
        "url": url_capa,
        "url_ficha": o["url_ficha"],
        "descargada_utc": ahora,
        "datos_editados_utc": dt.datetime.fromtimestamp(editada / 1000, dt.UTC).isoformat() if editada else None,
        "sha256_respuesta": sha_capa,
        "licencia": "CC BY 4.0",
        "licencia_url": "https://creativecommons.org/licenses/by/4.0/deed.es",
        "atribucion": o["atribucion"],
        "transformaciones": "coordenadas redondeadas al milímetro, orden y anillos normalizados, campos renombrados",
    }
    campos = ("id", "title", "type", "owner", "orgId", "url", "access", "created", "modified", "tags", "licenseInfo")
    licencia = {
        "consultada_utc": ahora,
        "url": o["url_ficha"],
        "sha256_respuesta": sha_ficha,
        "licencia_declarada": texto_licencia,
        "ficha": {c: ficha.get(c) for c in campos},
    }
    return guardar(capa, cfg, origen, licencia)
