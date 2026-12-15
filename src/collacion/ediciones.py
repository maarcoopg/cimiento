"""Ediciones del oro y su cadencia (docs/decisiones.md D10).

Una edición se genera una vez, se guarda en el repo privado (`ediciones/mes=AAAA-MM/rev=NN/`) y se
anota en `ops/ediciones.jsonl`. Publicar es copiar la última, así que reintentarlo no cambia un byte.
Comparar ediciones cercanas delataría movimientos de una sola vivienda: por eso la cadencia la decide
este módulo, con los datos, y no el reloj ni quien lo ejecuta.
"""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path

import collacion
from collacion import oro
from collacion.almacen import Almacen
from collacion.calidad import CALIDAD
from collacion.captura import comprobar_motivo, sha_codigo
from collacion.errores import ErrorCaptura

EDICIONES = "ediciones.jsonl"
FICHEROS = ("ciudad.json", "barrios.json", "meta.json")
# Días que deben faltar, como mínimo, para que acabe el mes de la edición provisional: entre ella y la
# definitiva tiene que haber movimientos de varios días, no de uno.
MARGEN_PROVISIONAL = 7


def vigente(alm: Almacen) -> dict | None:
    return next(reversed(alm.leer_ops(EDICIONES)), None)


def decidir(ultima: dict | None, calendario: dict) -> dict | None:
    """Qué edición toca, o None. `calendario` es la última línea correcta de `ops/calidad.jsonl`."""
    cerrado = calendario["mes_cerrado"]
    if cerrado and (ultima is None or cerrado > ultima["mes"] or (ultima["provisional"] and cerrado == ultima["mes"])):
        return {"mes": cerrado, "provisional": False}
    if ultima is None and not cerrado and calendario["mes_en_curso"] == calendario["primer_mes"]:
        hasta = dt.date.fromisoformat(calendario["datos_hasta"])
        if calendar.monthrange(hasta.year, hasta.month)[1] - hasta.day >= MARGEN_PROVISIONAL:
            return {"mes": calendario["mes_en_curso"], "provisional": True}
    return None


def ruta(alm: Almacen, edicion: dict) -> Path:
    return alm.raiz / "ediciones" / f"mes={edicion['mes']}" / f"rev={edicion['rev']:02d}"


def leer(alm: Almacen, edicion: dict) -> dict[str, bytes]:
    """Los tres ficheros de una edición guardada, comprobados contra el registro."""
    origen = ruta(alm, edicion)
    try:
        contenidos = {n: (origen / n).read_bytes() for n in FICHEROS}
    except OSError as e:
        raise ErrorCaptura("E_EDICION", "falta algún fichero de la edición guardada") from e
    if hashlib.sha256(contenidos["meta.json"]).hexdigest() != edicion["meta_sha256"]:
        raise ErrorCaptura("E_EDICION", "la edición guardada no es la que se registró")
    oro.comprobar(origen)
    return contenidos


def generar(datos: Path, *, rehacer: bool = False, motivo: str | None = None, ahora: dt.datetime | None = None) -> dict:
    """Genera la edición que toque y la deja guardada y registrada. Si no toca ninguna, no hace nada."""
    ahora = ahora or dt.datetime.now(dt.UTC)
    if rehacer:
        motivo = comprobar_motivo(motivo)
    elif motivo:
        raise ErrorCaptura("E_MOTIVO", "el motivo solo se usa al rehacer una edición")
    alm = Almacen(datos)
    alm.preparar()
    with alm.cerrojo():
        modelado = next(reversed(alm.leer_ops(CALIDAD)), None)
        if modelado is None or modelado["estado"] != "ok":
            raise ErrorCaptura("E_SIN_MODELADO", "el último modelado no es correcto: ejecuta antes `modelar`")
        ultima = vigente(alm)
        if rehacer:
            if ultima is None:
                raise ErrorCaptura("E_NO_EXISTE", "todavía no hay ninguna edición que rehacer")
            if ultima["provisional"] and modelado["mes_en_curso"] != ultima["mes"]:
                raise ErrorCaptura("E_CADENCIA", "el mes de la edición provisional ya terminó: espera a la mensual")
            toca = {"mes": ultima["mes"], "provisional": ultima["provisional"]}
        else:
            toca = decidir(ultima, modelado)
            if toca is None:
                return {"estado": "sin_edicion", "vigente": ultima["mes"] if ultima else None}
        revisiones = [e["rev"] for e in alm.leer_ops(EDICIONES) if e["mes"] == toca["mes"]]
        edicion = toca | {"rev": max(revisiones, default=-1) + 1}
        destino = ruta(alm, edicion)
        with tempfile.TemporaryDirectory(prefix="edicion_", dir=alm.staging, ignore_cleanup_errors=True) as tmp:
            salida = Path(tmp) / "oro"
            resumen = oro.exportar(datos, salida, hasta_mes=None if toca["provisional"] else toca["mes"])
            meta = (salida / "meta.json").read_bytes()
            if json.loads(meta)["ultimo_mes"] != toca["mes"]:
                raise ErrorCaptura("E_EDICION", "los datos no corresponden al mes de la edición")
            if destino.exists():  # restos de una ejecución que no llegó a registrarla
                shutil.rmtree(destino)
            destino.parent.mkdir(parents=True, exist_ok=True)
            os.replace(salida, destino)
        edicion |= {
            "generado_utc": ahora.isoformat(timespec="seconds"),
            "datos_hasta": resumen["datos_hasta"],
            "meta_sha256": hashlib.sha256(meta).hexdigest(),
            "motivo": motivo,
            "versiones": {"collacion": collacion.__version__, "codigo_sha": sha_codigo()},
        }
        alm.anotar_ops(EDICIONES, edicion)
    return {"estado": "ok"} | edicion
