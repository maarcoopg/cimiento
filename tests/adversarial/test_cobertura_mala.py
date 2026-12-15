"""F3: caídas, subidas y celdas desaparecidas con el total estable; la cuarentena no envenena la historia."""

from __future__ import annotations

import pytest

from collacion.cli import main
from tests.adversarial.util import base_buena, dia, ejecutar, n_bronce, n_cuarentena, runs
from tests.conftest import CELDAS_BASE, generar_filas

VUT = (6372, "SEVILLA", 46, "Vivienda de uso turístico")
HOTEL = (6372, "SEVILLA", 3, "Hotel")
DH = (6400, "DOS HERMANAS", 46, "Vivienda de uso turístico")
UTRERA_VUT = (6500, "UTRERA", 46, "Vivienda de uso turístico")
UTRERA_HOTEL = (6500, "UTRERA", 3, "Hotel")


def celdas(**cambios) -> dict:
    c = dict(CELDAS_BASE)
    for clave, valor in cambios.items():
        celda = {"vut": VUT, "hotel": HOTEL, "dh": DH}[clave]
        if valor is None:
            del c[celda]
        else:
            c[celda] = valor
    return c


def cuarentena(datos, c, n=1, hora=14):
    r = ejecutar(datos, generar_filas(c), dia(n, hora))
    assert r["estado"] == "cuarentena", r
    assert r["motivos"] and r["ruta"].startswith("quarantine/")
    return r


def test_caida_de_municipio_con_total_estable(datos):
    """Sevilla pierde 24 VUT y otro municipio nuevo suma 24: el total no cambia, la celda sí."""
    base_buena(datos, dias=3)
    c = celdas(vut=96)
    c[UTRERA_VUT] = 24
    r = cuarentena(datos, c)
    assert sum(CELDAS_BASE.values()) == sum(c.values())
    assert any("municipio 6372 tipo 46" in m for m in r["motivos"])
    assert not any(m.startswith("cobertura: total") for m in r["motivos"])
    assert n_bronce(datos) == 1


def test_caida_solo_de_un_tipo_con_total_estable(datos):
    base_buena(datos)
    c = celdas(hotel=30)  # -25 %
    c[(6401, "CARMONA", 46, "Vivienda de uso turístico")] = 13
    r = cuarentena(datos, c)
    assert any("municipio 6372 tipo 3" in m for m in r["motivos"])


def test_celda_desaparecida_con_total_estable(datos):
    """Los hoteles de Sevilla desaparecen y reaparecen idénticos bajo otro municipio."""
    base_buena(datos)
    c = celdas(hotel=None)
    c[UTRERA_HOTEL] = 40
    r = cuarentena(datos, c)
    assert any("desaparece la celda municipio 6372 tipo 3" in m for m in r["motivos"])


def test_municipio_entero_desaparece(datos):
    base_buena(datos)
    r = cuarentena(datos, celdas(dh=None))
    assert any("desaparece la celda municipio 6400" in m for m in r["motivos"])


def test_tipo_reetiquetado_en_toda_una_celda(datos):
    """object_type_id 46 -> 47 en Sevilla: los totales casi no cambian pero la celda 46 se vacía."""
    base_buena(datos)
    filas = generar_filas()
    for f in filas:
        if f["municipality_id"] == 6372 and f["object_type_id"] == 46:
            f["object_type_id"] = 47
    r = ejecutar(datos, filas, dia(1))
    assert r["estado"] == "cuarentena" and any("6372 tipo 46" in m for m in r["motivos"])


@pytest.mark.parametrize("vut", [145, 150, 200])
def test_subida_anomala_de_celda(datos, vut):
    base_buena(datos)
    r = cuarentena(datos, celdas(vut=vut))
    assert any("municipio 6372 tipo 46" in m and "+" in m for m in r["motivos"])


def test_subida_anomala_de_celda_con_total_estable(datos):
    """Sube Sevilla VUT un 25 % y baja el resto lo justo para mantener el total: caen otras celdas."""
    base_buena(datos)
    c = celdas(vut=150, hotel=32, dh=33)  # total 150+32+33+3 = 218 (+10 %): cae por celda y por total
    r = cuarentena(datos, c)
    assert any("6372 tipo 46" in m for m in r["motivos"])


def test_total_fuera_de_rango_sin_celdas_vigiladas(datos):
    """Muchas celdas pequeñas nuevas (< 30 cada una) que juntas desbordan el total."""
    base_buena(datos)
    c = dict(CELDAS_BASE)
    for i in range(8):
        c[(7000 + i, f"PUEBLO{i}", 46, "Vivienda de uso turístico")] = 4
    r = cuarentena(datos, c)
    assert any(m.startswith("cobertura: total") for m in r["motivos"])


def test_caida_pequena_dentro_del_umbral_pasa(datos):
    """Control negativo: -5 % en una celda y total -3 % es normal y no debe bloquear la captura diaria."""
    base_buena(datos)
    r = ejecutar(datos, generar_filas(celdas(vut=114)), dia(1))
    assert r["estado"] == "ok"


def test_captura_vacia_de_sevilla_tras_historia(datos):
    base_buena(datos)
    r = ejecutar(datos, generar_filas({}), dia(1))
    assert r["estado"] == "cuarentena" and r["motivos"]


# ---- la cuarentena no envenena la historia ------------------------------------------------------


def test_cuarentena_no_entra_en_la_mediana_de_la_siguiente(datos):
    base_buena(datos)
    cuarentena(datos, celdas(vut=60), n=1)
    # Otra captura mala distinta: sigue comparándose con la última válida (120), no con la de ayer (60).
    cuarentena(datos, celdas(vut=62), n=2)
    cuarentena(datos, celdas(vut=61), n=3)
    assert n_bronce(datos) == 1 and n_cuarentena(datos) == 3


def test_vuelta_a_la_normalidad_tras_cuarentena(datos):
    filas = base_buena(datos)
    cuarentena(datos, celdas(vut=60), n=1)
    r = ejecutar(datos, filas, dia(2))
    assert r["estado"] == "sin_cambios"  # misma fuente que la última válida
    r = ejecutar(datos, generar_filas(celdas(vut=122)), dia(3))
    assert r["estado"] == "ok"


def test_misma_cuarentena_repetida_sale_con_codigo_3_y_sin_revision_nueva(datos, tmp_path):
    from tests.adversarial.util import a_bytes

    base_buena(datos)
    malo = tmp_path / "malo.json"
    malo.write_bytes(a_bytes(generar_filas(celdas(vut=60))))
    for _ in range(3):
        assert main(["capturar", "--datos", str(datos), "--local", str(malo)]) == 3
    assert n_cuarentena(datos) == 1 and n_bronce(datos) == 1
    assert [x["estado"] for x in runs(datos)][-3:] == ["cuarentena"] * 3


def test_primera_captura_no_puede_apoyarse_en_historia_inexistente(datos):
    """Sin historia solo manda el contrato: una primera captura con duplicados no entra."""
    filas = generar_filas()
    filas[9]["registration_code"] = filas[1]["registration_code"]
    r = ejecutar(datos, filas, dia(0))
    assert r["estado"] == "cuarentena" and n_bronce(datos) == 0
    # y esa cuarentena no sirve de base: la siguiente captura buena sigue sin historia previa
    r2 = ejecutar(datos, generar_filas(), dia(1))
    assert r2["estado"] == "ok" and any("sin capturas válidas previas" in a for a in r2["avisos"])


def test_cuarentena_mismo_dia_numera_revisiones_sin_pisar(datos):
    base_buena(datos)
    a = cuarentena(datos, celdas(vut=60), n=1, hora=10)
    b = cuarentena(datos, celdas(vut=70), n=1, hora=12)
    assert a["ruta"] != b["ruta"] and (a["rev"], b["rev"]) == (0, 1)
    ok = ejecutar(datos, generar_filas(celdas(vut=121)), dia(1, 16))
    assert ok["estado"] == "ok" and ok["rev"] == 2  # numeración común a bronce y cuarentena
