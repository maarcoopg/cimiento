"""Captura diaria (F2): descarga, valida, archiva en bronce o cuarentena y registra la ejecución.

Flujo (PLAN §3.1-3.2):
1. Aparta promociones interrumpidas (revisiones sin manifiesto).
2. Descarga el JSON completo a un temporal fuera del repo (se borra al terminar).
3. Si su sha256 coincide con la última captura válida (o con una cuarentena posterior),
   registra «sin_cambios» y no crea revisión.
4. Filtra la provincia, aplica la lista blanca y separa coordenadas (bronce-geo).
5. Contrato + cobertura -> bronce si todo pasa; cuarentena (con motivos) si no.
6. Prueba de privacidad del Parquet: si falla, no se guarda nada (error).
7. Promoción atómica: staging -> ruta final -> manifiesto (lo último).
8. Si es válida, reconstruye la rama `geo` con las últimas 90 capturas.
9. Siempre (finally): una línea en ops/pipeline_runs.jsonl, sin datos de filas.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import duckdb
import yaml

import cimiento
from cimiento import contrato as contrato_mod
from cimiento import fuente, geo, privacidad, validacion
from cimiento.almacen import Almacen, ruta_relativa

Descargador = Callable[[str, Path], dict]
Consultas = Callable[[], dict]


def cargar_config(ruta: Path | None = None) -> dict:
    with open(ruta or cimiento.raiz() / "config" / "captura.yml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def sha_codigo() -> str | None:
    try:
        r = subprocess.run(
            ["git", "-C", str(cimiento.raiz()), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        )
        return r.stdout.strip() or None
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def _versiones(contrato: dict) -> dict:
    return {
        "cimiento": cimiento.__version__,
        "codigo_sha": sha_codigo(),
        "contrato": contrato["version"],
        "duckdb": duckdb.__version__,
    }


def _consultas_reales() -> dict:
    return {"fecha_fuente": fuente.fecha_fuente(), "recuento_api": fuente.recuento_fuente()}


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


def _mensaje_error(e: BaseException) -> str:
    """Mensaje de error apto para un registro público: si contiene algo sensible, solo el tipo."""
    texto = f"{type(e).__name__}: {e}"[:300]
    return texto if not privacidad.problemas_texto(texto) else f"{type(e).__name__} (mensaje omitido)"


def capturar(
    datos: Path,
    *,
    contrato: dict | None = None,
    config: dict | None = None,
    descargador: Descargador | None = None,
    consultas: Consultas | None = None,
    ahora: dt.datetime | None = None,
) -> dict:
    """Ejecuta una captura completa y devuelve el registro de la ejecución."""
    t0 = time.monotonic()
    contrato = contrato or contrato_mod.cargar_contrato()
    config = config or cargar_config()
    inicio = ahora or dt.datetime.now(dt.UTC)
    fecha = inicio.strftime("%Y-%m-%d")
    run_id = f"{inicio.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"
    registro: dict = {
        "run_id": run_id,
        "inicio_utc": inicio.isoformat(timespec="seconds"),
        "capture_date": fecha,
        "estado": "error",
        "motivos": [],
        "avisos": [],
        "versiones": _versiones(contrato),
    }
    alm = Almacen(datos)
    alm.preparar()
    tmpdir = Path(tempfile.mkdtemp(prefix="cimiento_"))
    staging: Path | None = None
    try:
        with alm.cerrojo():
            apartadas = alm.barrer_incompletas()
            if apartadas:
                registro["avisos"].append(f"{len(apartadas)} revisiones incompletas apartadas: {apartadas}")

            # 1. Descarga
            crudo = tmpdir / "openrta.json"
            desc = config.get("descarga", {})
            if descargador is not None:
                meta = descargador(contrato["source"]["url"], crudo)
            else:
                meta = fuente.descargar(
                    contrato["source"]["url"], crudo, desc.get("reintentos", 3), desc.get("espera_s", 20)
                )
            registro["fuente"] = {
                "sha256": meta.get("sha256"),
                "bytes": meta.get("bytes_recibidos"),
                "last_modified": meta.get("last_modified"),
                "etag": meta.get("etag"),
                "intentos": meta.get("intentos"),
            }

            # 2. ¿Sin cambios?
            validas = alm.capturas("bronze")
            ultima = (validas[-1].fecha, validas[-1].rev) if validas else ("", -1)
            comparables = validas[-1:] + [c for c in alm.capturas("quarantine") if (c.fecha, c.rev) > ultima]
            igual = next((c for c in comparables if c.manifiesto.get("fuente_sha256") == meta.get("sha256")), None)
            if igual is not None:
                registro["estado"] = "sin_cambios"
                registro["igual_a"] = ruta_relativa(igual.zona, igual.fecha, igual.rev).as_posix()
                return registro

            extra = (consultas or _consultas_reales)()
            registro["fecha_fuente"] = extra.get("fecha_fuente")
            if extra and extra.get("fecha_fuente") is None:
                registro["avisos"].append("transporte: la API no devolvió lastUpdateData (fecha_fuente nula)")
            if extra and extra.get("recuento_api") is None:
                registro["avisos"].append("transporte: la API no devolvió el recuento de control")

            # 3. Carga, filtro y lista blanca
            con = duckdb.connect()
            fuente.cargar_json(con, crudo)
            presentes = contrato_mod.columnas_fuente(con)
            if "province_id" not in presentes:
                raise ValueError("la fuente no trae province_id: no se puede filtrar la provincia")
            prov = int(contrato["filter"]["province_id"])
            filas_fuente = con.execute("select count(*) from src").fetchone()[0]
            orden = "upper(registration_code), id" if {"registration_code", "id"} <= set(presentes) else "1"
            con.execute(f"create table src_prov as select * from src where province_id = {prov} order by {orden}")
            con.execute(
                f"create table bronce as select {contrato_mod.expresion_select(contrato['columns'], set(presentes))} "
                "from src_prov"
            )
            geo_ok = set(contrato["geo_columns"]) <= set(presentes)
            if geo_ok:
                con.execute(
                    f"create table bronce_geo as select {contrato_mod.expresion_select(contrato['geo_columns'])} "
                    "from src_prov"
                )
            con.execute("drop table src")  # libera memoria; ya no hace falta la fuente completa

            # 4. Validaciones
            v_contrato = validacion.validar_contrato(con, contrato, presentes)
            errores = list(v_contrato["errores"])
            registro["avisos"] += v_contrato["avisos"]
            recuento = extra.get("recuento_api")
            if recuento is not None and recuento != filas_fuente:
                registro["avisos"].append(f"transporte: la API cuenta {recuento} registros y el fichero {filas_fuente}")
            cob: dict[str, int] = {}
            if {"municipality_id", "object_type_id"} <= set(presentes):
                cob = validacion.cobertura(con)
                umbrales = config["cobertura"]
                historicos = [c.manifiesto.get("cobertura", {}) for c in alm.ultimas_validas(umbrales["historico_max"])]
                v_cob = validacion.validar_cobertura(cob, [h for h in historicos if h], umbrales)
                errores += v_cob["errores"]
                registro["avisos"] += v_cob["avisos"]
                registro["cobertura"] = v_cob["detalle"]

            # 5. Ficheros en staging (el geo nunca entra en el árbol del repo de datos)
            staging = alm.nuevo_staging(run_id)
            parquet = staging / "openrta.parquet"
            con.execute(f"copy (select * from bronce) to '{_ruta_sql(parquet)}' (format parquet, compression zstd)")
            cols_bronce = {r[0]: r[1] for r in con.execute("describe bronce").fetchall()}
            ficheros = {"openrta.parquet": _info_parquet(con, parquet, cols_bronce)}
            info_geo = None
            if geo_ok:
                parquet_geo = tmpdir / "geo.parquet"
                con.execute(
                    f"copy (select * from bronce_geo) to '{_ruta_sql(parquet_geo)}' (format parquet, compression zstd)"
                )
                info_geo = _info_parquet(con, parquet_geo, {c: s["type"] for c, s in contrato["geo_columns"].items()})
            con.close()

            # 6. Privacidad: si falla no se guarda nada.
            problemas = privacidad.problemas_parquet(parquet, set(contrato["columns"]))
            if problemas:
                raise PermissionError(f"privacidad: {problemas}")

            # 7. Promoción
            zona = "quarantine" if errores else "bronze"
            rev = alm.siguiente_rev(fecha)
            manifiesto = {
                "fuente": "openrta",
                "estado": "cuarentena" if errores else "valida",
                "motivos": errores,
                "avisos": registro["avisos"],
                "capture_date": fecha,
                "revision": rev,
                "captura_utc": registro["inicio_utc"],
                "run_id": run_id,
                "fecha_fuente": registro.get("fecha_fuente"),
                "fuente_last_modified": meta.get("last_modified"),
                "fuente_etag": meta.get("etag"),
                "fuente_url": meta.get("url"),
                "fuente_url_final": meta.get("url_final"),
                "fuente_sha256": meta.get("sha256"),
                "fuente_bytes": meta.get("bytes_recibidos"),
                "fuente_filas_andalucia": filas_fuente,
                "recuento_api": recuento,
                "filtro": {"province_id": prov},
                "contrato_version": contrato["version"],
                "versiones": registro["versiones"],
                "ficheros": ficheros,
                "geo": {k: info_geo[k] for k in ("sha256", "bytes", "filas")} if info_geo else None,
                "cobertura": cob,
            }
            alm.promover(staging, zona, fecha, rev, manifiesto)
            staging = None
            registro.update(
                estado="cuarentena" if errores else "ok",
                motivos=errores,
                zona=zona,
                rev=rev,
                ruta=ruta_relativa(zona, fecha, rev).as_posix(),
                filas_fuente=filas_fuente,
                filas_bronce=ficheros["openrta.parquet"]["filas"],
            )

            # 8. Rama geo (solo capturas válidas)
            if zona == "bronze" and info_geo:
                g = config.get("geo", {})
                try:
                    registro["geo"] = geo.actualizar_rama_geo(
                        alm.raiz,
                        tmpdir / "geo.parquet",
                        fecha,
                        rev,
                        json.dumps({"capture_date": fecha, "revision": rev, **info_geo}, indent=2).encode(),
                        rama=g.get("rama", "geo"),
                        retener=g.get("retener_capturas", 90),
                    )
                except Exception as e:  # la captura ya es válida; el fallo de geo se avisa
                    registro["avisos"].append(f"geo: {_mensaje_error(e)}")
                    registro["geo"] = {"estado": "error"}
            return registro
    except Exception as e:
        registro["estado"] = "error"
        registro["motivos"].append(_mensaje_error(e))
        return registro
    finally:
        if staging is not None:
            shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(tmpdir, ignore_errors=True)
        registro["fin_utc"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        registro["duracion_s"] = round(time.monotonic() - t0, 1)
        _registrar(alm, registro)


def _registrar(alm: Almacen, registro: dict) -> None:
    """Escribe la línea de pipeline_runs comprobando antes que no lleva nada sensible."""
    problemas = privacidad.problemas_registro(registro)
    if problemas:
        registro = {k: registro[k] for k in ("run_id", "inicio_utc", "capture_date", "fin_utc", "duracion_s")}
        registro |= {"estado": "error", "motivos": [f"registro redactado: contenía {problemas}"]}
    alm.registrar_ejecucion(registro)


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
                    retener=g.get("retener_capturas", 90),
                )
            return res
        for nombre in ("openrta.parquet", "geo.parquet"):
            if fuente.sha256_fichero(desde / nombre) != original["ficheros"][nombre]["sha256"]:
                raise ValueError(f"{nombre} no coincide con el sha256 de su manifiesto")
        problemas = privacidad.problemas_parquet(desde / "openrta.parquet", set(contrato["columns"]))
        if problemas:
            raise PermissionError(f"privacidad: {problemas}")
        con = duckdb.connect()
        con.execute(
            f"create table bronce as select * from read_parquet('{_ruta_sql(desde / 'openrta.parquet')}', "
            "hive_partitioning = false)"
        )
        v = validacion.validar_contrato(con, contrato, _tipos_origen(contrato), comprobar_conversion=False)
        cob = validacion.cobertura(con)
        con.close()
        if v["errores"]:
            raise ValueError(f"la captura de F0 no cumple el contrato: {v['errores']}")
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
            retener=g.get("retener_capturas", 90),
        )
        registro = {
            "run_id": f"importar-f0-{fecha}",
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
        _registrar(alm, registro)
        return registro


def _tipos_origen(contrato: dict) -> dict[str, str]:
    """Tipos de origen esperados, para validar un Parquet que ya cumple la lista blanca."""
    tipo = {"int": "BIGINT", "str": "VARCHAR"}
    return {c: tipo[s["source_type"]] for c, s in {**contrato["columns"], **contrato["geo_columns"]}.items()}
