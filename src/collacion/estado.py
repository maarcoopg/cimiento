"""`estado.json`: el estado de la tubería que se publica a diario (docs/decisiones.md D10).

Sale solo de `ops/`, también cuando la captura o el modelado fallan. No lleva recuentos de
alojamientos ni motivos: un total diario mostraría movimientos de una sola vivienda.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

import collacion
from collacion import ediciones, privacidad
from collacion.almacen import Almacen
from collacion.calidad import CALIDAD, ultima_captura_valida
from collacion.captura import sha_codigo
from collacion.errores import ErrorCaptura

VERSION_ESQUEMA = 1
DIAS = 30
# Con varias ejecuciones el mismo día cuenta la mejor. Liberar una cuarentena hace válido su día.
PRIORIDAD = ("ok", "sin_cambios", "cuarentena", "error")
EQUIVALE = {"liberada": "ok"}
TIPOS = ("captura", "importacion", "liberacion")


def _utc(texto: str | None) -> str | None:
    if not texto:
        return None
    try:
        return dt.datetime.fromisoformat(texto).astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def _dias(ejecuciones: list[dict], hoy: dt.date) -> list[dict]:
    por_dia: dict[str, str] = {}
    for r in ejecuciones:
        fecha = r.get("capture_date")
        if r.get("tipo", "captura") not in TIPOS or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(fecha)):
            continue
        estado = EQUIVALE.get(r.get("estado"), r.get("estado"))
        estado = estado if estado in PRIORIDAD else "error"
        por_dia[fecha] = min(estado, por_dia.get(fecha, estado), key=PRIORIDAD.index)
    if not por_dia:
        return []
    desde = max(hoy - dt.timedelta(days=DIAS - 1), dt.date.fromisoformat(min(por_dia)))
    fechas = [str(desde + dt.timedelta(days=i)) for i in range((hoy - desde).days + 1)]
    return [{"fecha": f, "estado": por_dia.get(f, "sin_ejecucion")} for f in fechas]


def _fecha_fuente(alm: Almacen) -> str | None:
    """Fecha que declara la fuente para la última observación; un «sin_cambios» la hereda de la que repite."""
    r = ultima_captura_valida(alm) or {}
    captura = alm.captura_por_ruta(r.get("ruta") or r.get("igual_a") or "")
    utc = _utc(captura.manifiesto.get("fecha_fuente")) if captura else None
    return utc[:10] if utc else None


def componer(datos: Path, *, ahora: dt.datetime | None = None) -> dict:
    ahora = ahora or dt.datetime.now(dt.UTC)
    alm = Almacen(datos)
    modelados = alm.leer_ops(CALIDAD)
    calidad = {k: modelados[-1][k] if modelados else 0 for k in ("pasados", "avisos", "fallos")}
    edicion = ediciones.vigente(alm) or {"mes": None, "provisional": False}
    doc = {
        "esquema": VERSION_ESQUEMA,
        "generado_utc": _utc(ahora.isoformat()),
        # Éxito: captura válida que además pasó el modelado. Es la hora de la captura, no la del modelado.
        "ultimo_exito_utc": _utc(next((m["captura_utc"] for m in reversed(modelados) if m["estado"] == "ok"), None)),
        "fecha_fuente": _fecha_fuente(alm),
        "dias": _dias(alm.leer_ejecuciones(), ahora.astimezone(dt.UTC).date()),
        "calidad": calidad,
        "versiones": {"collacion": collacion.__version__, "codigo_sha": sha_codigo()},
        "oro": {"edicion": edicion["mes"], "provisional": edicion["provisional"]},
    }
    validar(doc)
    return doc


def validar(doc: dict) -> None:
    """Esquema (lista blanca de campos y formatos) y privacidad. Los mensajes no llevan valores."""
    from jsonschema import Draft202012Validator

    ruta = collacion.raiz() / "contracts" / "estado" / f"v{VERSION_ESQUEMA}" / "estado.schema.json"
    error = next(Draft202012Validator(json.loads(ruta.read_text(encoding="utf-8"))).iter_errors(doc), None)
    if error is not None:
        raise ErrorCaptura("E_ESQUEMA_ESTADO", f"estado.json no cumple su esquema ({error.validator})")
    problemas = privacidad.problemas_registro(doc)
    if problemas:
        raise ErrorCaptura("E_PRIVACIDAD", f"estado.json contiene textos con forma de {', '.join(problemas)}")
