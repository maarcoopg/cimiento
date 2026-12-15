"""F3: ficheros que NO son la fuente (vacío, truncado, HTML con 200...) no llegan a bronce."""

from __future__ import annotations

import json

import pytest

from collacion.cli import main
from tests.adversarial.util import auditar_datos, base_buena, dia, ejecutar, n_bronce, n_cuarentena, runs
from tests.conftest import generar_filas

BUENO = json.dumps(generar_filas(), ensure_ascii=False).encode()
HTML = (
    b"<html><head><title>Error 500</title></head><body>Servicio no disponible. "
    b"Contacto: soporte.ficticio@example.com 600 111 222</body></html>"
)

FUENTES_MALAS = {
    "vacio": b"",
    "solo_espacios": b"   \n  ",
    "corchete_abierto": b"[",
    "truncado_a_la_mitad": BUENO[: len(BUENO) // 2],
    "truncado_justo_antes_del_cierre": BUENO[:-1],
    "html_de_error_con_200": HTML,
    "html_envuelto_en_array": b"[" + HTML + b"]",
    "array_vacio": b"[]",
    "objeto_en_vez_de_array": b"{}",
    "objeto_con_error_json": b'{"error": "rate limit", "status": 429}',
    "null": b"null",
    "array_de_numeros": b"[1, 2, 3]",
    "array_de_objetos_vacios": b"[{}, {}, {}]",
    "bytes_no_utf8": b"\xff\xfe\x00\x01 no es json",
    "ndjson_en_vez_de_array": b"\n".join(json.dumps(f).encode() for f in generar_filas()[:20]),
    "dos_arrays_pegados": BUENO + BUENO,
    "bom_y_basura_al_final": b"\xef\xbb\xbf" + BUENO + b"\x00\x00",
}


@pytest.mark.parametrize("nombre", sorted(FUENTES_MALAS))
def test_fuente_mala_sin_historia_no_entra_en_bronce(datos, nombre):
    r = ejecutar(datos, FUENTES_MALAS[nombre], dia(0))
    assert r["estado"] in ("error", "cuarentena"), r
    assert n_bronce(datos) == 0
    assert r["motivos"], "sin motivo"
    assert runs(datos)[-1]["estado"] == r["estado"]


@pytest.mark.parametrize("nombre", sorted(FUENTES_MALAS))
def test_fuente_mala_con_historia_no_altera_lo_anterior(datos, nombre):
    base_buena(datos, dias=2)
    antes = sorted(p.as_posix() for p in (datos / "bronze").rglob("*") if p.is_file())
    contenido_antes = {p: p.read_bytes() for p in (datos / "bronze").rglob("*") if p.is_file()}
    r = ejecutar(datos, FUENTES_MALAS[nombre], dia(1))
    assert r["estado"] in ("error", "cuarentena"), r
    assert n_bronce(datos) == 1
    assert sorted(p.as_posix() for p in (datos / "bronze").rglob("*") if p.is_file()) == antes
    assert {p: p.read_bytes() for p in (datos / "bronze").rglob("*") if p.is_file()} == contenido_antes


def test_html_de_error_no_se_copia_a_ningun_sitio(datos):
    r = ejecutar(datos, HTML, dia(0))
    assert r["estado"] == "error"
    assert "Error 500" not in json.dumps(r) and "Servicio no disponible" not in json.dumps(r)


def test_fallo_de_la_fuente_no_envenena_la_reejecucion(datos):
    """Tras un fichero malo, la misma ejecución con la fuente buena se procesa (no «sin_cambios»)."""
    ejecutar(datos, HTML, dia(0))
    r = ejecutar(datos, generar_filas(), dia(0, hora=18))
    assert r["estado"] == "ok" and r["rev"] == 0
    assert n_bronce(datos) == 1


def test_fuente_mala_repetida_no_crea_revisiones(datos):
    for h in (10, 12, 14):
        assert ejecutar(datos, b"", dia(0, hora=h))["estado"] == "error"
    assert n_bronce(datos) == 0 and n_cuarentena(datos) == 0
    assert len(runs(datos)) == 3


def test_provincia_ausente_es_cuarentena(datos):
    """JSON válido pero sin una sola fila de Sevilla (p. ej. el filtro de la API cambió)."""
    filas = generar_filas()
    for f in filas:
        f["province_id"], f["provinces"] = 10, "CADIZ"
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "cuarentena" and any("0 filas" in m for m in r["motivos"])


def test_provincia_ausente_tras_historia_es_cuarentena(datos):
    base_buena(datos)
    filas = generar_filas()
    for f in filas:
        f["province_id"] = 10
    r = ejecutar(datos, filas, dia(1))
    assert r["estado"] == "cuarentena"
    assert n_bronce(datos) == 1


def test_sin_province_id_no_se_puede_filtrar(datos):
    filas = generar_filas()
    for f in filas:
        del f["province_id"]
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "error" and any("province_id" in m for m in r["motivos"])
    assert n_bronce(datos) == 0


def test_salida_de_consola_de_una_fuente_mala_no_filtra(datos, tmp_path, capsys):
    f = tmp_path / "malo.json"
    f.write_bytes(HTML)
    assert main(["capturar", "--datos", str(datos), "--local", str(f)]) == 1
    salida = capsys.readouterr()
    for texto in (salida.out, salida.err):
        assert "soporte.ficticio" not in texto and "600 111 222" not in texto
    assert json.loads(salida.out)["estado"] == "error"
    auditar_datos(datos)
