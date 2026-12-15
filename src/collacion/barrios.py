"""Asignación de los alojamientos de la capital a su barrio oficial.

Se calcula en la ejecución diaria, con las coordenadas a mano, y se guarda en la rama principal
del repo de datos, una vez por captura válida y versión de cartografía, sin sobrescribir nunca:
    asignacion_barrio/capture_date=.../rev=NN/cartografia=<version>/{asignacion.parquet, manifest.json}

El Parquet solo lleva `codigo`, `barrio_id` y `estado`: ni coordenadas ni distancias. Cada ejecución
calcula todo lo que falte (la captura nueva, las que fallaron y, si cambia la cartografía, las que
sigan en la rama geo), así que un fallo se repara en la siguiente mientras no caduquen las coordenadas.
"""

from __future__ import annotations

import datetime as dt
import shutil
import tempfile
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import shapely

import collacion
from collacion import cartografia, contrato, errores, fuente, geo, privacidad
from collacion.almacen import Almacen, Captura, ruta_asignacion
from collacion.cartografia import Cartografia
from collacion.errores import ErrorCaptura

COLUMNAS = ("codigo", "barrio_id", "estado")
ASIGNADO = "asignado"
FUERA = "fuera_de_barrios"  # coordenada utilizable que no cae en ningún polígono
SIN_COORDENADA = "sin_coordenada"
NO_USABLE = "coordenada_no_usable"  # fuera del rango de Andalucía o sin el SRID esperado
ESTADOS = (ASIGNADO, FUERA, SIN_COORDENADA, NO_USABLE)


def barrios_de_puntos(cart: Cartografia, xs, ys) -> tuple[list[str | None], int]:
    """Barrio de cada punto (o None) y cuántos puntos tocan varios barrios.

    Los bordes cuentan como dentro. Si un punto toca varios barrios (borde común o solape), gana
    el `barrio_id` menor: no depende del orden de los datos ni del índice espacial.
    """
    puntos = shapely.points(np.asarray(xs, dtype=float), np.asarray(ys, dtype=float))
    ip, ig = shapely.STRtree(cart.geometrias).query(puntos, predicate="intersects")
    candidatos: dict[int, set[str]] = {}
    for p, g in zip(ip.tolist(), ig.tolist(), strict=True):
        candidatos.setdefault(p, set()).add(cart.barrio_ids[g])
    elegidos = [min(candidatos[i]) if i in candidatos else None for i in range(len(puntos))]
    return elegidos, sum(len(c) > 1 for c in candidatos.values())


def _ruta_sql(ruta: Path) -> str:
    return str(ruta).replace("\\", "/").replace("'", "''")


def calcular(bronce: Path, coordenadas: Path, cart: Cartografia, contrato_: dict, cfg_geo: dict, salida: Path) -> dict:
    """Escribe el Parquet de asignación de una captura y devuelve sus recuentos."""
    municipio = int(contrato_["filter"]["analysis_municipality_id"])
    srid = contrato_["expected"]["srid"]
    (x0, x1), (y0, y1) = cfg_geo["rango_x"], cfg_geo["rango_y"]
    cod = contrato.expresion_codigo()
    with duckdb.connect() as con:
        filas = con.execute(
            f"""with capital as (
                    select {cod} as codigo
                    from read_parquet('{_ruta_sql(bronce)}', hive_partitioning = false)
                    where municipality_id = {municipio}),
                coordenadas as (
                    select {cod} as codigo, coord_x as x, coord_y as y, srid
                    from read_parquet('{_ruta_sql(coordenadas)}', hive_partitioning = false))
                select c.codigo, g.x, g.y, g.codigo is null,
                       case when g.x is null or g.y is null then '{SIN_COORDENADA}'
                            when g.x between {x0} and {x1} and g.y between {y0} and {y1}
                                 and g.srid is not distinct from '{srid}' then null
                            else '{NO_USABLE}' end
                from capital as c left join coordenadas as g on g.codigo = c.codigo
                order by c.codigo"""
        ).fetchall()
        codigos = [f[0] for f in filas]
        if None in codigos or len(set(codigos)) != len(codigos):
            raise ErrorCaptura("E_ASIGNACION", "la captura tiene códigos nulos o repetidos")
        if any(f[3] for f in filas):
            raise ErrorCaptura("E_ASIGNACION", "las coordenadas no corresponden a la captura")
        usables = [i for i, f in enumerate(filas) if f[4] is None]
        barrios, en_varios = barrios_de_puntos(cart, [filas[i][1] for i in usables], [filas[i][2] for i in usables])
        por_fila = dict(zip(usables, barrios, strict=True))
        barrio = [por_fila.get(i) for i in range(len(filas))]
        estado = [f[4] or (ASIGNADO if barrio[i] else FUERA) for i, f in enumerate(filas)]
        tabla = pa.table([pa.array(c, pa.string()) for c in (codigos, barrio, estado)], names=COLUMNAS)
        con.register("asignacion", tabla)
        con.execute(f"copy asignacion to '{_ruta_sql(salida)}' (format parquet, compression zstd)")
    problemas = privacidad.problemas_parquet(salida, set(COLUMNAS))
    if problemas:
        raise ErrorCaptura("E_PRIVACIDAD", "la asignación no pasa la prueba de privacidad")
    return {"filas": len(filas), "estados": {e: estado.count(e) for e in ESTADOS}, "en_varios_barrios": en_varios}


def _asignar_captura(
    alm: Almacen, c: Captura, coordenadas: Path, cart: Cartografia, contrato_: dict, cfg_geo: dict, ahora: dt.datetime
) -> dict:
    staging = alm.nuevo_staging(f"asignacion-{c.fecha}-{c.rev:02d}-{cart.version}", limpiar=True)
    try:
        parquet = staging / "asignacion.parquet"
        recuento = calcular(c.ruta / "openrta.parquet", coordenadas, cart, contrato_, cfg_geo, parquet)
        manifiesto = {
            "capture_date": c.fecha,
            "revision": c.rev,
            "version_cartografia": cart.version,
            "orden_cartografia": cart.orden,
            "cartografia_sha256": cart.sha256,
            "calculada_utc": ahora.isoformat(timespec="seconds"),
            "bronce_sha256": c.manifiesto["ficheros"]["openrta.parquet"]["sha256"],
            "sha256": fuente.sha256_fichero(parquet),
            **recuento,
            "versiones": {
                "collacion": collacion.__version__,
                "shapely": shapely.__version__,
                "geos": shapely.geos_version_string,
            },
        }
        alm.promover_en(staging, ruta_asignacion(c.fecha, c.rev, cart.version), manifiesto)
        return recuento
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def completar(
    alm: Almacen,
    contrato_: dict,
    config: dict,
    ahora: dt.datetime,
    locales: dict[tuple[str, int], Path] | None = None,
) -> dict:
    """Calcula las asignaciones que falten con la cartografía vigente. Se llama con el cerrojo puesto.

    `locales`: coordenadas de esta misma ejecución, para no depender de que la rama geo se haya escrito.
    """
    locales = locales or {}
    cfg_geo = config["geo"]
    rama = cfg_geo.get("rama", "geo")
    cart = cartografia.cargar(config["barrios"])
    alm.apartar_asignaciones_incompletas()
    asignadas = {(c.fecha, c.rev): alm.ordenes_asignados(c) for c in alm.capturas("bronze")}
    if any((v == cart.version) != (o == cart.orden) for previas in asignadas.values() for v, o in previas.items()):
        raise ErrorCaptura("E_CARTOGRAFIA", "el orden de activación no coincide con el de asignaciones ya guardadas")
    # Nunca se añade a una captura una cartografía anterior a las que ya tiene (p. ej. al volver a una
    # antigua): pasaría a decidir y reescribiría versiones.
    pendientes = [c for c in alm.capturas("bronze") if max(asignadas[c.fecha, c.rev].values(), default=0) < cart.orden]
    en_geo = set(geo.entradas_rama(alm.raiz, rama)) if pendientes and geo.es_repo_git(alm.raiz) else set()
    res: dict = {"version_cartografia": cart.version, "calculadas": 0}
    fallos: list[str] = []
    sin_remedio = 0
    with tempfile.TemporaryDirectory(prefix="collacion_barrios_") as tmp:
        for c in pendientes:
            clave = (c.fecha, c.rev)
            try:
                if clave in locales:
                    ruta = locales[clave]
                elif clave in en_geo:
                    ruta = geo.extraer(alm.raiz, c.fecha, c.rev, Path(tmp) / "geo.parquet", rama)
                else:
                    # Coordenadas caducadas: solo es un hueco si no hay asignación con otra cartografía.
                    sin_remedio += not asignadas[clave]
                    continue
                recuento = _asignar_captura(alm, c, ruta, cart, contrato_, cfg_geo, ahora)
                res["calculadas"] += 1
                res["ultima"] = {"capture_date": c.fecha, "rev": c.rev, **recuento}
            except Exception as e:  # una captura que falla no impide asignar las demás
                fallos.append(errores.motivo(e))
    res["fallidas"] = len(fallos)
    res["sin_coordenadas_disponibles"] = int(sin_remedio)
    if fallos:
        res["motivos"] = sorted(set(fallos))
    res["estado"] = "error" if fallos else "ok" if res["calculadas"] else "sin_cambios"
    return res
