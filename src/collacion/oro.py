"""Exportación de la capa oro: de los modelos `mart_*` a JSON estáticos para la web (D9).

Solo lee los modelos publicables, ya suprimidos. Antes de escribir pasan cuatro barreras: todos los
tests de dbt, los esquemas JSON (lista blanca de campos), la revisión de privacidad y el ataque de
deducción. Si cualquiera falla, la salida anterior queda como estaba.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import duckdb
import yaml

import collacion
from collacion import cartografia, deduccion, privacidad
from collacion.captura import cargar_config
from collacion.contrato import cargar_contrato
from collacion.errores import ErrorCaptura

VERSION_ESQUEMA = 1
ATRIBUCION_REGISTRO = {
    "fuente": "Registro de Turismo de Andalucía (OpenRTA), Junta de Andalucía",
    "atribucion": "Registro de Turismo de Andalucía (OpenRTA), Junta de Andalucía, CC BY 4.0. Datos transformados.",
    "licencia": "CC BY 4.0",
    "licencia_url": "https://creativecommons.org/licenses/by/4.0/deed.es",
}
NOTAS = [
    "Viviendas de uso turístico de Sevilla capital presentes en la última observación válida de cada mes.",
    "La historia empieza en la primera observación; un mes sin observaciones sale «sin_dato» y no se rellena.",
    "«suprimido»: no se publica por tener menos del mínimo de viviendas (también si son cero) o para que "
    "otra celda no se pueda despejar. No se indica cuál de los dos motivos es.",
    "Las bajas son inferidas: ausencia en varias observaciones seguidas. Se fechan en la primera ausencia, "
    "así que un mes ya publicado puede revisarse; «bajas_cerradas» indica que sus ausencias están resueltas.",
    "Las ausencias provisionales no cuentan en el stock ni en las bajas.",
    "«no_aplica»: con las observaciones disponibles todavía no puede haber ningún movimiento de ese tipo.",
    "Las altas observadas excluyen la carga inicial. Las reapariciones tras una baja, las vueltas de una "
    "ausencia corta y los cambios de tipo o de municipio también mueven el stock y no se publican: la "
    "variación del stock no tiene por qué coincidir con altas menos bajas.",
    "Las inscripciones registrales solo incluyen viviendas que siguen en el registro (sesgo de "
    "supervivencia). Es otra serie: no se suma a las altas observadas.",
    "Las plazas son las declaradas en el registro; unas pocas viviendas no las declaran.",
]


def _consulta(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict]:
    cursor = con.execute(sql)
    columnas = [d[0] for d in cursor.description]
    return [dict(zip(columnas, fila, strict=True)) for fila in cursor.fetchall()]


def _medida(estado: str, valor) -> dict:
    if estado != "publicado":
        return {"estado": estado}
    return {"estado": estado, "valor": float(valor) if isinstance(valor, Decimal) else valor}


def _mes(fecha) -> str:
    return f"{fecha:%Y-%m}"


def _calendario(m: dict) -> dict:
    return {
        "mes": _mes(m["mes"]),
        "estado": "con_dato" if m["fecha_observacion"] else "sin_dato",
        "fecha_observacion": str(m["fecha_observacion"]) if m["fecha_observacion"] else None,
        "dias_observados": m["dias_observados"],
        "dias_desconocidos": m["dias_desconocidos"],
        "provisional": m["es_provisional"],
        "parcial": m["es_parcial"],
    }


def _componer_ciudad(ciudad: list[dict], inscripciones: list[dict]) -> dict:
    serie = [(i["mes_inscripcion"], _medida(i["estado"], i["inscripciones"])) for i in inscripciones]
    return {
        "esquema": VERSION_ESQUEMA,
        "meses": [
            _calendario(m)
            | {
                "bajas_cerradas": m["bajas_cerradas"],
                "viviendas": _medida(m["estado_stock"], m["viviendas"]),
                "plazas": _medida(m["estado_stock"], m["plazas"]),
                "pct_con_barrio": _medida(m["estado_con_barrio"], m["pct_con_barrio"]),
                "altas_observadas": _medida(m["estado_altas"], m["altas_observadas"]),
                "bajas_inferidas": _medida(m["estado_bajas"], m["bajas_inferidas"]),
                "ausentes_provisionales": _medida(m["estado_ausentes"], m["ausentes_provisionales"]),
            }
            for m in ciudad
        ],
        "inscripciones_registrales": {
            "fecha_observacion": str(max(m["fecha_observacion"] for m in ciudad if m["fecha_observacion"])),
            "meses": [{"mes": _mes(mes)} | medida for mes, medida in serie if mes],
            "sin_fecha_o_fuera_de_serie": next(medida for mes, medida in serie if not mes),
        },
    }


def _componer_barrios(ciudad: list[dict], celdas: list[dict]) -> dict:
    meses = []
    for m in ciudad:
        del_mes = [c for c in celdas if c["mes"] == m["mes"]]
        con_dato = any(c["estado"] != "sin_dato" for c in del_mes)
        meses.append(
            _calendario(m)
            | {
                "estado": "con_dato" if con_dato else "sin_dato",
                "version_cartografia": m["version_cartografia"],
                "publicados": {
                    c["barrio_id"]: {"viviendas": c["viviendas"], "plazas": c["plazas"]}
                    for c in del_mes
                    if c["estado"] == "publicado"
                },
                "suprimidos": [c["barrio_id"] for c in del_mes if c["estado"] == "suprimido"],
            }
        )
    catalogo = {c["barrio_id"]: {"nombre": c["barrio"], "distrito": c["distrito"]} for c in celdas}
    return {
        "esquema": VERSION_ESQUEMA,
        "barrios": [{"id": k} | catalogo[k] for k in sorted(catalogo)],
        "meses": meses,
    }


def componer(base: Path) -> tuple[dict, dict]:
    """`ciudad.json` y `barrios.json` a partir de los modelos publicables, y solo de ellos."""
    with duckdb.connect(str(base), read_only=True) as con:
        ciudad = _consulta(con, "select * from mart_ciudad_mes order by mes")
        celdas = _consulta(con, "select * from mart_barrio_mes order by mes, barrio_id")
        inscripciones = _consulta(con, "select * from mart_inscripcion_mes order by mes_inscripcion")
    return _componer_ciudad(ciudad, inscripciones), _componer_barrios(ciudad, celdas)


def serializar(doc: dict, indent: int | None = None) -> bytes:
    """Mismos datos, mismos bytes: orden fijo, sin reloj y sin depender de la plataforma."""
    separadores = (",", ": ") if indent else (",", ":")
    return (json.dumps(doc, ensure_ascii=False, indent=indent, separators=separadores) + "\n").encode("utf-8")


def _cartografias(directorio: Path, barrios: dict) -> list[dict]:
    versiones = sorted({m["version_cartografia"] for m in barrios["meses"] if m["version_cartografia"]})
    campos = ("fuente", "atribucion", "licencia", "licencia_url")
    res = []
    for v in versiones:
        manifiesto = json.loads((directorio / v / "manifest.json").read_text(encoding="utf-8"))
        res.append({"version": v} | {c: manifiesto.get(c) for c in campos})
    return res


def componer_meta(ciudad: dict, barrios: dict, contenidos: dict[str, bytes], cartografias: list[dict]) -> dict:
    with open(collacion.raiz() / "dbt" / "dbt_project.yml", encoding="utf-8") as f:
        parametros = yaml.safe_load(f)["vars"]
    return {
        "esquema": VERSION_ESQUEMA,
        "datos_hasta": ciudad["inscripciones_registrales"]["fecha_observacion"],
        "primer_mes": ciudad["meses"][0]["mes"],
        "ultimo_mes": ciudad["meses"][-1]["mes"],
        "versiones": {"collacion": collacion.__version__, "contrato_fuente": cargar_contrato()["version"]},
        "parametros": {"min_celda": parametros["min_celda"], "n_ausencias": parametros["n_ausencias"]},
        "atribuciones": [ATRIBUCION_REGISTRO],
        "cartografias": cartografias,
        "notas": NOTAS,
        "ficheros": {n: {"sha256": hashlib.sha256(c).hexdigest(), "bytes": len(c)} for n, c in contenidos.items()},
    }


def validar(docs: dict[str, dict]) -> None:
    """Esquemas (lista blanca de campos), privacidad y deducción. Los mensajes no llevan valores."""
    from jsonschema import Draft202012Validator

    esquemas = collacion.raiz() / "contracts" / "oro" / f"v{VERSION_ESQUEMA}"
    for nombre, doc in docs.items():
        esquema = json.loads((esquemas / nombre.replace(".json", ".schema.json")).read_text(encoding="utf-8"))
        error = next(Draft202012Validator(esquema).iter_errors(doc), None)
        if error is not None:
            raise ErrorCaptura("E_ESQUEMA_ORO", f"{nombre} no cumple su esquema ({error.validator})")
        # La versión de cartografía es un hash corto: sus cifras no son un teléfono.
        texto = re.sub(r'"[0-9a-f]{16}"', '""', json.dumps(doc, ensure_ascii=False))
        problemas = privacidad.problemas_registro(json.loads(texto))
        if problemas:
            raise ErrorCaptura("E_PRIVACIDAD", f"{nombre} contiene textos con forma de {', '.join(problemas)}")
    despejadas = deduccion.determinadas(docs["ciudad.json"], docs["barrios.json"], **docs["meta.json"]["parametros"])
    if despejadas:
        raise ErrorCaptura("E_DEDUCCION", f"{len(despejadas)} valores suprimidos se pueden despejar con lo publicado")


def construir(datos: Path, trabajo: Path, directorio_cartografia: Path, hasta_mes: str | None = None) -> Path:
    """`dbt build` completo (modelos y tests) en un directorio de trabajo. Devuelve la base privada."""
    base = trabajo / "plata.duckdb"
    env = os.environ | {
        "COLLACION_DATOS": str(datos.resolve()),
        "COLLACION_PLATA": str(base),
        "COLLACION_CARTOGRAFIA": str(directorio_cartografia),
        "DBT_TARGET_PATH": str(trabajo / "target"),
        "DBT_LOG_PATH": str(trabajo / "logs"),
        "DO_NOT_TRACK": "1",
        "PYTHONUTF8": "1",
    }
    orden = [sys.executable, "-m", "dbt.cli.main", "--no-use-colors", "build"]
    if hasta_mes:
        orden += ["--vars", json.dumps({"oro_hasta_mes": hasta_mes})]
    r = subprocess.run(
        [*orden, "--project-dir", "dbt", "--profiles-dir", "dbt"], cwd=collacion.raiz(), env=env, capture_output=True
    )
    if r.returncode != 0:
        try:
            resultados = json.loads((trabajo / "target" / "run_results.json").read_text(encoding="utf-8"))["results"]
            malos = sorted(x["unique_id"].split(".")[2] for x in resultados if x["status"] in ("fail", "error"))
        except (OSError, ValueError, KeyError):
            malos = []
        detalle = f": {', '.join(malos[:10])}" if malos else ""
        raise ErrorCaptura("E_DBT", f"dbt build no ha pasado; se conserva la salida anterior{detalle}")
    return base


def _auxiliares(salida: Path) -> tuple[Path, Path]:
    return salida.with_name(f".{salida.name}.nuevo"), salida.with_name(f".{salida.name}.anterior")


def recuperar(salida: Path) -> bool:
    """Deshace lo que dejara a medias una exportación interrumpida. Cierto si ha devuelto la salida anterior."""
    salida = salida.resolve()
    nuevo, anterior = _auxiliares(salida)
    devuelta = not salida.exists() and anterior.exists()
    if devuelta:  # murió entre los dos cambios de nombre
        os.replace(anterior, salida)
    for resto in (nuevo, anterior):
        if resto.exists():
            shutil.rmtree(resto)
    return devuelta


def comprobar(salida: Path) -> None:
    """Para quien despliega: los tres ficheros están y los dos de datos son los que describe `meta.json`."""
    try:
        huellas = json.loads((salida / "meta.json").read_text(encoding="utf-8"))["ficheros"]
        completo = set(huellas) == {"ciudad.json", "barrios.json"} and all(
            hashlib.sha256((salida / n).read_bytes()).hexdigest() == h["sha256"] for n, h in huellas.items()
        )
    except (OSError, ValueError, KeyError, TypeError):
        completo = False
    if not completo:
        raise ErrorCaptura("E_CONJUNTO", "la salida falta, está incompleta o mezcla dos ediciones")


def publicar(contenidos: dict[str, bytes], salida: Path) -> str:
    """Cambia el directorio entero: nunca queda una mezcla de dos ediciones."""
    salida = salida.resolve()
    recuperar(salida)
    nuevo, anterior = _auxiliares(salida)
    if salida.exists():
        ajenos = {p.name for p in salida.iterdir()} - set(contenidos)
        if ajenos:
            raise ErrorCaptura("E_SALIDA", f"el directorio de salida contiene {len(ajenos)} elementos ajenos")
        if all((salida / n).is_file() and (salida / n).read_bytes() == c for n, c in contenidos.items()):
            return "sin_cambios"
    nuevo.mkdir(parents=True)
    for nombre, contenido in contenidos.items():
        (nuevo / nombre).write_bytes(contenido)
    habia = salida.exists()
    if habia:
        os.replace(salida, anterior)
    try:
        os.replace(nuevo, salida)
    except BaseException:
        if habia:
            os.replace(anterior, salida)
        raise
    shutil.rmtree(anterior, ignore_errors=True)
    return "ok"


def exportar(
    datos: Path, salida: Path, directorio_cartografia: Path | None = None, hasta_mes: str | None = None
) -> dict:
    """Construye, comprueba y publica. Devuelve un resumen apto para imprimir.

    Con `hasta_mes` la salida termina en ese mes, que tiene que estar cerrado (edición mensual, D10).
    """
    # Lo primero: si lo que sigue falla, la última salida válida tiene que estar en su sitio.
    recuperada = recuperar(salida)
    directorio = directorio_cartografia or cartografia.directorio(cargar_config()["barrios"])
    with tempfile.TemporaryDirectory(prefix="collacion_oro_", ignore_cleanup_errors=True) as tmp:
        ciudad, barrios = componer(construir(datos, Path(tmp), directorio, hasta_mes))
    if hasta_mes:
        ultimo = ciudad["meses"][-1]
        if ultimo["mes"] != hasta_mes or ultimo["provisional"] or not ultimo["bajas_cerradas"]:
            raise ErrorCaptura("E_MES_ABIERTO", "el mes pedido no está cerrado: no se puede publicar su edición")
    contenidos = {"ciudad.json": serializar(ciudad), "barrios.json": serializar(barrios)}
    meta = componer_meta(ciudad, barrios, contenidos, _cartografias(directorio, barrios))
    contenidos["meta.json"] = serializar(meta, indent=2)
    validar({"ciudad.json": ciudad, "barrios.json": barrios, "meta.json": meta})
    estado = publicar(contenidos, salida)
    comprobar(salida)
    ataque = deduccion.atacar(ciudad, barrios, **meta["parametros"])
    return {
        "estado": estado,
        "recuperada": recuperada,
        "datos_hasta": meta["datos_hasta"],
        "meses": len(ciudad["meses"]),
        "bytes": {nombre: len(c) for nombre, c in contenidos.items()},
        "deduccion": {"valores_atacados": len(ataque), "determinados": sum(h.determinada for h in ataque)},
    }
