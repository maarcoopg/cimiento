"""Línea de órdenes: `python -m cimiento <orden>`."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

import duckdb

from cimiento import contrato as contrato_mod
from cimiento import fuente
from cimiento.perfil import perfilar


def orden_perfilar(args: argparse.Namespace) -> int:
    """Perfil agregado de la fuente (F0). Solo recuentos: nunca filas ni códigos."""
    from cimiento.captura import cargar_config

    contrato = contrato_mod.cargar_contrato()
    tmpdir = None
    try:
        if args.local:
            crudo, meta = args.local, {"url": None, "sha256": fuente.sha256_fichero(args.local)}
        else:
            tmpdir = Path(tempfile.mkdtemp(prefix="openrta_"))
            crudo = tmpdir / "openrta.json"
            meta = fuente.descargar(contrato["source"]["url"], crudo, fuente.Politica.desde_config(cargar_config()))
        con = duckdb.connect()
        fuente.cargar_json(con, crudo)
        columnas = contrato_mod.comprobar_columnas(contrato_mod.columnas_fuente(con), contrato)
        informe = {"descarga": meta, "contrato": columnas}
        if columnas["faltan_requeridas"]:
            print(json.dumps(columnas, ensure_ascii=False, indent=2))
            print("Faltan columnas requeridas por el contrato: fallo duro.", file=sys.stderr)
            return 1
        informe["perfil"] = perfilar(con, contrato)
        con.close()
        texto = json.dumps(informe, ensure_ascii=False, indent=2, default=str)
        if args.informe:
            args.informe.write_text(texto, encoding="utf-8", newline="\n")
        else:
            sys.stdout.reconfigure(encoding="utf-8")
            print(texto)
    finally:
        if tmpdir and not args.conservar_crudo:
            shutil.rmtree(tmpdir, ignore_errors=True)
    return 0


# Códigos de salida de `capturar`: 0 ok o sin cambios, 3 cuarentena, 1 error.
SALIDA = {"ok": 0, "sin_cambios": 0, "liberada": 0, "cuarentena": 3, "error": 1}


def _imprimir(registro: dict) -> None:
    """Imprime exactamente el registro saneado que se escribió en pipeline_runs."""
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(registro, ensure_ascii=False, indent=2, default=str))


def orden_capturar(args: argparse.Namespace) -> int:
    from cimiento.captura import capturar

    descargador = consultas = None
    if args.local:
        # Fuente local (pruebas o reproceso): sin cabeceras HTTP ni consultas a la API.
        def descargador(_url, destino):
            shutil.copyfile(args.local, destino)
            return {"url": None, "sha256": fuente.sha256_fichero(destino), "bytes_recibidos": destino.stat().st_size}

        def consultas():
            return {}

    registro = capturar(args.datos, descargador=descargador, consultas=consultas)
    _imprimir(registro)
    return SALIDA.get(registro["estado"], 1)


def orden_importar_f0(args: argparse.Namespace) -> int:
    from cimiento.captura import importar_captura_f0

    _imprimir(importar_captura_f0(args.datos, args.desde))
    return 0


def orden_liberar(args: argparse.Namespace) -> int:
    from cimiento.captura import liberar_cuarentena

    registro = liberar_cuarentena(args.datos, args.fecha, args.rev, args.motivo)
    _imprimir(registro)
    return SALIDA.get(registro["estado"], 1)


def orden_asignar(args: argparse.Namespace) -> int:
    from cimiento.captura import asignar_barrios

    registro = asignar_barrios(args.datos)
    _imprimir(registro)
    return SALIDA.get(registro["estado"], 1)


def orden_descargar_barrios(_args: argparse.Namespace) -> int:
    from cimiento import cartografia
    from cimiento.captura import cargar_config

    cfg = cargar_config()["barrios"]
    res = cartografia.descargar(cfg)
    _imprimir(res | {"version_vigente": cfg["version"]})
    return 0


def orden_exportar_oro(args: argparse.Namespace) -> int:
    from cimiento import oro
    from cimiento.errores import motivo

    try:
        _imprimir(oro.exportar(args.datos, args.salida))
    except Exception as e:  # solo código y mensaje propios: el texto ajeno podría llevar filas o rutas
        print(motivo(e), file=sys.stderr)
        return 1
    return 0


def orden_comprobar_oro(args: argparse.Namespace) -> int:
    from cimiento import oro

    return _ejecutar(lambda: oro.comprobar(args.salida))


def _ejecutar(accion: Callable[[], dict | None]) -> int:
    """Imprime el resultado; de un error, solo código y mensaje propios."""
    from cimiento.errores import motivo

    try:
        resultado = accion()
    except Exception as e:
        print(motivo(e), file=sys.stderr)
        return 1
    if resultado is not None:
        _imprimir(resultado)
    return 0


def orden_sustituir(args: argparse.Namespace) -> int:
    from cimiento.captura import sustituir_revision

    return _ejecutar(lambda: sustituir_revision(args.datos, args.fecha, args.rev, args.motivo))


def orden_interrupcion(args: argparse.Namespace) -> int:
    from cimiento.captura import registrar_interrupcion

    return _ejecutar(lambda: registrar_interrupcion(args.datos))


def orden_modelar(args: argparse.Namespace) -> int:
    from cimiento.calidad import modelar

    registro = modelar(args.datos)
    _imprimir(registro)
    return SALIDA.get(registro["estado"], 1)


def orden_edicion(args: argparse.Namespace) -> int:
    from cimiento import ediciones

    return _ejecutar(lambda: ediciones.generar(args.datos, rehacer=args.rehacer, motivo=args.motivo))


def orden_preparar(args: argparse.Namespace) -> int:
    from cimiento import publicacion

    return _ejecutar(lambda: publicacion.preparar(args.datos, args.destino))


def orden_comprobar_publicacion(args: argparse.Namespace) -> int:
    from cimiento import publicacion

    return _ejecutar(lambda: publicacion.comprobar(args.destino))


def construir_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="cimiento", description=__doc__)
    sub = ap.add_subparsers(dest="orden", required=True)

    p = sub.add_parser("perfilar", help="perfil agregado de la fuente (sin filas ni identificadores)")
    p.add_argument("--local", type=Path, help="JSON ya descargado (no hace petición HTTP)")
    p.add_argument("--informe", type=Path, help="escribe el perfil en este JSON")
    p.add_argument("--conservar-crudo", action="store_true", help="no borrar el fichero descargado")
    p.set_defaults(func=orden_perfilar)

    p = sub.add_parser("capturar", help="captura diaria: descarga, valida y archiva en el repo de datos")
    p.add_argument("--datos", type=Path, required=True, help="ruta del repositorio privado de datos")
    p.add_argument("--local", type=Path, help="usar este JSON como fuente en vez de descargar")
    p.set_defaults(func=orden_capturar)

    p = sub.add_parser("importar-f0", help="importa la captura manual de F0 como primera revisión")
    p.add_argument("--datos", type=Path, required=True, help="ruta del repositorio privado de datos")
    p.add_argument("--desde", type=Path, required=True, help="directorio _interno/capturas/AAAA-MM-DD")
    p.set_defaults(func=orden_importar_f0)

    p = sub.add_parser("liberar-cuarentena", help="promueve a bronce una captura en cuarentena (deja rastro en ops)")
    p.add_argument("--datos", type=Path, required=True, help="ruta del repositorio privado de datos")
    p.add_argument("--fecha", required=True, help="capture_date de la cuarentena (AAAA-MM-DD)")
    p.add_argument("--rev", type=int, required=True, help="revisión de la cuarentena")
    p.add_argument("--motivo", required=True, help="por qué se libera (queda registrado)")
    p.set_defaults(func=orden_liberar)

    p = sub.add_parser("asignar-barrios", help="calcula o repara las asignaciones de barrio que falten")
    p.add_argument("--datos", type=Path, required=True, help="ruta del repositorio privado de datos")
    p.set_defaults(func=orden_asignar)

    p = sub.add_parser("descargar-barrios", help="descarga y valida la capa oficial de barrios (no la activa)")
    p.set_defaults(func=orden_descargar_barrios)

    p = sub.add_parser("exportar-oro", help="construye la capa oro y exporta sus JSON publicables")
    p.add_argument("--datos", type=Path, required=True, help="ruta del repositorio privado de datos (solo lectura)")
    p.add_argument("--salida", type=Path, required=True, help="directorio de los JSON (solo para ellos)")
    p.set_defaults(func=orden_exportar_oro)

    p = sub.add_parser("comprobar-oro", help="falla si los JSON exportados faltan o no son de la misma edición")
    p.add_argument("--salida", type=Path, required=True, help="directorio de los JSON")
    p.set_defaults(func=orden_comprobar_oro)

    datos = argparse.ArgumentParser(add_help=False)
    datos.add_argument("--datos", type=Path, required=True, help="ruta del repositorio privado de datos")

    p = sub.add_parser(
        "sustituir-revision", parents=[datos], help="hace que cuente otra revisión válida de un día (D5)"
    )
    p.add_argument("--fecha", required=True, help="capture_date del día que se corrige (AAAA-MM-DD)")
    p.add_argument("--rev", type=int, required=True, help="revisión válida que pasa a contar")
    p.add_argument("--motivo", required=True, help="por qué se sustituye (queda registrado)")
    p.set_defaults(func=orden_sustituir)

    p = sub.add_parser("registrar-interrupcion", parents=[datos], help="anota una captura que murió sin dejar registro")
    p.set_defaults(func=orden_interrupcion)

    p = sub.add_parser("modelar", parents=[datos], help="dbt build completo; guarda solo el resumen de calidad")
    p.set_defaults(func=orden_modelar)

    p = sub.add_parser("edicion", parents=[datos], help="genera la edición del oro si la cadencia lo permite (D10)")
    p.add_argument("--rehacer", action="store_true", help="vuelve a generar la edición vigente; exige --motivo")
    p.add_argument("--motivo", help="por qué se rehace (queda registrado)")
    p.set_defaults(func=orden_edicion)

    p = sub.add_parser("preparar-publicacion", parents=[datos], help="escribe estado.json y la edición vigente del oro")
    p.add_argument("--destino", type=Path, required=True, help="clon del repositorio público")
    p.set_defaults(func=orden_preparar)

    p = sub.add_parser("comprobar-publicacion", help="última comprobación de lo que se va a subir")
    p.add_argument("--destino", type=Path, required=True, help="clon del repositorio público")
    p.set_defaults(func=orden_comprobar_publicacion)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    return args.func(args)
