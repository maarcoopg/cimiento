"""F3: la cuarentena solo sale por liberación explícita, con rastro, una vez y sin datos sensibles."""

from __future__ import annotations

import json

import pytest

from collacion import captura
from collacion.almacen import Almacen
from collacion.cli import main
from collacion.errores import ErrorCaptura
from tests.adversarial.test_cobertura_mala import celdas
from tests.adversarial.util import auditar_datos, base_buena, dia, ejecutar, n_bronce, n_cuarentena, runs
from tests.conftest import generar_filas

MOTIVO = "cierre masivo real comprobado en la fuente"


def con_cuarentena(datos):
    base_buena(datos)
    q = ejecutar(datos, generar_filas(celdas(vut=60)), dia(1))
    assert q["estado"] == "cuarentena"
    return q


def foto(datos) -> dict:
    return {p: p.read_bytes() for p in (datos / "quarantine").rglob("*") if p.is_file()}


def test_la_cuarentena_no_se_libera_sola_por_reejecutar(datos):
    con_cuarentena(datos)
    for h in (15, 16):
        r = ejecutar(datos, generar_filas(celdas(vut=60)), dia(1, h))
        assert r["estado"] == "cuarentena"
    assert n_bronce(datos) == 1


def test_dos_cuarentenas_iguales_en_dias_distintos_no_se_autoconfirman(datos):
    """PLAN §3.1.5 prevé liberación automática tras 2 confirmaciones; hoy no existe: sigue en cuarentena."""
    con_cuarentena(datos)
    for n in (2, 3, 4):
        assert ejecutar(datos, generar_filas(celdas(vut=60)), dia(n))["estado"] == "cuarentena"
    assert n_bronce(datos) == 1


def test_liberar_deja_rastro_y_no_toca_la_cuarentena(datos):
    q = con_cuarentena(datos)
    antes = foto(datos)
    r = captura.liberar_cuarentena(datos, "2026-12-15", 0, MOTIVO)
    assert r["estado"] == "liberada" and r["liberada_de"] == q["ruta"]
    assert foto(datos) == antes
    m = json.loads((datos / r["ruta"] / "manifest.json").read_text(encoding="utf-8"))
    assert m["liberada_de"] == q["ruta"] and m["liberacion"]["motivo"] == MOTIVO
    assert runs(datos)[-1]["tipo"] == "liberacion"
    auditar_datos(datos, r)


def test_liberar_dos_veces(datos):
    con_cuarentena(datos)
    captura.liberar_cuarentena(datos, "2026-12-15", 0, MOTIVO)
    r = captura.liberar_cuarentena(datos, "2026-12-15", 0, MOTIVO)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_YA_LIBERADA")
    assert n_bronce(datos) == 2


@pytest.mark.parametrize(
    "fecha,rev",
    [("2026-12-13", 0), ("2026-12-15", 5), ("2026-12-15", -1), ("1999-01-01", 0), ("no-fecha", 0), ("", 0)],
)
def test_liberar_lo_que_no_existe(datos, fecha, rev):
    con_cuarentena(datos)
    antes = n_bronce(datos)
    r = captura.liberar_cuarentena(datos, fecha, rev, MOTIVO)
    assert r["estado"] == "error" and n_bronce(datos) == antes


def test_liberar_una_captura_valida_como_si_fuera_cuarentena(datos):
    base_buena(datos)  # solo bronce
    r = captura.liberar_cuarentena(datos, "2026-12-13", 0, MOTIVO)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_NO_EXISTE")
    assert n_bronce(datos) == 1


@pytest.mark.parametrize(
    "fecha",
    [
        "2026-12-15/../../../bronze/openrta/capture_date=2026-12-13",
        "../../bronze/openrta/capture_date=2026-12-13",
        "2026-12-15/../../../../../../../etc",
    ],
)
def test_liberar_con_ruta_trampa(datos, fecha):
    """Una fecha con `..` no puede apuntar a otra zona (p. ej. relabelar bronce como cuarentena)."""
    con_cuarentena(datos)
    antes = n_bronce(datos)
    r = captura.liberar_cuarentena(datos, fecha, 0, MOTIVO)
    assert r["estado"] == "error" and n_bronce(datos) == antes


@pytest.mark.parametrize(
    "motivo",
    [
        "",
        "  ",
        "ok",
        "x" * 301,
        "llamé al 600 111 222",
        "me lo dijo titular.ficticio@example.com",
        "revisado VUT/SE/00012 en la fuente",
        "coordenada 235001,5 revisada",
    ],
)
def test_motivo_invalido_o_sensible_se_rechaza_sin_tocar_nada(datos, motivo):
    con_cuarentena(datos)
    antes = n_bronce(datos)
    with pytest.raises(ErrorCaptura):
        captura.liberar_cuarentena(datos, "2026-12-15", 0, motivo)
    assert n_bronce(datos) == antes
    auditar_datos(datos)


def test_liberar_con_otra_captura_en_curso_falla(datos):
    con_cuarentena(datos)
    alm = Almacen(datos)
    (alm.staging / "captura.lock").write_text("1")
    r = captura.liberar_cuarentena(datos, "2026-12-15", 0, MOTIVO)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_CERROJO")
    assert (alm.staging / "captura.lock").exists() and n_bronce(datos) == 1
    (alm.staging / "captura.lock").unlink()


def test_tras_liberar_la_misma_fuente_es_sin_cambios_y_cuenta_como_historia(datos):
    con_cuarentena(datos)
    captura.liberar_cuarentena(datos, "2026-12-15", 0, MOTIVO)
    assert ejecutar(datos, generar_filas(celdas(vut=60)), dia(2))["estado"] == "sin_cambios"
    # la liberada es ahora la referencia: 120 ya sería una subida del 100 % frente a 60
    r = ejecutar(datos, generar_filas(celdas(vut=125)), dia(3))
    assert r["estado"] == "cuarentena"


def test_cli_liberar_codigos_de_salida(datos):
    con_cuarentena(datos)
    args = ["liberar-cuarentena", "--datos", str(datos), "--fecha", "2026-12-15", "--rev", "0", "--motivo", MOTIVO]
    assert main(args) == 0
    assert main(args) == 1  # ya liberada
    assert n_cuarentena(datos) == 1
