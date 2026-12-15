"""La demo no toca el clon en el que corre y sus requisitos son los del proyecto. El recorrido entero, en CI."""

import importlib.util
import json
import subprocess
import tomllib
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture
def demo():
    spec = importlib.util.spec_from_file_location("demo", RAIZ / "scripts" / "demo.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_los_datos_no_se_toman_por_el_repo_de_codigo(demo, tmp_path, monkeypatch):
    """Si se tomaran, la captura crearía la rama `geo` en el clon."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    datos = tmp_path / ".demo" / "datos"
    datos.mkdir(parents=True)
    monkeypatch.setattr(demo, "DEMO", tmp_path / ".demo")
    orden = ["git", "-C", str(datos), "rev-parse", "--is-inside-work-tree"]
    assert subprocess.run(orden, capture_output=True).returncode == 0
    assert subprocess.run(orden, capture_output=True, env=demo.entorno()).returncode != 0


def test_el_entorno_ignora_las_variables_de_quien_ejecuta(demo, monkeypatch):
    monkeypatch.setenv("COLLACION_RAIZ", "otra")
    monkeypatch.setenv("COLLACION_DATOS", "reales")
    env = demo.entorno()
    assert "COLLACION_RAIZ" not in env and env["COLLACION_DATOS"] == str(demo.DATOS)


def test_requisitos_iguales_a_los_declarados(demo):
    proyecto = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert proyecto["requires-python"] == ">=" + ".".join(map(str, demo.PYTHON_MIN))
    paquete = RAIZ / "web" / "package.json"
    if not paquete.is_file():
        pytest.skip("sin la carpeta web (imagen de Docker)")
    node = json.loads(paquete.read_text(encoding="utf-8"))["engines"]["node"]
    assert node == ">=" + ".".join(map(str, demo.NODE_MIN))
