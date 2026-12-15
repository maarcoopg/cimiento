"""Captura diaria (F2): descarga, valida, archiva en bronce o cuarentena y registra la ejecución.

Flujo (PLAN §3.1-3.2):
1. Aparta promociones interrumpidas (revisiones sin manifiesto).
2. Descarga el JSON completo a un temporal fuera del repo (se borra al terminar), solo desde los
   hosts permitidos (cada redirección se comprueba antes de seguirla), y sanea sus metadatos
   (ETag, URL, fechas); lo que no tiene el formato esperado se descarta con aviso.
3. Si sha256 + versión de procesamiento coinciden con la última captura válida: «sin_cambios».
   Si coinciden con una cuarentena posterior: sigue siendo «cuarentena» (salida 3), sin rev nueva.
4. Filtra la provincia, aplica la lista blanca y separa coordenadas (bronce-geo) validadas.
5. Contrato + cobertura (mediana de las últimas 7 fechas con observación) + coordenadas:
   bronce si todo pasa; cuarentena (con motivos) si no.
6. Privacidad del Parquet y del manifiesto completo: si falla, no se guarda nada (error).
7. Promoción atómica: staging -> ruta final -> manifiesto (lo último).
8. Rama `geo`: añade la captura (válida o en cuarentena), repara la última válida si falta y
   la fuente es la misma, y aplica la caducidad por fecha (90 días) en todas las ejecuciones.
9. Barrios: asigna los alojamientos de la capital (esta captura y las que falten). Si falla, la
   captura no se ve afectada: queda un aviso y se repara en la siguiente ejecución.
10. Siempre: una línea saneada en ops/pipeline_runs.jsonl; esa misma línea es la salida.
"""

from __future__ import annotations

import datetime as dt
import email.utils
import json
import re
import secrets
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlparse

import duckdb
import yaml

import cimiento
from cimiento import contrato as contrato_mod
from cimiento import errores, fuente, geo, privacidad, validacion
from cimiento.almacen import Almacen, Captura, ruta_relativa
from cimiento.errores import ErrorCaptura

Descargador = Callable[[str, Path], dict]
Consultas = Callable[[], dict]

RE_SHA256 = re.compile(r"^[0-9a-f]{64}$")
RE_ETAG = re.compile(r"^[0-9a-fA-F]{32}(-[0-9]+)?$")


def cargar_config(ruta: Path | None = None) -> dict:
    with open(ruta or cimiento.raiz() / "config" / "captura.yml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def sha_codigo() -> str | None:
    try:
        r = subprocess.run(
            ["git", "-C", str(cimiento.raiz()), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        )
        sha = r.stdout.strip()
        return sha if re.fullmatch(r"[0-9a-f]{40}", sha) else None
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


# Última versión del paquete que cambió lo que la captura acepta o guarda en el bronce. Se sube a mano
# solo en ese caso: una versión que toca otra capa no debe crear otra revisión de la misma fuente.
VERSION_REGLAS = "0.3.0"


def version_proceso(contrato: dict) -> str:
    """Lo que, si cambia, obliga a reevaluar una fuente ya vista (no basta el sha256)."""
    return f"contrato-v{contrato['version']}+cimiento-{VERSION_REGLAS}"


def _versiones(contrato: dict) -> dict:
    return {
        "cimiento": cimiento.__version__,
        "codigo_sha": sha_codigo(),
        "contrato": contrato["version"],
        "duckdb": duckdb.__version__,
        "proceso": version_proceso(contrato),
    }


def _consultas_reales(politica: fuente.Politica) -> dict:
    return {"fecha_fuente": fuente.fecha_fuente(politica), "recuento_api": fuente.recuento_fuente(politica)}


def _ruta_sql(ruta: Path) -> str:
    return str(ruta).replace("\\", "/").replace("'", "''")


def _info_parquet(con: duckdb.DuckDBPyConnection, ruta: Path, cols: dict) -> dict:
    return {
        "sha256": fuente.sha256_fichero(ruta),
        "bytes": ruta.stat().st_size,
        "filas": con.execute(
            f"select count(*) from read_parquet('{_ruta_sql(ruta)}', hive_partitioning = false)"
        ).fetchone()[0],
        "columnas": cols,
    }


# ---- metadatos ------------------------------------------------------------------------------


def sanear_metadatos(meta: dict, extra: dict, contrato: dict) -> tuple[dict, list[str]]:
    """Metadatos de la fuente con formato comprobado. Lo que no encaja se descarta (None) con aviso."""
    avisos: list[str] = []
    sha = meta.get("sha256")
    if not (isinstance(sha, str) and RE_SHA256.match(sha)):
        raise ErrorCaptura("E_METADATO", "sha256 de la descarga con formato inesperado")
    res: dict = {"sha256": sha}

    n = meta.get("bytes_recibidos")
    res["bytes"] = n if isinstance(n, int) and n >= 0 else None

    etag = meta.get("etag")
    if etag is not None:
        etag = str(etag).strip().removeprefix("W/").strip('"')
        if not RE_ETAG.match(etag):
            avisos.append("E_METADATO: ETag con formato inesperado; descartado")
            etag = None
    res["etag"] = etag.lower() if etag else None

    hosts = {urlparse(contrato["source"]["url"]).hostname, contrato["source"].get("redirect_host")}
    for clave in ("url", "url_final"):
        url = meta.get(clave)
        if url is None:
            res[clave] = None
            continue
        u = urlparse(str(url))
        if u.scheme == "https" and u.hostname in hosts and not u.username and not u.password:
            res[clave] = u.geturl()
        else:
            avisos.append(f"E_METADATO: {clave} con esquema o host inesperado; descartada")
            res[clave] = None

    res["last_modified"] = None
    if meta.get("last_modified") is not None:
        try:
            res["last_modified"] = email.utils.parsedate_to_datetime(str(meta["last_modified"])).isoformat()
        except (TypeError, ValueError):
            avisos.append("E_METADATO: Last-Modified no parseable; descartado")

    res["fecha_fuente"] = None
    ff = extra.get("fecha_fuente")
    if ff is not None:
        try:
            res["fecha_fuente"] = dt.datetime.fromisoformat(str(ff).replace("Z", "+00:00")).isoformat()
        except ValueError:
            avisos.append("E_METADATO: lastUpdateData no parseable; descartada")
    elif extra:
        avisos.append("transporte: la API no devolvió lastUpdateData (fecha_fuente nula)")

    rec = extra.get("recuento_api")
    res["recuento_api"] = rec if isinstance(rec, int) and not isinstance(rec, bool) and rec >= 0 else None
    if extra and res["recuento_api"] is None:
        avisos.append("transporte: la API no devolvió el recuento de control")
    res["intentos"] = meta.get("intentos") if isinstance(meta.get("intentos"), int) else None
    return res, avisos


# ---- coordenadas ----------------------------------------------------------------------------


def construir_geo(con: duckdb.DuckDBPyConnection, contrato: dict, config_geo: dict) -> dict:
    """Crea `bronce_geo` desde `src_prov` y cuenta las coordenadas no usables.

    No es usable la coordenada nula, no convertible, no finita, fuera de rango o sin el SRID esperado.
    Si superan `max_no_usables_pct`, la captura va a cuarentena; por debajo solo se avisa.
    """
    cols = contrato["geo_columns"]
    partes = []
    for c, spec in cols.items():
        expr = contrato_mod.expresion_columna(c, spec)
        if spec["type"] == "DOUBLE":
            expr = f"case when isfinite({expr}) then {expr} end"
        partes.append(f'{expr} as "{c}"')
    con.execute(f"create table bronce_geo as select {', '.join(partes)} from src_prov")

    def con_dato(c: str) -> str:
        return f"(\"{c}\" is not null and trim(cast(\"{c}\" as varchar)) not in ('', '-'))"

    conv = {}
    for c in ("coord_x", "coord_y"):
        expr = contrato_mod.expresion_columna(c, cols[c])
        conv[c] = con.execute(
            f"""select count(*) filter (where {con_dato(c)} and {expr} is null),
                       count(*) filter (where {expr} is not null and not isfinite({expr}))
                from src_prov"""
        ).fetchone()
    (x0, x1), (y0, y1) = config_geo.get("rango_x", [0, 650000]), config_geo.get("rango_y", [3980000, 4320000])
    srid = contrato["expected"]["srid"]
    total, nulas, fuera, sin_srid, no_usables = con.execute(
        f"""with marcas as (
                select coord_x is null or coord_y is null as nula,
                       not (coord_x between {x0} and {x1} and coord_y between {y0} and {y1}) as fuera,
                       srid is distinct from '{srid}' as sin_srid
                from bronce_geo)
            select count(*), count(*) filter (where nula), count(*) filter (where not nula and fuera),
                   count(*) filter (where not nula and sin_srid),
                   count(*) filter (where nula or fuera or sin_srid)
            from marcas"""
    ).fetchone()
    avisos, errores_ = [], []
    for c, (no_conv, no_fin) in conv.items():
        if no_conv:
            avisos.append(f"geo: {no_conv} valores de {c} no convertibles a número (quedan nulos)")
        if no_fin:
            avisos.append(f"geo: {no_fin} valores de {c} no finitos (quedan nulos)")
    if fuera:
        avisos.append(f"geo: {fuera} coordenadas fuera del rango aproximado de Andalucía")
    if sin_srid:
        avisos.append(f"geo: {sin_srid} coordenadas sin el sistema de referencia {srid}")
    pct = no_usables / total if total else 0.0
    maximo = config_geo.get("max_no_usables_pct", 0.15)
    if pct > maximo:
        errores_.append(f"geo: {pct:.1%} de filas sin coordenadas usables (máximo {maximo:.0%})")
    return {
        "avisos": avisos,
        "errores": errores_,
        "detalle": {
            "filas": total,
            "nulas": nulas,
            "fuera_rango": fuera,
            "sin_srid": sin_srid,
            "no_usables": no_usables,
            "no_usables_pct": round(pct, 4),
        },
    }


# ---- captura --------------------------------------------------------------------------------


def capturar(
    datos: Path,
    *,
    contrato: dict | None = None,
    config: dict | None = None,
    descargador: Descargador | None = None,
    consultas: Consultas | None = None,
    ahora: dt.datetime | None = None,
) -> dict:
    """Ejecuta una captura completa y devuelve el registro saneado que se escribió en ops/."""
    t0 = time.monotonic()
    contrato = contrato or contrato_mod.cargar_contrato()
    config = config or cargar_config()
    inicio = ahora or dt.datetime.now(dt.UTC)
    run_id = f"{inicio.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"
    registro: dict = {
        "run_id": run_id,
        "tipo": "captura",
        "inicio_utc": inicio.isoformat(timespec="seconds"),
        "capture_date": inicio.strftime("%Y-%m-%d"),
        "estado": "error",
        "motivos": [],
        "avisos": [],
        "versiones": _versiones(contrato),
    }
    alm = Almacen(datos)
    alm.preparar()
    ctx: dict = {"tmpdir": Path(tempfile.mkdtemp(prefix="cimiento_")), "staging": None, "coordenadas": {}}
    try:
        with alm.cerrojo():
            try:
                _capturar(alm, registro, ctx, contrato, config, descargador, consultas, inicio)
            except Exception as e:
                registro["estado"] = "error"
                registro["motivos"].append(errores.motivo(e))
            # También si la captura falla: puede haber asignaciones anteriores que reparar.
            _asignar_barrios(alm, registro, contrato, config, inicio, ctx["coordenadas"])
    except Exception as e:
        registro["estado"] = "error"
        registro["motivos"].append(errores.motivo(e))
    finally:
        if ctx["staging"] is not None:
            shutil.rmtree(ctx["staging"], ignore_errors=True)
        shutil.rmtree(ctx["tmpdir"], ignore_errors=True)
        registro["fin_utc"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        registro["duracion_s"] = round(time.monotonic() - t0, 1)
    return registrar(alm, registro)


def _capturar(alm, registro, ctx, contrato, config, descargador, consultas, inicio) -> None:
    fecha = registro["capture_date"]
    hoy = inicio.date()
    tmpdir: Path = ctx["tmpdir"]
    cfg_geo = config.get("geo", {})
    vp = version_proceso(contrato)
    anadir_geo: list[tuple[str, int, Path, bytes]] = []

    apartadas = alm.barrer_incompletas()
    if apartadas:
        registro["avisos"].append(f"{len(apartadas)} revisiones incompletas apartadas: {apartadas}")

    # 0. ¿Tiene la rama geo la última captura válida?
    validas = alm.capturas("bronze")
    ultima = validas[-1] if validas else None
    es_git = geo.es_repo_git(alm.raiz)
    geo_falta = bool(
        es_git
        and ultima is not None
        and ultima.manifiesto.get("geo")
        and ultima.fecha >= (hoy - dt.timedelta(days=cfg_geo.get("retener_dias", 90))).isoformat()
        and (ultima.fecha, ultima.rev) not in geo.entradas_rama(alm.raiz, cfg_geo.get("rama", "geo"))
    )

    # 1. Descarga y metadatos
    crudo = tmpdir / "openrta.json"
    desc = config.get("descarga", {})
    if descargador is not None:
        meta = descargador(contrato["source"]["url"], crudo)
    else:
        politica = fuente.Politica.desde_config(config)
        meta = fuente.descargar(
            contrato["source"]["url"], crudo, politica, desc.get("reintentos", 3), desc.get("espera_s", 20)
        )
    meta_s, avisos_meta = sanear_metadatos(meta, {}, contrato)
    registro["fuente"] = {k: meta_s[k] for k in ("sha256", "bytes", "last_modified", "etag", "intentos")}
    registro["avisos"] += avisos_meta

    # 2. ¿Fuente ya vista con el mismo procesamiento?
    ultima_clave = (ultima.fecha, ultima.rev) if ultima else ("", -1)
    comparables: list[Captura] = ([ultima] if ultima else []) + [
        c for c in alm.capturas("quarantine") if (c.fecha, c.rev) > ultima_clave
    ]
    igual = next(
        (
            c
            for c in reversed(comparables)
            if c.manifiesto.get("fuente_sha256") == meta_s["sha256"] and c.manifiesto.get("version_proceso") == vp
        ),
        None,
    )
    if igual is not None:
        registro["igual_a"] = ruta_relativa(igual.zona, igual.fecha, igual.rev).as_posix()
        if igual.zona == "quarantine":
            # La observación se registra, pero sigue en cuarentena hasta liberarla a mano.
            registro["estado"] = "cuarentena"
            registro["motivos"] = list(igual.manifiesto.get("motivos", []))
            registro["avisos"].append("fuente idéntica a una captura en cuarentena: no se crea revisión")
        else:
            registro["estado"] = "sin_cambios"
            if geo_falta and igual is ultima:
                # Misma fuente que la última válida: se pueden regenerar sus coordenadas.
                con = duckdb.connect()
                _cargar_provincia(con, crudo, contrato)
                construir_geo(con, contrato, cfg_geo)
                ruta_geo = tmpdir / "geo.parquet"
                con.execute(f"copy bronce_geo to '{_ruta_sql(ruta_geo)}' (format parquet, compression zstd)")
                con.close()
                anadir_geo.append(_entrada_geo(ultima.fecha, ultima.rev, ruta_geo))
                registro["avisos"].append("geo: reparada la última captura válida (faltaba en la rama)")
                geo_falta = False
        _cerrar_geo(alm, registro, cfg_geo, hoy, anadir_geo, geo_falta, es_git)
        return

    extra = consultas() if consultas is not None else _consultas_reales(fuente.Politica.desde_config(config))
    meta_s, avisos_meta = sanear_metadatos(meta, extra, contrato)
    registro["avisos"] += [a for a in avisos_meta if a not in registro["avisos"]]
    registro["fecha_fuente"] = meta_s["fecha_fuente"]

    # 3. Carga, filtro y lista blanca
    con = duckdb.connect()
    presentes, filas_fuente = _cargar_provincia(con, crudo, contrato)
    con.execute(
        f"create table bronce as select {contrato_mod.expresion_select(contrato['columns'], set(presentes))} "
        "from src_prov"
    )
    errores_: list[str] = []
    info_geo = None
    if set(contrato["geo_columns"]) <= set(presentes):
        v_geo = construir_geo(con, contrato, cfg_geo)
        errores_ += v_geo["errores"]
        registro["avisos"] += v_geo["avisos"]
        registro["coordenadas"] = v_geo["detalle"]

    # 4. Validaciones
    v_contrato = validacion.validar_contrato(con, contrato, presentes)
    errores_ = list(v_contrato["errores"]) + errores_
    registro["avisos"] += v_contrato["avisos"]
    recuento = meta_s["recuento_api"]
    registro["recuento"] = {"api": recuento, "fichero": filas_fuente}
    tolerancia = config["fuente"].get("recuento_tolerancia", 0.001)
    if recuento is not None and abs(recuento - filas_fuente) > tolerancia * max(recuento, filas_fuente):
        registro["avisos"].append(
            f"transporte: la API cuenta {recuento} registros y el fichero {filas_fuente} (tolerancia {tolerancia:.2%})"
        )
    cob: dict[str, int] = {}
    if {"municipality_id", "object_type_id"} <= set(presentes):
        cob = validacion.cobertura(con)
        umbrales = config["cobertura"]
        historicos = [c.manifiesto.get("cobertura") for c in alm.observaciones_efectivas(umbrales["historico_max"])]
        v_cob = validacion.validar_cobertura(cob, [h for h in historicos if h], umbrales)
        errores_ += v_cob["errores"]
        registro["avisos"] += v_cob["avisos"]
        registro["cobertura"] = v_cob["detalle"]

    # 5. Ficheros: bronce en staging; geo en un temporal (nunca en el árbol del repo de datos)
    staging = ctx["staging"] = alm.nuevo_staging(registro["run_id"])
    parquet = staging / "openrta.parquet"
    con.execute(f"copy bronce to '{_ruta_sql(parquet)}' (format parquet, compression zstd)")
    cols_bronce = {r[0]: r[1] for r in con.execute("describe bronce").fetchall()}
    ficheros = {"openrta.parquet": _info_parquet(con, parquet, cols_bronce)}
    ruta_geo = tmpdir / "geo.parquet"
    if registro.get("coordenadas") is not None:
        con.execute(f"copy bronce_geo to '{_ruta_sql(ruta_geo)}' (format parquet, compression zstd)")
        info_geo = _info_parquet(con, ruta_geo, {c: s["type"] for c, s in contrato["geo_columns"].items()})
    con.close()

    # 6. Privacidad del Parquet: si falla no se guarda nada.
    problemas = privacidad.problemas_parquet(parquet, set(contrato["columns"]))
    if problemas:
        raise ErrorCaptura("E_PRIVACIDAD", f"el bronce no pasa la prueba de privacidad: {problemas}")

    # 7. Manifiesto (comprobado entero) y promoción
    zona = "quarantine" if errores_ else "bronze"
    rev = alm.siguiente_rev(fecha)
    manifiesto = {
        "fuente": "openrta",
        "estado": "cuarentena" if errores_ else "valida",
        "motivos": errores_,
        "avisos": registro["avisos"],
        "capture_date": fecha,
        "revision": rev,
        "captura_utc": registro["inicio_utc"],
        "run_id": registro["run_id"],
        "version_proceso": vp,
        "fecha_fuente": meta_s["fecha_fuente"],
        "fuente_last_modified": meta_s["last_modified"],
        "fuente_etag": meta_s["etag"],
        "fuente_url": meta_s["url"],
        "fuente_url_final": meta_s["url_final"],
        "fuente_sha256": meta_s["sha256"],
        "fuente_bytes": meta_s["bytes"],
        "fuente_filas_andalucia": filas_fuente,
        "recuento_api": recuento,
        "filtro": {"province_id": int(contrato["filter"]["province_id"])},
        "contrato_version": contrato["version"],
        "versiones": registro["versiones"],
        "ficheros": ficheros,
        "geo": {k: info_geo[k] for k in ("sha256", "bytes", "filas")} if info_geo else None,
        "coordenadas": registro.get("coordenadas"),
        "cobertura": cob,
    }
    problemas = privacidad.problemas_registro(manifiesto)
    if problemas:
        raise ErrorCaptura("E_PRIVACIDAD", f"el manifiesto contiene datos sensibles: {problemas}")
    alm.promover(staging, zona, fecha, rev, manifiesto)
    ctx["staging"] = None
    registro.update(
        estado="cuarentena" if errores_ else "ok",
        motivos=errores_,
        zona=zona,
        rev=rev,
        ruta=ruta_relativa(zona, fecha, rev).as_posix(),
        filas_fuente=filas_fuente,
        filas_bronce=ficheros["openrta.parquet"]["filas"],
    )

    # 8. Rama geo: la captura nueva (también en cuarentena, por si se libera) + caducidad
    if info_geo:
        anadir_geo.append(_entrada_geo(fecha, rev, ruta_geo))
    if zona == "bronze":
        geo_falta = False  # la última válida pasa a ser esta, que sí se añade
        if info_geo:
            ctx["coordenadas"][(fecha, rev)] = ruta_geo
    _cerrar_geo(alm, registro, cfg_geo, hoy, anadir_geo, geo_falta, es_git)


def _cargar_provincia(con, crudo: Path, contrato: dict) -> tuple[dict[str, str], int]:
    fuente.cargar_json(con, crudo)
    presentes = contrato_mod.columnas_fuente(con)
    if "province_id" not in presentes:
        raise ErrorCaptura("E_CONTRATO", "la fuente no trae province_id: no se puede filtrar la provincia")
    prov = int(contrato["filter"]["province_id"])
    filas = con.execute("select count(*) from src").fetchone()[0]
    orden = f"{contrato_mod.expresion_codigo()}, id" if {"registration_code", "id"} <= set(presentes) else "1"
    con.execute(f"create table src_prov as select * from src where province_id = {prov} order by {orden}")
    con.execute("drop table src")  # libera memoria
    return presentes, filas


def _entrada_geo(fecha: str, rev: int, ruta: Path) -> tuple[str, int, Path, bytes]:
    info = {"capture_date": fecha, "revision": rev, "sha256": fuente.sha256_fichero(ruta), "bytes": ruta.stat().st_size}
    return (fecha, rev, ruta, json.dumps(info, indent=2).encode())


def _cerrar_geo(alm, registro, cfg_geo, hoy, anadir, geo_falta, es_git) -> None:
    if geo_falta:
        registro["avisos"].append(
            "E_GEO_INCOMPLETA: la rama geo no tiene la última captura válida y la fuente ha cambiado"
        )
    if not es_git:
        registro["geo"] = {"estado": "omitido", "motivo": "el directorio de datos no es un repositorio git"}
        return
    try:
        registro["geo"] = geo.reescribir_rama(
            alm.raiz, hoy, cfg_geo.get("retener_dias", 90), anadir, cfg_geo.get("rama", "geo")
        )
    except Exception as e:  # la captura ya está guardada; el fallo de geo se avisa
        registro["avisos"].append(f"geo: {errores.motivo(e)}")
        registro["geo"] = {"estado": "error"}


def _asignar_barrios(alm, registro, contrato, config, ahora, locales=None) -> None:
    """Completa las asignaciones de barrio. Nunca lanza: la captura ya está guardada."""
    try:
        from cimiento import barrios  # aquí, para que un fallo al cargar shapely tampoco la afecte

        registro["barrios"] = barrios.completar(alm, contrato, config, ahora, locales)
    except Exception as e:
        registro["barrios"] = {"estado": "error", "motivos": [errores.motivo(e)]}
    if registro["barrios"]["estado"] == "error":
        motivos = registro["barrios"]["motivos"]
        registro["avisos"].append(f"barrios: asignación incompleta, se reintentará en la próxima ejecución: {motivos}")


def asignar_barrios(datos: Path, *, config: dict | None = None, ahora: dt.datetime | None = None) -> dict:
    """Orden aparte: calcula o repara las asignaciones sin hacer ninguna captura."""
    ahora = ahora or dt.datetime.now(dt.UTC)
    alm = Almacen(datos)
    alm.preparar()
    # Sin `capture_date`: no es una observación y no debe contar en el calendario de capturas.
    registro: dict = {
        "run_id": f"asignar-{ahora.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}",
        "tipo": "asignacion",
        "inicio_utc": ahora.isoformat(timespec="seconds"),
        "motivos": [],
        "avisos": [],
    }
    with alm.cerrojo():
        _asignar_barrios(alm, registro, contrato_mod.cargar_contrato(), config or cargar_config(), ahora)
    registro["estado"] = registro["barrios"]["estado"]
    registro["fin_utc"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    return registrar(alm, registro)


def registrar(alm: Almacen, registro: dict) -> dict:
    """Escribe la línea de pipeline_runs (revisada contra PII) y devuelve exactamente esa línea."""
    problemas = privacidad.problemas_registro(registro)
    if problemas:
        base = ("run_id", "tipo", "inicio_utc", "capture_date", "fin_utc", "duracion_s")
        registro = {k: registro[k] for k in base if k in registro}
        registro |= {"estado": "error", "motivos": [f"E_REDACTADO: el registro contenía {problemas}"]}
    alm.registrar_ejecucion(registro)
    return json.loads(json.dumps(registro, ensure_ascii=False, sort_keys=True))


def registrar_interrupcion(datos: Path, *, ahora: dt.datetime | None = None) -> dict:
    """Línea de error para una captura que murió sin dejar la suya (tiempo agotado, memoria)."""
    ahora = ahora or dt.datetime.now(dt.UTC)
    registro = {
        "run_id": f"{ahora.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}",
        "tipo": "captura",
        "inicio_utc": ahora.isoformat(timespec="seconds"),
        "capture_date": ahora.strftime("%Y-%m-%d"),
        "estado": "error",
        "motivos": ["E_INTERRUMPIDA: la captura terminó sin dejar registro"],
        "avisos": [],
        "versiones": _versiones(contrato_mod.cargar_contrato()),
    }
    return registrar(Almacen(datos), registro)


# ---- decisiones humanas: liberar cuarentenas y sustituir revisiones ---------------------------


def comprobar_motivo(motivo: str | None) -> str:
    motivo = (motivo or "").strip()
    if not 3 <= len(motivo) <= 300 or privacidad.problemas_texto(motivo):
        raise ErrorCaptura("E_MOTIVO", "el motivo debe tener 3-300 caracteres y ningún dato sensible")
    return motivo


def sustituir_revision(datos: Path, fecha: str, rev: int, motivo: str, *, ahora: dt.datetime | None = None) -> dict:
    """Hace que cuente otra revisión válida de un día (D5). Solo añade una línea `supersede` a ops/."""
    motivo = comprobar_motivo(motivo)
    ahora = ahora or dt.datetime.now(dt.UTC)
    alm = Almacen(datos)
    alm.preparar()
    with alm.cerrojo():
        if alm.captura("bronze", fecha, rev) is None:
            raise ErrorCaptura("E_NO_EXISTE", f"no hay ninguna revisión válida {rev} en esa fecha")
        registro = {
            "run_id": f"sustituir-{ahora.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}",
            "tipo": "supersede",
            "estado": "ok",
            "capture_date": fecha,
            "rev": rev,
            "inicio_utc": ahora.isoformat(timespec="seconds"),
            "motivos": [motivo],
        }
        return registrar(alm, registro)


def liberar_cuarentena(
    datos: Path, fecha: str, rev: int, motivo: str, *, config: dict | None = None, ahora: dt.datetime | None = None
) -> dict:
    """Promueve a bronce una captura en cuarentena como revisión nueva, dejando rastro.

    La cuarentena original no se toca (inmutable); la nueva revisión válida guarda `liberada_de`
    y el motivo humano, y se registra en ops/pipeline_runs.jsonl.
    """
    config = config or cargar_config()
    ahora = ahora or dt.datetime.now(dt.UTC)
    motivo = comprobar_motivo(motivo)
    alm = Almacen(datos)
    alm.preparar()
    registro: dict = {
        "run_id": f"liberar-{ahora.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}",
        "tipo": "liberacion",
        "inicio_utc": ahora.isoformat(timespec="seconds"),
        "capture_date": fecha,
        "estado": "error",
        "motivos": [],
        "avisos": [],
    }
    try:
        with alm.cerrojo():
            q = alm.captura("quarantine", fecha, rev)
            if q is None:
                raise ErrorCaptura("E_NO_EXISTE", f"no hay cuarentena {fecha} rev={rev:02d}")
            origen = ruta_relativa("quarantine", fecha, rev).as_posix()
            if any(c.manifiesto.get("liberada_de") == origen for c in alm.capturas("bronze")):
                raise ErrorCaptura("E_YA_LIBERADA", f"la cuarentena {origen} ya se liberó")
            mq = q.manifiesto
            nueva = alm.siguiente_rev(fecha)
            staging = alm.nuevo_staging(registro["run_id"])
            shutil.copy2(q.ruta / "openrta.parquet", staging / "openrta.parquet")
            manifiesto = mq | {
                "estado": "valida",
                "motivos": [],
                "revision": nueva,
                "liberada_de": origen,
                "liberacion": {
                    "utc": registro["inicio_utc"],
                    "motivo": motivo,
                    "motivos_cuarentena": mq.get("motivos", []),
                },
            }
            alm.promover(staging, "bronze", fecha, nueva, manifiesto)
            registro.update(
                estado="liberada",
                motivos=[f"liberación manual: {motivo}"],
                liberada_de=origen,
                zona="bronze",
                rev=nueva,
                ruta=ruta_relativa("bronze", fecha, nueva).as_posix(),
            )
            if mq.get("geo") and geo.es_repo_git(alm.raiz):
                g = config.get("geo", {})
                try:
                    registro["geo"] = geo.reescribir_rama(
                        alm.raiz,
                        ahora.date(),
                        g.get("retener_dias", 90),
                        rama=g.get("rama", "geo"),
                        copiar=[((fecha, rev), (fecha, nueva))],
                    )
                except Exception as e:
                    registro["avisos"].append(f"geo: {errores.motivo(e)}")
            _asignar_barrios(alm, registro, contrato_mod.cargar_contrato(), config, ahora)
    except Exception as e:
        registro["estado"] = "error"
        registro["motivos"].append(errores.motivo(e))
    registro["fin_utc"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    return registrar(alm, registro)


def importar_captura_f0(datos: Path, desde: Path, *, contrato: dict | None = None, config: dict | None = None) -> dict:
    """Importa la captura manual de F0 (`_interno/capturas/AAAA-MM-DD/`) como primera revisión.

    Comprueba que el Parquet coincide byte a byte con su manifiesto original, aplica el contrato
    y la prueba de privacidad, y lleva sus coordenadas a la rama geo.
    """
    contrato = contrato or contrato_mod.cargar_contrato()
    config = config or cargar_config()
    original = json.loads((desde / "manifest.json").read_text(encoding="utf-8"))
    fecha = original["capture_date"]
    alm = Almacen(datos)
    alm.preparar()
    with alm.cerrojo():
        g = config.get("geo", {})
        previa = next(
            (c for c in alm.capturas("bronze") if c.manifiesto.get("fuente_sha256") == original["fuente_sha256"]),
            None,
        )
        if previa is not None:
            # Ya importada; si una ejecución anterior no llegó a la rama geo, se completa.
            res = {"estado": "sin_cambios", "motivo": "la captura ya estaba importada"}
            if (previa.fecha, previa.rev) not in geo.entradas_rama(alm.raiz, g.get("rama", "geo")):
                res["geo"] = geo.actualizar_rama_geo(
                    alm.raiz,
                    desde / "geo.parquet",
                    previa.fecha,
                    previa.rev,
                    json.dumps(
                        {"capture_date": previa.fecha, "revision": previa.rev, **previa.manifiesto["geo"]}, indent=2
                    ).encode(),
                    rama=g.get("rama", "geo"),
                    retener_dias=g.get("retener_dias", 90),
                    hoy=dt.datetime.now(dt.UTC).date(),
                )
            return res
        for nombre in ("openrta.parquet", "geo.parquet"):
            if fuente.sha256_fichero(desde / nombre) != original["ficheros"][nombre]["sha256"]:
                raise ErrorCaptura("E_INTEGRIDAD", f"{nombre} no coincide con el sha256 de su manifiesto")
        problemas = privacidad.problemas_parquet(desde / "openrta.parquet", set(contrato["columns"]))
        if problemas:
            raise ErrorCaptura("E_PRIVACIDAD", f"la captura no pasa la prueba de privacidad: {problemas}")
        con = duckdb.connect()
        con.execute(
            f"create table bronce as select * from read_parquet('{_ruta_sql(desde / 'openrta.parquet')}', "
            "hive_partitioning = false)"
        )
        v = validacion.validar_contrato(con, contrato, _tipos_origen(contrato), comprobar_conversion=False)
        cob = validacion.cobertura(con)
        con.close()
        if v["errores"]:
            raise ErrorCaptura("E_CONTRATO", f"la captura de F0 no cumple el contrato: {v['errores']}")
        rev = alm.siguiente_rev(fecha)
        staging = alm.nuevo_staging(f"importar-{fecha}")
        shutil.copy2(desde / "openrta.parquet", staging / "openrta.parquet")
        manifiesto = {
            **{
                k: original.get(k)
                for k in (
                    "fuente",
                    "capture_date",
                    "captura_utc",
                    "fuente_last_modified",
                    "fuente_etag",
                    "fuente_url",
                    "fuente_url_final",
                    "fuente_sha256",
                    "fuente_bytes",
                    "fuente_filas_andalucia",
                    "filtro",
                    "contrato_version",
                )
            },
            "estado": "valida",
            "motivos": [],
            "avisos": ["importada de la captura manual de F0; cobertura sin históricos (primera captura)"],
            "revision": rev,
            "fecha_fuente": None,
            "importada_de": "captura manual de F0 (scripts/perfilar_openrta.py --capturar)",
            "versiones": {
                "codigo_sha": original.get("codigo_sha"),
                "duckdb": original.get("duckdb_version"),
                "contrato": original.get("contrato_version"),
            },
            "ficheros": {"openrta.parquet": original["ficheros"]["openrta.parquet"]},
            "geo": {k: original["ficheros"]["geo.parquet"][k] for k in ("sha256", "bytes", "filas")},
            "cobertura": cob,
        }
        alm.promover(staging, "bronze", fecha, rev, manifiesto)
        res_geo = geo.actualizar_rama_geo(
            alm.raiz,
            desde / "geo.parquet",
            fecha,
            rev,
            json.dumps({"capture_date": fecha, "revision": rev, **manifiesto["geo"]}, indent=2).encode(),
            rama=g.get("rama", "geo"),
            retener_dias=g.get("retener_dias", 90),
            hoy=dt.datetime.now(dt.UTC).date(),
        )
        registro = {
            "run_id": f"importar-f0-{fecha}",
            "tipo": "importacion",
            "inicio_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
            "capture_date": fecha,
            "estado": "ok",
            "motivos": [],
            "avisos": manifiesto["avisos"],
            "zona": "bronze",
            "rev": rev,
            "ruta": ruta_relativa("bronze", fecha, rev).as_posix(),
            "filas_bronce": manifiesto["ficheros"]["openrta.parquet"]["filas"],
            "geo": res_geo,
            "versiones": _versiones(contrato),
        }
        return registrar(alm, registro)


def _tipos_origen(contrato: dict) -> dict[str, str]:
    """Tipos de origen esperados, para validar un Parquet que ya cumple la lista blanca."""
    tipo = {"int": "BIGINT", "str": "VARCHAR"}
    return {c: tipo[s["source_type"]] for c, s in {**contrato["columns"], **contrato["geo_columns"]}.items()}
