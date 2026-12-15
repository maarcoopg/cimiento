"""Subida al repo privado (F7): ni un rechazo del push ni una instalación fallida pierden nada."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from collacion import geo, intento, subida
from collacion.almacen import Almacen
from tests.sinteticos import ejecutar_fecha, filas_oro

OPS = "ops/pipeline_runs.jsonl"


def git(repo: Path, *args: str) -> str:
    ident = ("-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "core.autocrlf=false")
    return subprocess.run(
        ["git", "-C", str(repo), *ident, *args], check=True, capture_output=True, encoding="utf-8"
    ).stdout


def escribir(repo: Path, ruta: str, texto: str, modo: str = "w") -> None:
    (repo / ruta).parent.mkdir(parents=True, exist_ok=True)
    with open(repo / ruta, modo, encoding="utf-8", newline="\n") as f:
        f.write(texto)


def en_geo(repo: Path, fecha: str, tmp_path: Path, contenido: bytes = b"coord") -> None:
    fichero = tmp_path / "g.parquet"
    fichero.write_bytes(contenido)
    geo.reescribir_rama(repo, dt.date(2026, 12, 20), 90, [(fecha, 0, fichero, b"{}")])


class Escenario:
    def __init__(self, tmp: Path):
        self.tmp, self.remoto = tmp, tmp / "remoto.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remoto)], check=True)
        inicial = self.clon("inicial")
        git(inicial, "symbolic-ref", "HEAD", "refs/heads/main")
        escribir(inicial, OPS, "uno\n")
        escribir(inicial, "codigo.ref", "a\n")
        en_geo(inicial, "2026-12-14", tmp)
        self.humano(inicial, "geo")

    def clon(self, nombre: str) -> Path:
        destino = self.tmp / nombre
        subprocess.run(
            ["git", "clone", "-q", "--depth=1", "-c", "core.autocrlf=false", self.remoto.as_uri(), str(destino)],
            check=True,
            capture_output=True,
        )
        return destino

    def ejecucion(self, nombre: str) -> tuple[Path, str]:
        """Clon como el del workflow: main y geo, con el SHA de geo observado."""
        repo = self.clon(nombre)
        git(repo, "fetch", "-q", "--depth=1", "origin", "+refs/heads/geo:refs/heads/geo")
        return repo, git(repo, "rev-parse", "geo").strip()

    def humano(self, repo: Path, *ramas: str) -> None:
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "--allow-empty", "-m", "a mano")
        git(repo, "push", "-q", "--force", "origin", "HEAD:refs/heads/main", *ramas)

    def leer(self, ruta: str, rama: str = "main") -> str:
        return git(self.remoto, "show", f"{rama}:{ruta}")

    def rutas(self, rama: str = "main") -> list[str]:
        return git(self.remoto, "ls-tree", "-r", "--name-only", rama).split()


@pytest.fixture
def esc(tmp_path) -> Escenario:
    return Escenario(tmp_path)


def subir(repo: Path, geo_remota: str | None = None, ejecucion: str = "77-1") -> dict:
    return subida.subir(repo, ejecucion, "captura", geo_remota, espera_s=0)


def capturar(repo: Path, tmp: Path, fecha: str = "2026-12-15") -> None:
    escribir(repo, f"bronze/{fecha}/rev=00/manifest.json", "mio")
    escribir(repo, OPS, "mia\n", "a")
    en_geo(repo, fecha, tmp)


def test_subida_normal_y_sin_cambios(esc, tmp_path):
    repo, observada = esc.ejecucion("a")
    capturar(repo, tmp_path)
    assert subir(repo, observada) == {"estado": "ok", "intentos": 1}
    assert esc.leer(OPS) == "uno\nmia\n" and len(esc.rutas("geo")) == 4
    otro, observada = esc.ejecucion("b")
    assert subir(otro, observada) == {"estado": "sin_cambios"}


def test_main_y_geo_avanzan_durante_la_captura(esc, tmp_path):
    """El caso de relanzar una ejecución antigua: se combina todo y no se pisa nada."""
    repo, observada = esc.ejecucion("a")
    humano, _ = esc.ejecucion("h")
    capturar(repo, tmp_path)
    escribir(humano, OPS, "suya\n", "a")
    escribir(humano, "codigo.ref", "b\n")
    en_geo(humano, "2026-12-13", tmp_path)
    esc.humano(humano, "+geo")
    assert subir(repo, observada) == {"estado": "ok", "intentos": 2}
    assert esc.leer(OPS) == "uno\nsuya\nmia\n" and esc.leer("codigo.ref") == "b\n"
    assert "bronze/2026-12-15/rev=00/manifest.json" in esc.rutas()
    assert {r.split("/")[1][-2:] for r in esc.rutas("geo")} == {"13", "14", "15"}
    assert git(esc.remoto, "rev-list", "--count", "geo").strip() == "1"  # sigue siendo un commit sin historia
    assert not any("geo" in r for r in esc.rutas())


def test_lo_borrado_de_geo_no_vuelve(esc, tmp_path):
    repo, observada = esc.ejecucion("a")
    humano, _ = esc.ejecucion("h")
    capturar(repo, tmp_path)
    git(humano, "branch", "-D", "geo")
    en_geo(humano, "2026-12-13", tmp_path)  # ya sin el día 14
    esc.humano(humano, "+geo")
    assert subir(repo, observada)["estado"] == "ok"
    assert {r.split("/")[1][-2:] for r in esc.rutas("geo")} == {"13", "15"}


@pytest.mark.parametrize("choque", ["revision", "registro", "geo"])
def test_si_no_se_puede_combinar_va_a_una_rama_de_rescate(esc, tmp_path, choque, capsys):
    repo, observada = esc.ejecucion("a")
    humano, _ = esc.ejecucion("h")
    capturar(repo, tmp_path)
    if choque == "revision":
        escribir(humano, "bronze/2026-12-15/rev=00/manifest.json", "suyo")
    elif choque == "registro":
        escribir(humano, OPS, "reescrito\n")
    else:
        escribir(humano, "otro.txt", "x")
        en_geo(humano, "2026-12-15", tmp_path, b"otras")
    esc.humano(humano, "+geo")
    antes = esc.leer(OPS), git(esc.remoto, "rev-parse", "main", "geo")
    orden = ["--datos", str(repo), "--ejecucion", "77-1", "--mensaje", "captura", "--geo-remota", observada]
    assert subida.main(orden) == 1
    assert "rescate/captura-77-1" in capsys.readouterr().out
    assert (esc.leer(OPS), git(esc.remoto, "rev-parse", "main", "geo")) == antes
    assert esc.leer("bronze/2026-12-15/rev=00/manifest.json", "rescate/captura-77-1") == "mio"
    assert not any("geo" in r for r in esc.rutas("rescate/captura-77-1"))  # nunca coordenadas


def test_respuesta_perdida_no_duplica(esc, tmp_path, monkeypatch):
    """El servidor acepta el push, pero la respuesta no llega."""
    repo, observada = esc.ejecucion("a")
    capturar(repo, tmp_path)
    real, veces = subida._empujar, []

    def empujar(*args):
        veces.append(1)
        return real(*args) and len(veces) > 1

    monkeypatch.setattr(subida, "_empujar", empujar)
    assert subir(repo, observada) == {"estado": "ok", "intentos": 2}
    assert esc.leer(OPS) == "uno\nmia\n"


def test_intento_se_anota_una_vez_y_sin_instalar_nada(tmp_path):
    orden = ["--datos", str(tmp_path), "--ejecucion", "49576102177-2", "--inicio", "2026-12-15T23:59:00Z"]
    assert intento.main(orden) == 0 and intento.main(orden) == 0
    (linea,) = Almacen(tmp_path).leer_ejecuciones()
    assert (linea["capture_date"], linea["estado"], linea["ejecucion"]) == ("2026-12-15", "error", "49576102177-2")
    assert intento.main([*orden[:3], "49576102177-3", *orden[4:]]) == 0  # relanzar es otra ejecución
    assert len(Almacen(tmp_path).leer_ejecuciones()) == 2
    assert intento.main([*orden[:3], "$(x)", *orden[4:]]) == 1


def test_una_captura_con_registro_no_se_anota_de_nuevo(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "123456789012")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "3")
    r = ejecutar_fecha(tmp_path, dt.date(2026, 1, 14), 14, filas_oro("2026-01-14"))
    assert r["estado"] == "ok" and r["ejecucion"] == "123456789012-3"
    assert intento.anotar(tmp_path, "123456789012-3") is False


def test_subida_intento_y_vigilancia_no_necesitan_dependencias():
    """Con `-S` no hay site-packages: es lo que hay en la máquina si la instalación falla."""
    import sys

    codigo = "import sys; sys.path.insert(0, 'src'); import collacion.subida, collacion.intento, collacion.vigilancia"
    raiz = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "-S", "-E", "-c", codigo], cwd=raiz, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_registro_legible_tras_combinar(esc, tmp_path):
    """Un registro sin salto de línea final no se funde con la línea nueva."""
    repo, observada = esc.ejecucion("a")
    humano, _ = esc.ejecucion("h")
    escribir(repo, OPS, json.dumps({"a": 1}) + "\n", "a")
    escribir(humano, OPS, '{"b": 2}', "a")
    esc.humano(humano)
    assert subir(repo, observada)["estado"] == "ok"
    assert esc.leer(OPS).splitlines() == ["uno", '{"b": 2}', '{"a": 1}']
