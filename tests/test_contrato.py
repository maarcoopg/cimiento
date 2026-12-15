"""Contrato de datos y perfil agregado, con datos sintéticos (sin red)."""

from __future__ import annotations

import json

import duckdb

from collacion import contrato as contrato_mod
from collacion import fuente
from collacion.cli import main
from collacion.perfil import perfilar
from tests.conftest import EMAIL_FALSO, TELEFONO_FALSO, escribir_json, generar_filas

PROHIBIDAS = {"holder", "email", "phone", "mobile", "url", "establishment_address", "catastral_ref"}


def test_lista_blanca_no_incluye_columnas_personales():
    c = contrato_mod.cargar_contrato()
    blanca = set(c["columns"]) | set(c["geo_columns"])
    assert not blanca & PROHIBIDAS
    assert not any(col.startswith("guide_") for col in blanca)
    # El bronce principal no lleva coordenadas: van solo al bronce-geo.
    assert not {"coord_x", "coord_y"} & set(c["columns"])


def test_columnas_completas_sin_fallos(fuente_sintetica):
    con = duckdb.connect()
    fuente.cargar_json(con, fuente_sintetica)
    r = contrato_mod.comprobar_columnas(contrato_mod.columnas_fuente(con), contrato_mod.cargar_contrato())
    assert r["faltan_requeridas"] == []
    assert r["tipo_distinto"] == {}


def test_columna_ausente_y_tipo_cambiado(tmp_path):
    filas = generar_filas()
    for f in filas:
        del f["postal_code"]
        f["tot_gen_places"] = str(f["tot_gen_places"]) + " plazas"
    ruta = escribir_json(tmp_path / "roto.json", filas)
    con = duckdb.connect()
    fuente.cargar_json(con, ruta)
    r = contrato_mod.comprobar_columnas(contrato_mod.columnas_fuente(con), contrato_mod.cargar_contrato())
    assert r["faltan_requeridas"] == ["postal_code"]
    assert "tot_gen_places" in r["tipo_distinto"]


def test_perfil_solo_agregados(fuente_sintetica):
    con = duckdb.connect()
    fuente.cargar_json(con, fuente_sintetica)
    p = perfilar(con, contrato_mod.cargar_contrato())
    assert p["sevilla"]["provincia_filas"] == 198
    texto = json.dumps(p, default=str)
    assert EMAIL_FALSO not in texto and TELEFONO_FALSO not in texto
    assert "VUT/XX/0" not in texto  # ningún código de registro en el informe


def test_cli_perfilar_local(fuente_sintetica, tmp_path):
    salida = tmp_path / "perfil.json"
    assert main(["perfilar", "--local", str(fuente_sintetica), "--informe", str(salida)]) == 0
    assert json.loads(salida.read_text(encoding="utf-8"))["perfil"]["filas"] == 203


def test_dbt_y_python_normalizan_igual_el_codigo():
    """La macro de dbt es literalmente la expresión de Python: no pueden divergir sin que esto falle."""
    from collacion import contrato as contrato_mod

    macros = (contrato_mod.raiz() / "dbt" / "macros" / "collacion.sql").read_text(encoding="utf-8")
    cuerpo = macros.split("macro codigo_normalizado(columna) -%}")[1].split("{%- endmacro")[0].strip()
    assert cuerpo.replace("{{ columna }}", "registration_code") == contrato_mod.expresion_codigo()
