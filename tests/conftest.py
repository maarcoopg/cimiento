"""Datos sintéticos con la forma de OpenRTA. Sin red: nada de lo de aquí descarga."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

# Celdas (municipality_id, municipio, object_type_id, etiqueta) -> nº de registros.
CELDAS_BASE = {
    (6372, "SEVILLA", 46, "Vivienda de uso turístico"): 120,
    (6372, "SEVILLA", 3, "Hotel"): 40,
    (6400, "DOS HERMANAS", 46, "Vivienda de uso turístico"): 35,
    (6401, "CARMONA", 46, "Vivienda de uso turístico"): 3,
}
# PII ficticia: los tests comprueban que nunca llega a las salidas ni a los logs.
EMAIL_FALSO = "titular.ficticio@example.com"
TELEFONO_FALSO = "600111222"


def fila(i: int, mun_id: int, mun: str, tipo_id: int, tipo: str, provincia: int = 11) -> dict:
    return {
        "id": 900000 + i,
        "registration_code": f"VUT/XX/{i:05d}",
        "registration_date": "20200115",
        "activity_start_date": None,
        "object_type_id": tipo_id,
        "objects_type_id": tipo,
        "group_id": 1,
        "group": "Completa",
        "category_id": None,
        "categories": None,
        "modality_id": None,
        "modalities": None,
        "rental_type_ind": "C",
        "shared_ind": "N",
        "private_use_ind": "N",
        "ind_pub_open_rta": "S",
        "province_id": provincia,
        "provinces": "SEVILLA" if provincia == 11 else "CADIZ",
        "municipality_id": mun_id,
        "municipalities": mun,
        "core_id": None,
        "postal_code": "41001",
        "tot_gen_places": 4,
        "tot_gen_ua": 1,
        "father_id": None,
        "srid": "25830",
        "coord_x": f"{235000 + i},5",
        "coord_y": "4142000.25",
        # Columnas personales que la lista blanca debe descartar.
        "holder": "Titular Ficticio",
        "email": EMAIL_FALSO,
        "phone": TELEFONO_FALSO,
        "mobile": "-",
        "url": "-",
        "establishment_address": "Calle Ficticia 1",
        "catastral_ref": "0000000AA0000A0001AA",
        "name": "Piso ficticio",
        "guide_email": EMAIL_FALSO,
    }


def generar_filas(celdas: dict | None = None, inicio: int = 1, otras_provincias: int = 5) -> list[dict]:
    celdas = CELDAS_BASE if celdas is None else celdas
    filas, i = [], inicio
    for (mun_id, mun, tipo_id, tipo), n in celdas.items():
        for _ in range(n):
            filas.append(fila(i, mun_id, mun, tipo_id, tipo))
            i += 1
    for _ in range(otras_provincias):  # registros fuera de Sevilla: el filtro los descarta
        filas.append(fila(i, 1, "CADIZ", 46, "Vivienda de uso turístico", provincia=10))
        i += 1
    return filas


def escribir_json(ruta: Path, filas: list[dict]) -> Path:
    ruta.write_text(json.dumps(filas, ensure_ascii=False), encoding="utf-8")
    return ruta


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    """Las pruebas no pueden salir a la red: cualquier conexión falla."""
    import socket

    def prohibido(*_a, **_k):
        raise RuntimeError("las pruebas no deben usar la red")

    monkeypatch.setattr(socket.socket, "connect", prohibido)


@pytest.fixture
def fuente_sintetica(tmp_path: Path) -> Path:
    return escribir_json(tmp_path / "openrta.json", generar_filas())


@pytest.fixture
def datos(tmp_path: Path) -> Path:
    d = tmp_path / "collacion-datos"
    d.mkdir()
    subprocess.run(["git", "init", "-q", str(d)], check=True)
    return d
