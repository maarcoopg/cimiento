"""Sube al repo privado lo que una ejecución ha escrito, sin perderlo si `main` ha avanzado (D10).

Solo biblioteca estándar: el workflow lo usa también cuando la instalación ha fallado.

    PYTHONPATH=src python -m collacion.subida --datos <repo> --ejecucion <id> --mensaje "captura"

1. Un push atómico: `main` avanza sin forzar y `geo` se reemplaza solo si sigue como se leyó.
2. Si se rechaza, rehace el mismo cambio sobre el `main` y la `geo` actuales y lo reintenta. Solo sabe
   añadir ficheros y añadir líneas al final de `ops/*.jsonl`; nunca sobrescribe nada ajeno.
3. Si no puede (dos revisiones con el mismo número, por ejemplo), sube el commit original a una rama
   `rescate/<mensaje>-<id>` y termina en error. Las coordenadas no van en ella: solo viven en `geo`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
import tempfile
import time
from pathlib import Path

from collacion import geo
from collacion.errores import ErrorCaptura, motivo

INTENTOS = 4
BOT = "github-actions[bot]"
CORREO_BOT = "41898282+github-actions[bot]@users.noreply.github.com"
IDENTIDAD = {
    "GIT_AUTHOR_NAME": BOT,
    "GIT_AUTHOR_EMAIL": CORREO_BOT,
    "GIT_COMMITTER_NAME": BOT,
    "GIT_COMMITTER_EMAIL": CORREO_BOT,
}
RE_REGISTRO = re.compile(r"ops/[a-z_]+\.jsonl")


def _git(repo: Path, *args: str, entrada: bytes | None = None, indice: Path | None = None) -> bytes:
    env = os.environ | IDENTIDAD | ({"GIT_INDEX_FILE": str(indice)} if indice else {})
    return geo._git_bytes(repo, *args, env=env, entrada=entrada)


def _texto(repo: Path, *args: str, **kw) -> str:
    return _git(repo, *args, **kw).decode().strip()


def _blobs(repo: Path, commit: str) -> dict[str, str]:
    """Ruta -> «modo blob» de un commit."""
    res = {}
    for entrada in _git(repo, "ls-tree", "-r", "-z", commit).decode().split("\0"):
        if entrada:
            info, ruta = entrada.split("\t", 1)
            modo, _tipo, blob = info.split()
            res[ruta] = f"{modo},{blob}"
    return res


def rehacer(repo: Path, base: str, commit: str, actual: str) -> str:
    """El cambio `base`..`commit`, puesto encima de `actual`. Lanza E_CONFLICTO si pisaría algo."""
    antes, despues, ahora = (_blobs(repo, c) for c in (base, commit, actual))
    conflicto = ErrorCaptura("E_CONFLICTO", "el cambio no se puede poner encima de main sin pisar nada")
    if set(antes) - set(despues):
        raise conflicto
    with tempfile.TemporaryDirectory(prefix="collacion_subida_") as tmp:
        indice = Path(tmp) / "index"
        _git(repo, "read-tree", actual, indice=indice)
        for ruta, nuevo in despues.items():
            if nuevo in (antes.get(ruta), ahora.get(ruta)):
                continue
            if ahora.get(ruta) != antes.get(ruta):
                # Los dos lados lo han tocado: solo tiene arreglo si cada uno añadió líneas al final.
                if not RE_REGISTRO.fullmatch(ruta) or ruta not in ahora:
                    raise conflicto
                viejo, mio, suyo = (
                    _git(repo, "cat-file", "blob", x[ruta].split(",")[1]) if ruta in x else b""
                    for x in (antes, despues, ahora)
                )
                if not (mio.startswith(viejo) and suyo.startswith(viejo)):
                    raise conflicto
                separador = b"\n" if suyo and not suyo.endswith(b"\n") else b""
                blob = _texto(
                    repo, "hash-object", "-w", "--stdin", entrada=suyo + separador + mio[len(viejo) :], indice=indice
                )
                nuevo = f"100644,{blob}"
            _git(repo, "update-index", "--add", "--cacheinfo", f"{nuevo},{ruta}", indice=indice)
        arbol = _texto(repo, "write-tree", indice=indice)
    if arbol == _texto(repo, "rev-parse", f"{actual}^{{tree}}"):
        return actual  # ya estaba todo: el push anterior llegó aunque no se recibiera la respuesta
    mensaje = _git(repo, "log", "-1", "--format=%B", commit)
    return _texto(repo, "commit-tree", arbol, "-p", actual, "-F", "-", entrada=mensaje)


def _remoto(repo: Path, rama: str) -> str:
    """SHA de una rama del remoto, o vacío si no existe."""
    return _texto(repo, "ls-remote", "origin", f"refs/heads/{rama}").split("\t")[0]


def _empujar(repo: Path, commit: str, geo_remota: str | None) -> bool:
    refs, opciones = [f"{commit}:refs/heads/main"], []
    if geo_remota is not None:
        refs.append("refs/heads/geo:refs/heads/geo")
        opciones = [f"--force-with-lease=refs/heads/geo:{geo_remota}"]
    try:
        _git(repo, "push", "--quiet", "--atomic", *opciones, "origin", *refs)
    except ErrorCaptura:
        return False
    return True


def subir(datos: Path, ejecucion: str, mensaje: str, geo_remota: str | None = None, *, espera_s: float = 5) -> dict:
    """`geo_remota`: SHA de `geo` que se leyó al empezar («» si no existía); None, si no se sube `geo`."""
    if not re.fullmatch(r"[0-9]+-[0-9]+", ejecucion):
        raise ErrorCaptura("E_EJECUCION", "el identificador de la ejecución no tiene el formato esperado")
    repo = Path(datos).resolve()
    base = _texto(repo, "rev-parse", "HEAD")
    _git(repo, "add", "-A")
    if _git(repo, "diff", "--cached", "--name-only"):
        _git(repo, "commit", "--quiet", "-m", f"{mensaje} {dt.datetime.now(dt.UTC):%Y-%m-%d} (ejecución {ejecucion})")
    original = commit = _texto(repo, "rev-parse", "HEAD")
    if geo_remota is not None and not geo._existe_rama(repo, "geo"):
        geo_remota = None
    if commit == base and (geo_remota is None or geo_remota == _texto(repo, "rev-parse", "refs/heads/geo")):
        return {"estado": "sin_cambios"}
    geo_base, geo_local = geo_remota, _texto(repo, "rev-parse", "refs/heads/geo") if geo_remota is not None else ""
    for intento in range(INTENTOS):
        if intento:
            time.sleep(espera_s * intento)
        if _empujar(repo, commit, geo_remota):
            return {"estado": "ok", "intentos": intento + 1}
        try:
            _git(repo, "fetch", "--quiet", "--depth=1", "origin", "+refs/heads/main:refs/collacion/main")
            actual = _texto(repo, "rev-parse", "refs/collacion/main")
            commit = rehacer(repo, base, original, actual) if original != base else actual
            if geo_remota is not None and (nueva := _remoto(repo, "geo")) != geo_remota:
                if nueva:
                    _git(repo, "fetch", "--quiet", "--depth=1", "origin", "+refs/heads/geo:refs/collacion/geo")
                    nueva = _texto(repo, "rev-parse", "refs/collacion/geo")
                geo.fusionar(repo, nueva, geo_base, geo_local)
                geo_remota = nueva
        except ErrorCaptura as e:
            if e.codigo in ("E_CONFLICTO", "E_GEO"):
                break  # insistir no lo arregla
    if original == base:
        raise ErrorCaptura("E_SUBIDA", "no se ha podido actualizar la rama geo; main no tenía cambios")
    rama = f"rescate/{mensaje}-{ejecucion}"
    _git(repo, "push", "--quiet", "origin", f"{original}:refs/heads/{rama}")
    return {"estado": "rescate", "rama": rama}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="collacion.subida")
    ap.add_argument("--datos", type=Path, required=True)
    ap.add_argument("--ejecucion", required=True, help="<run_id>-<run_attempt>")
    ap.add_argument("--mensaje", required=True, choices=["captura", "modelado"])
    ap.add_argument("--geo-remota", help="SHA de geo leído al empezar; vacío si no existía")
    args = ap.parse_args(argv)
    try:
        res = subir(args.datos, args.ejecucion, args.mensaje, args.geo_remota)
    except Exception as e:
        print(f"::error::{motivo(e)}", file=sys.stderr)
        return 1
    if res["estado"] == "rescate":
        print(f"::error::main ha cambiado y no se puede combinar: los datos están en la rama {res['rama']}")
        return 1
    print(f"Subida: {res['estado']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
