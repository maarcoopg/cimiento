"""Anota en `ops/` una ejecución que no dejó registro: instalación fallida, tiempo agotado, rescate...

Lo ejecuta el segundo trabajo del workflow, antes de instalar nada: solo biblioteca estándar. Cada
ejecución se identifica por `<run_id>-<run_attempt>`, así que repetirlo no duplica la línea.
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path

from collacion.almacen import Almacen
from collacion.errores import ErrorCaptura, motivo


def anotar(datos: Path, ejecucion: str, inicio: str | None = None) -> bool:
    """Cierto si ha añadido la línea; falso si la ejecución ya tenía la suya."""
    if not re.fullmatch(r"[0-9]+-[0-9]+", ejecucion):
        raise ErrorCaptura("E_EJECUCION", "el identificador de la ejecución no tiene el formato esperado")
    alm = Almacen(datos)
    if any(r.get("ejecucion") == ejecucion for r in alm.leer_ejecuciones()):
        return False
    momento = dt.datetime.fromisoformat(inicio) if inicio else dt.datetime.now(dt.UTC)
    alm.registrar_ejecucion(
        {
            "run_id": f"{momento.strftime('%Y%m%dT%H%M%SZ')}-intento",
            "ejecucion": ejecucion,
            "tipo": "captura",
            "inicio_utc": momento.isoformat(timespec="seconds"),
            "capture_date": f"{momento:%Y-%m-%d}",
            "estado": "error",
            "motivos": ["E_SIN_REGISTRO: la ejecución terminó sin dejar registro en main"],
            "avisos": [],
        }
    )
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="collacion.intento")
    ap.add_argument("--datos", type=Path, required=True)
    ap.add_argument("--ejecucion", required=True, help="<run_id>-<run_attempt> del trabajo de captura")
    ap.add_argument("--inicio", help="inicio de ese trabajo (ISO, UTC)")
    args = ap.parse_args(argv)
    try:
        nuevo = anotar(args.datos, args.ejecucion, args.inicio)
    except Exception as e:
        print(f"::error::{motivo(e)}", file=sys.stderr)
        return 1
    print("Ejecución sin registro: anotada como error." if nuevo else "La ejecución ya tiene su registro.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
