"""Fixtures de las pruebas adversariales: temporales aislados (se comprueba que no queda nada)."""

from __future__ import annotations

import tempfile

import pytest


@pytest.fixture(autouse=True)
def tmp_aislado(tmp_path, monkeypatch):
    """El temporal del sistema se redirige a una carpeta de la prueba. Al terminar tiene que estar
    vacía: el JSON crudo (con PII) y los índices temporales de git no pueden quedar en disco."""
    d = tmp_path / "tmp-sistema"
    d.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(d))
    yield d
    restos = [p.name for p in d.iterdir()]
    assert not restos, f"temporales sin borrar: {restos}"
