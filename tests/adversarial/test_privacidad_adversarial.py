"""F3: PII en columnas permitidas, metadatos y excepciones; salida, ops y manifiestos siempre limpios."""

from __future__ import annotations

import json

import pytest

from collacion import captura, fuente
from collacion.cli import main
from tests.adversarial.util import PROHIBIDOS, auditar_datos, base_buena, dia, ejecutar, n_bronce, n_cuarentena, runs
from tests.conftest import EMAIL_FALSO, TELEFONO_FALSO, generar_filas

COLUMNAS_PERMITIDAS_TEXTO = [
    "group",
    "categories",
    "modalities",
    "municipalities",
    "provinces",
    "postal_code",
    "objects_type_id",
    "rental_type_ind",
]
CORREOS = [EMAIL_FALSO, EMAIL_FALSO.upper(), "a@b.co", f"contacto: {EMAIL_FALSO} (titular)"]
TELEFONOS = [
    TELEFONO_FALSO,
    "600 111 222",
    "600-111-222",
    "600.111.222",
    "+34 600 111 222",
    "+34600111222",
    "0034600111222",
    "6 0 0 1 1 1 2 2 2",
    "llamar al 600111222 por la tarde",
    "955123456",
]


@pytest.mark.parametrize("col", COLUMNAS_PERMITIDAS_TEXTO)
@pytest.mark.parametrize("pii", CORREOS)
def test_correo_en_columna_permitida_aborta(datos, col, pii):
    filas = generar_filas()
    filas[4][col] = pii
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_PRIVACIDAD")
    assert n_bronce(datos) == 0 and n_cuarentena(datos) == 0


@pytest.mark.parametrize("pii", TELEFONOS)
def test_telefono_en_columna_permitida_aborta(datos, pii):
    filas = generar_filas()
    filas[4]["categories"] = pii
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_PRIVACIDAD")
    assert n_bronce(datos) == 0 and n_cuarentena(datos) == 0


def test_pii_en_columna_permitida_no_deja_coordenadas_en_geo(datos):
    from collacion import geo

    filas = generar_filas()
    filas[4]["group"] = EMAIL_FALSO
    ejecutar(datos, filas, dia(0))
    assert geo.entradas_rama(datos) == []


def test_pii_en_columna_permitida_tras_historia_no_toca_lo_anterior(datos):
    base_buena(datos)
    filas = generar_filas()
    filas[4]["postal_code"] = TELEFONO_FALSO
    r = ejecutar(datos, filas, dia(1))
    assert r["estado"] == "error" and n_bronce(datos) == 1


def test_pii_con_formato_irreconocible_se_documenta():
    """Límite conocido (no es fallo): correos ofuscados no se detectan por forma. Se deja constancia."""
    from collacion import privacidad

    assert privacidad.problemas_texto("titular (arroba) example punto com") == []


def test_columnas_personales_conocidas_no_llegan_a_ninguna_salida(datos):
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "ok"
    for p in PROHIBIDOS:
        assert p not in json.dumps(r)


def test_columnas_guia_con_contacto_se_descartan(datos):
    filas = generar_filas()
    for f in filas[:30]:
        f["guide_email"], f["guide_phone"] = EMAIL_FALSO, TELEFONO_FALSO
        f["guide_road_name"] = "Calle Ficticia"
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "ok"
    assert not any("guide_" in a for a in r["avisos"])


# ---- metadatos y excepciones ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "meta",
    [
        {"etag": EMAIL_FALSO},
        {"etag": "VUT/XX/00001"},
        {"last_modified": f"{EMAIL_FALSO} 600111222"},
        {"url": f"https://datos.juntadeandalucia.es/x?mail={EMAIL_FALSO}"},
        {"url_final": f"https://www.juntadeandalucia.es/x?tel={TELEFONO_FALSO}"},
        {"url_final": f"https://{EMAIL_FALSO}@www.juntadeandalucia.es/"},
        {"url_final": "https://www.juntadeandalucia.es/VUT/XX/00001"},
        {"intentos": EMAIL_FALSO},
    ],
    ids=str,
)
def test_pii_en_metadatos_http_no_sale(datos, meta):
    r = ejecutar(datos, generar_filas(), dia(0), **meta)
    assert r["estado"] in ("ok", "error")  # las pruebas de contenido las hace `ejecutar` (auditoría)


def test_pii_en_consultas_de_la_api_no_sale(datos):
    r = ejecutar(
        datos,
        generar_filas(),
        dia(0),
        consultas=lambda: {"fecha_fuente": f"{EMAIL_FALSO}", "recuento_api": TELEFONO_FALSO},
    )
    assert r["estado"] == "ok"


@pytest.mark.parametrize("donde", ["cargar_json", "sha256_fichero"])
def test_excepcion_ajena_con_pii_se_registra_solo_por_tipo(datos, monkeypatch, donde):
    def falla(*_a, **_k):
        raise ValueError(f"fila {EMAIL_FALSO} VUT/XX/00001 coord 235001,5 {TELEFONO_FALSO}")

    monkeypatch.setattr(fuente, donde, falla)
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "error" and r["motivos"] == ["E_INTERNO: excepción ValueError"]


def test_excepcion_de_duckdb_por_json_roto_no_copia_el_contenido(datos):
    roto = b'[{"id": 1, "email": "' + EMAIL_FALSO.encode() + b'", "registration_code": "VUT/XX/00001", '
    r = ejecutar(datos, roto, dia(0))
    assert r["estado"] == "error"
    assert r["motivos"][0].startswith(("E_INTERNO", "E_"))


def test_error_en_git_no_copia_la_salida_de_git(datos, monkeypatch):
    from collacion import geo

    def git_roto(repo, *args, **k):
        raise geo.ErrorCaptura("E_GIT", f"git {args[0]} falló (código 128)")

    monkeypatch.setattr(geo, "_git", git_roto)
    r = ejecutar(datos, generar_filas(), dia(0))
    assert r["estado"] == "ok"  # la captura está guardada; el fallo de geo es un aviso
    assert any(a.startswith("geo:") for a in r["avisos"])


def test_salida_de_consola_nunca_contiene_pii_ni_en_cuarentena(datos, tmp_path, capsys):
    filas = generar_filas()
    filas[3]["registration_code"] = filas[2]["registration_code"].lower()
    for f in filas[:50]:
        f["coord_x"] = "abc"
    f = tmp_path / "q.json"
    f.write_text(json.dumps(filas), encoding="utf-8")
    assert main(["capturar", "--datos", str(datos), "--local", str(f)]) == 3
    salida = capsys.readouterr()
    for p in PROHIBIDOS:
        assert p not in salida.out and p not in salida.err
    assert json.loads(salida.out) == runs(datos)[-1]
    auditar_datos(datos)


def test_ops_y_manifiestos_de_cuarentena_sin_pii(datos):
    base_buena(datos)
    filas = generar_filas()
    for f in filas:
        if f["municipality_id"] == 6372:
            f["coord_x"] = "-"
    ejecutar(datos, filas, dia(1))
    textos = (datos / "ops" / "pipeline_runs.jsonl").read_text(encoding="utf-8")
    assert "VUT/XX" not in textos and "4142000" not in textos


def test_repo_de_datos_sin_coordenadas_en_el_arbol_principal(datos):
    ejecutar(datos, generar_filas(), dia(0))
    for p in datos.rglob("*"):
        if p.is_file() and ".git" not in p.parts:
            assert "geo.parquet" not in p.name, p
    assert captura  # el módulo bajo prueba se importa para fijar la API usada
