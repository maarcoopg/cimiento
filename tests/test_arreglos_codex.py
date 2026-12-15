"""Pruebas de los arreglos de la revisión de Codex sobre F2 (datos sintéticos, sin red)."""

from __future__ import annotations

import datetime as dt
import json
import subprocess

import pytest

from collacion import captura, geo, validacion
from collacion.almacen import Almacen
from collacion.cli import main
from collacion.errores import ErrorCaptura
from tests.conftest import escribir_json, generar_filas
from tests.test_captura import DIA1, DIA2, DIA3, celdas_con, ejecutar, runs

CONTRATO = captura.contrato_mod.cargar_contrato()
SHA = "a" * 64


# ---- 3+4+5: metadatos saneados, registro único, sin str(e) ---------------------------------------


def test_metadatos_con_formato_inesperado_se_descartan_con_aviso():
    meta = {
        "sha256": SHA,
        "bytes_recibidos": 10,
        "etag": 'W/"no-es-hex"',
        "url": "https://datos.juntadeandalucia.es/api/v0/openrta/all?format=json",
        "url_final": "https://otro-host.example.com/x.json",
        "last_modified": "ayer por la tarde",
    }
    res, avisos = captura.sanear_metadatos(meta, {"fecha_fuente": "no-fecha", "recuento_api": "179273"}, CONTRATO)
    assert res["etag"] is None and res["url_final"] is None and res["last_modified"] is None
    assert res["fecha_fuente"] is None and res["recuento_api"] is None
    assert res["url"].startswith("https://datos.juntadeandalucia.es/")
    assert len([a for a in avisos if a.startswith("E_METADATO")]) == 4


def test_metadatos_validos_se_normalizan():
    meta = {
        "sha256": SHA,
        "etag": '"2F122E98E3599AB22A82EFC264A870E8"',
        "last_modified": "Mon, 14 Dec 2026 12:22:43 GMT",
    }
    res, avisos = captura.sanear_metadatos(
        meta, {"fecha_fuente": "2026-12-14T04:04:45.000Z", "recuento_api": 5}, CONTRATO
    )
    assert res["etag"] == "2f122e98e3599ab22a82efc264a870e8"
    assert res["last_modified"] == "2026-12-14T12:22:43+00:00"
    assert res["fecha_fuente"].startswith("2026-12-14T04:04:45") and avisos == []


def test_sha256_invalido_es_error():
    with pytest.raises(ErrorCaptura):
        captura.sanear_metadatos({"sha256": "x"}, {}, CONTRATO)


def test_excepcion_del_motor_no_se_copia(datos, monkeypatch):
    def falla(*_a, **_k):
        raise RuntimeError("Conversion Error: 'VUT/XX/00001' titular.ficticio@example.com")

    monkeypatch.setattr(captura.fuente, "cargar_json", falla)
    r = ejecutar(datos, generar_filas(), DIA1)
    assert r["estado"] == "error" and r["motivos"] == ["E_INTERNO: excepción RuntimeError"]


def test_pii_en_manifiesto_aborta_sin_guardar(datos, monkeypatch):
    original = validacion.validar_contrato

    def contaminado(*a, **k):
        v = original(*a, **k)
        v["avisos"].append("aviso con VUT/XX/00001 dentro")
        return v

    monkeypatch.setattr(validacion, "validar_contrato", contaminado)
    r = ejecutar(datos, generar_filas(), DIA1)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_REDACTADO")
    assert Almacen(datos).capturas("bronze") == [] and Almacen(datos).capturas("quarantine") == []
    assert "VUT/XX/" not in (datos / "ops" / "pipeline_runs.jsonl").read_text(encoding="utf-8")


def test_consola_y_disco_son_el_mismo_registro(datos, capsys):
    f = escribir_json(datos.parent / "f.json", generar_filas())
    main(["capturar", "--datos", str(datos), "--local", str(f)])
    impreso = json.loads(capsys.readouterr().out)
    assert impreso == runs(datos)[-1]


# ---- 7+8: reparación de la rama geo -------------------------------------------------------------


def test_geo_se_repara_aunque_la_fuente_no_cambie(datos):
    filas = generar_filas()
    ejecutar(datos, filas, DIA1)
    subprocess.run(["git", "-C", str(datos), "update-ref", "-d", "refs/heads/geo"], check=True)
    r = ejecutar(datos, filas, DIA1.replace(hour=18))
    assert r["estado"] == "sin_cambios"
    assert geo.entradas_rama(datos) == [("2026-12-14", 0)]
    assert any("reparada" in a for a in r["avisos"])


def test_geo_no_reparable_si_la_fuente_cambio(datos):
    ejecutar(datos, generar_filas(), DIA1)
    subprocess.run(["git", "-C", str(datos), "update-ref", "-d", "refs/heads/geo"], check=True)
    r = ejecutar(datos, generar_filas(celdas_con(vut=121)), DIA2)
    assert r["estado"] == "ok"
    assert geo.entradas_rama(datos) == [("2026-12-15", 0)]  # la nueva sí; la vieja no se inventa


# ---- 9: cuarentena repetida y liberación ---------------------------------------------------------


def test_liberar_cuarentena_deja_rastro(datos):
    ejecutar(datos, generar_filas(), DIA1)
    filas_q = generar_filas(celdas_con(vut=60))
    q = ejecutar(datos, filas_q, DIA2)
    assert q["estado"] == "cuarentena"
    assert (
        main(["capturar", "--datos", str(datos), "--local", str(escribir_json(datos.parent / "q.json", filas_q))]) == 3
    )

    r = captura.liberar_cuarentena(datos, "2026-12-15", 0, "cierre masivo real comprobado en la fuente")
    assert r["estado"] == "liberada" and r["ruta"] == "bronze/openrta/capture_date=2026-12-15/rev=01"
    m = json.loads((datos / r["ruta"] / "manifest.json").read_text(encoding="utf-8"))
    assert m["liberada_de"] == q["ruta"] and m["liberacion"]["motivos_cuarentena"]
    assert (datos / q["ruta"] / "manifest.json").is_file()  # la cuarentena no se toca
    assert ("2026-12-15", 1) in geo.entradas_rama(datos)
    assert runs(datos)[-1]["tipo"] == "liberacion"
    # Ya liberada: no se repite. Y la misma fuente pasa a «sin cambios».
    assert captura.liberar_cuarentena(datos, "2026-12-15", 0, "otra vez")["motivos"][0].startswith("E_YA_LIBERADA")
    assert ejecutar(datos, filas_q, DIA3)["estado"] == "sin_cambios"


def test_liberar_rechaza_motivo_sensible(datos):
    with pytest.raises(ErrorCaptura):
        captura.liberar_cuarentena(datos, "2026-12-15", 0, "llamé al 600 111 222")


# ---- 10: una observación efectiva por fecha ------------------------------------------------------


def test_mediana_con_una_observacion_por_fecha(datos):
    ejecutar(datos, generar_filas(celdas_con(vut=100)), DIA1)
    ejecutar(datos, generar_filas(celdas_con(vut=104)), DIA1.replace(hour=18))  # rev 1 del mismo día
    assert ejecutar(datos, generar_filas(celdas_con(vut=104)), DIA2)["estado"] == "sin_cambios"
    obs = Almacen(datos).observaciones_efectivas(7)
    # Cuenta la primera aceptada del día 14 (rev 0); el 15 repite la rev 1, que es la última captura.
    assert [(c.fecha, c.rev) for c in obs] == [("2026-12-14", 0), ("2026-12-14", 1)]
    # Frente a la mediana (102), 91 es -10,8 %: cuarentena.
    assert ejecutar(datos, generar_filas(celdas_con(vut=91)), DIA3)["estado"] == "cuarentena"


def test_supersede_explicito_sustituye_a_la_primera(datos):
    ejecutar(datos, generar_filas(celdas_con(vut=100)), DIA1)
    ejecutar(datos, generar_filas(celdas_con(vut=104)), DIA1.replace(hour=18))
    alm = Almacen(datos)
    assert [c.rev for c in alm.observaciones_efectivas(7)] == [0]
    alm.registrar_ejecucion(
        {"tipo": "supersede", "estado": "ok", "capture_date": "2026-12-14", "rev": 1, "inicio_utc": DIA2.isoformat()}
    )
    assert [c.rev for c in alm.observaciones_efectivas(7)] == [1]


# ---- 11: la versión de procesamiento forma parte de la deduplicación -----------------------------


def test_cambio_de_version_reevalua_la_misma_fuente(datos):
    filas = generar_filas()
    ejecutar(datos, filas, DIA1)
    contrato_v2 = dict(CONTRATO, version=CONTRATO["version"] + 1)
    r = ejecutar(datos, filas, DIA2, contrato=contrato_v2)
    assert r["estado"] == "ok" and r["rev"] == 0 and r["capture_date"] == "2026-12-15"


# ---- 12: coordenadas ----------------------------------------------------------------------------


def test_coordenadas_invalidas_avisan_con_recuento(datos):
    filas = generar_filas()
    filas[0]["coord_x"], filas[1]["coord_y"], filas[2]["coord_x"] = "abc", "inf", "9999999,1"
    r = ejecutar(datos, filas, DIA1)
    assert r["estado"] == "ok"
    avisos = " | ".join(r["avisos"])
    assert "1 valores de coord_x no convertibles" in avisos
    assert "1 valores de coord_y no finitos" in avisos
    assert "1 coordenadas fuera del rango" in avisos
    assert r["coordenadas"]["nulas"] == 2


def test_demasiadas_coordenadas_nulas_es_cuarentena(datos):
    filas = generar_filas()
    for f in filas[:60]:
        f["coord_x"] = None
    r = ejecutar(datos, filas, DIA1)
    assert r["estado"] == "cuarentena" and any(m.startswith("geo:") for m in r["motivos"])


# ---- 13: caducidad de geo por fecha, haya captura o no -----------------------------------------


def test_geo_caduca_sin_captura_nueva(datos):
    filas = generar_filas()
    ejecutar(datos, filas, DIA1)
    r = ejecutar(datos, filas, DIA1 + dt.timedelta(days=91))
    assert r["estado"] == "sin_cambios" and r["geo"]["caducadas"] == 1
    assert geo.entradas_rama(datos) == []
    assert not any("reparada" in a for a in r["avisos"])
