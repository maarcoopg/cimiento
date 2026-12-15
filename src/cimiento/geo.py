"""Bronce-geo: coordenadas en una rama huérfana `geo` del repo de datos, con retención.

Cada ejecución reconstruye la rama como UN único commit sin padres que contiene solo las
últimas N capturas (`geo/capture_date=.../rev=NN/geo.parquet`). Así las coordenadas nunca
entran en el historial de la rama principal. Se hace con órdenes de bajo nivel de git y un
índice temporal: no toca el árbol de trabajo ni el índice del repositorio.

Limitación: los commits anteriores de `geo` quedan inalcanzables; GitHub los purga a su
ritmo tras el force-push (ver docs/decisiones.md, D2).
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

from cimiento.errores import ErrorCaptura

RE_ENTRADA = re.compile(r"^geo/capture_date=(\d{4}-\d{2}-\d{2})/rev=(\d+)/")
AUTOR = {
    "GIT_AUTHOR_NAME": "cimiento-captura",
    "GIT_AUTHOR_EMAIL": "cimiento-captura@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "cimiento-captura",
    "GIT_COMMITTER_EMAIL": "cimiento-captura@users.noreply.github.com",
}


def es_repo_git(ruta: Path) -> bool:
    r = subprocess.run(["git", "-C", str(ruta), "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() == "true"


def _git(repo: Path, *args: str, env: dict | None = None, entrada: bytes | None = None) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, env=env, input=entrada)
    if r.returncode != 0:
        # Nunca se copia la salida de git al mensaje: solo la orden y el código de salida.
        raise ErrorCaptura("E_GIT", f"git {args[0]} falló (código {r.returncode})")
    return r.stdout.decode().strip()


def entradas_rama(repo: Path, rama: str = "geo") -> list[tuple[str, int]]:
    """Capturas (fecha, rev) presentes en la rama geo."""
    if not _existe_rama(repo, rama):
        return []
    rutas = _git(repo, "ls-tree", "-r", "--name-only", f"refs/heads/{rama}").splitlines()
    return sorted({(m.group(1), int(m.group(2))) for p in rutas if (m := RE_ENTRADA.match(p))})


def _existe_rama(repo: Path, rama: str) -> bool:
    r = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"refs/heads/{rama}"], capture_output=True
    )
    return r.returncode == 0


def actualizar_rama_geo(
    repo: Path, fichero: Path, fecha: str, rev: int, manifiesto: bytes, rama: str = "geo", retener: int = 90
) -> dict:
    """Añade la captura a la rama geo y la reescribe con solo las últimas `retener` capturas."""
    repo, fichero = Path(repo).resolve(), Path(fichero).resolve()
    if not es_repo_git(repo):
        return {"estado": "omitido", "motivo": "el directorio de datos no es un repositorio git"}
    with tempfile.TemporaryDirectory(prefix="cimiento_geo_") as tmp:
        env = os.environ | AUTOR | {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        if _existe_rama(repo, rama):
            _git(repo, "read-tree", f"refs/heads/{rama}", env=env)
        else:
            _git(repo, "read-tree", "--empty", env=env)
        base = f"geo/capture_date={fecha}/rev={rev:02d}"
        blob = _git(repo, "hash-object", "-w", "--no-filters", str(fichero), env=env)
        blob_m = _git(repo, "hash-object", "-w", "--no-filters", "--stdin", env=env, entrada=manifiesto)
        _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{base}/geo.parquet", env=env)
        _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob_m},{base}/manifest.json", env=env)

        rutas = _git(repo, "ls-files", env=env).splitlines()
        capturas = sorted({(m.group(1), int(m.group(2))) for p in rutas if (m := RE_ENTRADA.match(p))})
        sobran = set(capturas[:-retener]) if retener > 0 else set(capturas)
        quitar = [p for p in rutas if (m := RE_ENTRADA.match(p)) and (m.group(1), int(m.group(2))) in sobran]
        for p in quitar:
            _git(repo, "update-index", "--force-remove", p, env=env)
        arbol = _git(repo, "write-tree", env=env)
        n = len(capturas) - len(sobran)
        commit = _git(repo, "commit-tree", arbol, "-m", f"geo: {n} capturas (última {fecha} rev={rev:02d})", env=env)
        _git(repo, "update-ref", f"refs/heads/{rama}", commit, env=env)
    return {"estado": "ok", "rama": rama, "capturas": n, "eliminadas": len(sobran), "commit": commit}
