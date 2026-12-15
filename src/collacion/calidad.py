"""Modelado diario (F7): `dbt build` sobre el repo de datos, del que solo se guarda un resumen.

La base que construye es privada y se borra. Queda una línea en `ops/calidad.jsonl` con recuentos de
tests (nunca de alojamientos), los nombres de los que fallan, la captura modelada y qué mes está
cerrado, que es lo que necesitan `collacion.ediciones` y `collacion.estado`.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
import tempfile
import time
from pathlib import Path

import duckdb

import collacion
from collacion import cartografia, errores, oro
from collacion.almacen import Almacen
from collacion.captura import cargar_config, sha_codigo

CALIDAD = "calidad.jsonl"
OBSERVADA = ("ok", "sin_cambios")


def ultima_captura_valida(alm: Almacen) -> dict | None:
    """Última ejecución que observó la fuente. Liberar una cuarentena antigua no es una observación de hoy."""
    validas = [
        r
        for r in alm.leer_ejecuciones()
        if r.get("tipo", "captura") in ("captura", "importacion") and r.get("estado") in OBSERVADA
    ]
    return max(validas, key=lambda r: r.get("inicio_utc") or "", default=None)


def resumir(trabajo: Path) -> dict:
    """Recuento de tests desde `run_results.json`. Sin ese fichero, dbt ni siquiera llegó a ejecutar."""
    try:
        resultados = json.loads((trabajo / "target" / "run_results.json").read_text(encoding="utf-8"))["results"]
    except (OSError, ValueError, KeyError):
        return {"pasados": 0, "avisos": 0, "fallos": 1, "con_aviso": [], "con_fallo": []}

    def nombres(*estados: str) -> list[str]:
        return sorted(r["unique_id"].split(".")[2] for r in resultados if r["status"] in estados)

    con_aviso, con_fallo = nombres("warn"), nombres("fail", "error")
    return {
        "pasados": len(nombres("pass")),
        "avisos": len(con_aviso),
        "fallos": len(con_fallo),
        "con_aviso": con_aviso,
        "con_fallo": con_fallo,
    }


def _calendario(base: Path) -> dict:
    with duckdb.connect(str(base), read_only=True) as con:
        primero, cerrado, en_curso, hasta = con.execute(
            """select min(mes), max(mes) filter (where bajas_cerradas), max(mes) filter (where n is not null),
                      max(fecha_observacion) from meses"""
        ).fetchone()
    return {
        "primer_mes": f"{primero:%Y-%m}",
        "mes_cerrado": f"{cerrado:%Y-%m}" if cerrado else None,
        "mes_en_curso": f"{en_curso:%Y-%m}",
        "datos_hasta": str(hasta),
    }


def modelar(datos: Path, *, ahora: dt.datetime | None = None) -> dict:
    """Construye y comprueba los modelos. Un fallo no lanza: queda registrado con `estado: error`."""
    t0 = time.monotonic()
    ahora = ahora or dt.datetime.now(dt.UTC)
    alm = Almacen(datos)
    alm.preparar()
    captura = ultima_captura_valida(alm) or {}
    registro: dict = {
        "run_id": f"modelar-{ahora.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}",
        "inicio_utc": ahora.isoformat(timespec="seconds"),
        "estado": "error",
        "motivos": [],
        "captura_run_id": captura.get("run_id"),
        "captura_utc": captura.get("fin_utc") or captura.get("inicio_utc"),
        "versiones": {"collacion": collacion.__version__, "codigo_sha": sha_codigo()},
    }
    with alm.cerrojo():
        with tempfile.TemporaryDirectory(prefix="collacion_modelado_", ignore_cleanup_errors=True) as tmp:
            trabajo = Path(tmp)
            try:
                base = oro.construir(datos, trabajo, cartografia.directorio(cargar_config()["barrios"]))
                registro |= _calendario(base)
                registro["estado"] = "ok"
            except Exception as e:
                registro["motivos"].append(errores.motivo(e))
            registro |= resumir(trabajo)
        if registro["estado"] == "error":  # un fallo fuera de dbt también es un fallo
            registro["fallos"] = max(registro["fallos"], 1)
        registro["duracion_s"] = round(time.monotonic() - t0, 1)
        alm.anotar_ops(CALIDAD, registro)
    return registro
