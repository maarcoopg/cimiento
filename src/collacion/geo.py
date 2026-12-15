"""Bronce-geo: coordenadas en una rama huérfana `geo` del repo de datos, con retención.

Cada ejecución reconstruye la rama como UN único commit sin padres que contiene solo las
capturas de los últimos N días (`geo/capture_date=.../rev=NN/geo.parquet`); la caducidad se
aplica en todas las ejecuciones, haya captura nueva o no. Así las coordenadas nunca
entran en el historial de la rama principal. Se hace con órdenes de bajo nivel de git y un
índice temporal: no toca el árbol de trabajo ni el índice del repositorio.

Limitación: los commits anteriores de `geo` quedan inalcanzables; GitHub los purga a su
ritmo tras el force-push (ver docs/decisiones.md, D2).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from collacion.errores import ErrorCaptura

RE_ENTRADA = re.compile(r"^geo/capture_date=(\d{4}-\d{2}-\d{2})/rev=(\d+)/")
AUTOR = {
    "GIT_AUTHOR_NAME": "collacion-captura",
    "GIT_AUTHOR_EMAIL": "collacion-captura@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "collacion-captura",
    "GIT_COMMITTER_EMAIL": "collacion-captura@users.noreply.github.com",
}


def es_repo_git(ruta: Path) -> bool:
    r = subprocess.run(["git", "-C", str(ruta), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "true"


def _git(repo: Path, *args: str, env: dict | None = None, entrada: bytes | None = None) -> str:
    return _git_bytes(repo, *args, env=env, entrada=entrada).decode().strip()


def _git_bytes(repo: Path, *args: str, env: dict | None = None, entrada: bytes | None = None) -> bytes:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=env, input=entrada)
    if r.returncode != 0:
        # Nunca se copia la salida de git al mensaje: solo la orden y el código de salida.
        raise ErrorCaptura("E_GIT", f"git {args[0]} falló (código {r.returncode})")
    return r.stdout


def entradas_rama(repo: Path, rama: str = "geo") -> list[tuple[str, int]]:
    """Capturas (fecha, rev) presentes en la rama geo."""
    if not _existe_rama(repo, rama):
        return []
    rutas = _git(repo, "ls-tree", "-r", "--name-only", f"refs/heads/{rama}").splitlines()
    return sorted({(m.group(1), int(m.group(2))) for p in rutas if (m := RE_ENTRADA.match(p))})


def extraer(repo: Path, fecha: str, rev: int, destino: Path, rama: str = "geo") -> Path:
    """Copia a `destino` las coordenadas de una captura, comprobando su sha256 con el de su manifiesto."""
    base = f"refs/heads/{rama}:geo/capture_date={fecha}/rev={rev:02d}"
    contenido = _git_bytes(repo, "cat-file", "blob", f"{base}/geo.parquet")
    manifiesto = json.loads(_git_bytes(repo, "cat-file", "blob", f"{base}/manifest.json"))
    if hashlib.sha256(contenido).hexdigest() != manifiesto.get("sha256"):
        raise ErrorCaptura("E_INTEGRIDAD", "las coordenadas no coinciden con el sha256 de su manifiesto")
    destino.write_bytes(contenido)
    return destino


def _existe_rama(repo: Path, rama: str) -> bool:
    r = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{rama}"], capture_output=True
    )
    return r.returncode == 0


def reescribir_rama(
    repo: Path,
    hoy: dt.date,
    retener_dias: int,
    anadir: list[tuple[str, int, Path, bytes]] = (),
    rama: str = "geo",
    copiar: list[tuple[tuple[str, int], tuple[str, int]]] = (),
) -> dict:
    """Añade capturas y elimina las de más de `retener_dias` días. Si no hay nada que cambiar,
    no crea commit. `anadir` = [(fecha, rev, geo.parquet, manifiesto en bytes)]."""
    repo = Path(repo).resolve()
    if not es_repo_git(repo):
        return {"estado": "omitido", "motivo": "el directorio de datos no es un repositorio git"}
    limite = (hoy - dt.timedelta(days=retener_dias)).isoformat()
    with tempfile.TemporaryDirectory(prefix="collacion_geo_") as tmp:
        env = os.environ | AUTOR | {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        existia = _existe_rama(repo, rama)
        _git(repo, "read-tree", f"refs/heads/{rama}" if existia else "--empty", env=env)
        for fecha, rev, fichero, manifiesto in anadir:
            base = f"geo/capture_date={fecha}/rev={rev:02d}"
            blob = _git(repo, "hash-object", "-w", "--no-filters", str(Path(fichero).resolve()), env=env)
            blob_m = _git(repo, "hash-object", "-w", "--no-filters", "--stdin", env=env, entrada=manifiesto)
            _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{base}/geo.parquet", env=env)
            _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob_m},{base}/manifest.json", env=env)
        for (f0, r0), (f1, r1) in copiar:
            # Misma captura con otra revisión (p. ej. cuarentena liberada): se reutilizan los blobs.
            origen = f"geo/capture_date={f0}/rev={r0:02d}/"
            lineas = _git(repo, "ls-files", "-s", "--", origen, env=env).splitlines()
            if not lineas:
                raise ErrorCaptura("E_GEO", f"la rama geo no tiene {f0} rev={r0:02d}")
            for linea in lineas:
                info, ruta = linea.split("\t", 1)
                modo, blob, _etapa = info.split()
                nueva = ruta.replace(origen, f"geo/capture_date={f1}/rev={r1:02d}/", 1)
                _git(repo, "update-index", "--add", "--cacheinfo", f"{modo},{blob},{nueva}", env=env)
        rutas = _git(repo, "ls-files", env=env).splitlines()
        caducadas = [p for p in rutas if (m := RE_ENTRADA.match(p)) and m.group(1) < limite]
        for p in caducadas:
            _git(repo, "update-index", "--force-remove", p, env=env)
        vigentes = sorted(
            {(m.group(1), int(m.group(2))) for p in rutas if (m := RE_ENTRADA.match(p)) and m.group(1) >= limite}
        )
        n_caducadas = len({RE_ENTRADA.match(p).groups() for p in caducadas})
        if not anadir and not copiar and not caducadas:
            return {"estado": "sin_cambios", "rama": rama, "capturas": len(vigentes), "caducadas": 0}
        arbol = _git(repo, "write-tree", env=env)
        ultima = f"{vigentes[-1][0]} rev={vigentes[-1][1]:02d}" if vigentes else "ninguna"
        commit = _git(repo, "commit-tree", arbol, "-m", f"geo: {len(vigentes)} capturas (última {ultima})", env=env)
        _git(repo, "update-ref", f"refs/heads/{rama}", commit, env=env)
    return {"estado": "ok", "rama": rama, "capturas": len(vigentes), "caducadas": n_caducadas, "commit": commit}


def fusionar(repo: Path, remota: str, base: str, local: str, rama: str = "geo") -> None:
    """Deja en la rama el contenido de `remota` más lo que `local` añadió a `base`. Son commits.

    Solo lo añadido: lo que alguien haya borrado en el remoto no puede volver.
    """
    remotas, previas, propias = (
        dict(reversed(x.split("\t", 1)) for x in _git(repo, "ls-tree", "-r", c).splitlines()) if c else {}
        for c in (remota, base, local)
    )
    nuevas = {p: info for p, info in propias.items() if previas.get(p) != info}
    if any(p in remotas and remotas[p] != info for p, info in nuevas.items()):
        raise ErrorCaptura("E_GEO", "la rama geo remota ya tiene otras coordenadas para la misma revisión")
    with tempfile.TemporaryDirectory(prefix="collacion_geo_") as tmp:
        env = os.environ | AUTOR | {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(repo, "read-tree", remota or "--empty", env=env)
        for ruta, info in nuevas.items():
            modo, _tipo, blob = info.split()
            _git(repo, "update-index", "--add", "--cacheinfo", f"{modo},{blob},{ruta}", env=env)
        arbol = _git(repo, "write-tree", env=env)
        n = len({RE_ENTRADA.match(p).groups() for p in {**remotas, **nuevas} if RE_ENTRADA.match(p)})
        commit = _git(repo, "commit-tree", arbol, "-m", f"geo: {n} capturas", env=env)
        _git(repo, "update-ref", f"refs/heads/{rama}", commit, env=env)


def actualizar_rama_geo(
    repo: Path,
    fichero: Path,
    fecha: str,
    rev: int,
    manifiesto: bytes,
    rama: str = "geo",
    retener_dias: int = 90,
    hoy: dt.date | None = None,
) -> dict:
    """Añade una captura y aplica la caducidad por fecha."""
    hoy = hoy or dt.date.fromisoformat(fecha)
    return reescribir_rama(repo, hoy, retener_dias, [(fecha, rev, fichero, manifiesto)], rama)
