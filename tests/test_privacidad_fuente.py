"""Detector de PII, longitud de descarga y mensajes de error controlados."""

from __future__ import annotations

import duckdb
import pytest

from collacion import errores, fuente, geo, privacidad


@pytest.mark.parametrize(
    "texto",
    ["600111222", "600 111 222", "600-11-12-22", "600.111.222", "+34 600 111 222", "0034600111222", "+34600.11.12.22"],
)
def test_telefono_con_separadores(texto):
    assert "telefono" in privacidad.problemas_texto(f"contacto {texto} fin")


@pytest.mark.parametrize("texto", ["41001", "13701 filas", "2026-12-15", "mediana 9400", "500111222"])
def test_no_son_telefonos(texto):
    assert "telefono" not in privacidad.problemas_texto(texto)


@pytest.mark.parametrize("valor", ["600 111 222", "+34 600.111.222", "600-11-12-22"])
def test_parquet_con_columna_permitida_contaminada(tmp_path, valor):
    ruta = tmp_path / "x.parquet"
    duckdb.connect().execute(
        f"copy (select 'Hotel' as objects_type_id, '{valor}' as categories) to '{ruta.as_posix()}' (format parquet)"
    )
    problemas = privacidad.problemas_parquet(ruta, {"objects_type_id", "categories"})
    assert problemas == ["categories: 1 valores con forma de teléfono"]


def test_content_length_solo_sin_compresion():
    assert fuente.comparar_longitud(100, None, 100) is True
    assert fuente.comparar_longitud(100, "identity", 99) is False
    assert fuente.comparar_longitud(100, "gzip", 400) is None
    assert fuente.comparar_longitud(None, None, 400) is None


def test_motivo_nunca_copia_mensajes_ajenos():
    e = ValueError("Conversion Error: could not convert 'VUT/SE/01234' near titular@example.com")
    assert errores.motivo(e) == "E_INTERNO: excepción ValueError"
    assert errores.motivo(errores.ErrorCaptura("E_X", "algo")) == "E_X: algo"


def test_nombres_de_columna_raros_se_cuentan():
    assert errores.nombres_seguros(["postal_code", "a@b.com", "x y"]) == ["postal_code", "<2 nombres no imprimibles>"]


def test_error_de_git_sin_salida_de_git(tmp_path):
    with pytest.raises(errores.ErrorCaptura) as info:
        geo._git(tmp_path, "cat-file", "-p", "no-existe")
    assert info.value.codigo == "E_GIT" and "fatal" not in str(info.value)
