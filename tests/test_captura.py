"""Captura diaria (F2) con datos sintéticos: inmutabilidad, cuarentena, atomicidad y privacidad."""

from __future__ import annotations

import datetime as dt
import json
import subprocess
from pathlib import Path

import pytest

from collacion import captura, geo, privacidad
from collacion.almacen import Almacen
from collacion.barrios import COLUMNAS as COLUMNAS_BARRIOS
from collacion.cli import main
from collacion.errores import ErrorCaptura
from tests.conftest import CELDAS_BASE, EMAIL_FALSO, TELEFONO_FALSO, escribir_json, generar_filas

DIA1 = dt.datetime(2026, 12, 14, 14, 0, tzinfo=dt.UTC)
DIA2 = dt.datetime(2026, 12, 15, 14, 0, tzinfo=dt.UTC)
DIA3 = dt.datetime(2026, 12, 16, 14, 0, tzinfo=dt.UTC)
VUT_SEVILLA = (6372, "SEVILLA", 46, "Vivienda de uso turístico")


def ejecutar(datos: Path, filas: list[dict], ahora: dt.datetime, **kw) -> dict:
    origen = escribir_json(datos.parent / f"fuente-{ahora:%Y%m%d%H%M%S}-{len(filas)}.json", filas)

    def descargador(_url, destino):
        destino.write_bytes(origen.read_bytes())
        from collacion import fuente

        return {"url": "sintetica", "sha256": fuente.sha256_fichero(destino), "bytes_recibidos": 1}

    return captura.capturar(datos, descargador=descargador, consultas=lambda: {"fecha_fuente": None}, ahora=ahora, **kw)


def celdas_con(**cambios) -> dict:
    c = dict(CELDAS_BASE)
    for clave, n in cambios.items():
        c[{"vut": VUT_SEVILLA}[clave]] = n
    return c


def runs(datos: Path) -> list[dict]:
    return [json.loads(x) for x in (datos / "ops" / "pipeline_runs.jsonl").read_text(encoding="utf-8").splitlines()]


def test_primera_captura_valida(datos):
    r = ejecutar(datos, generar_filas(), DIA1)
    assert r["estado"] == "ok", r
    assert r["ruta"] == "bronze/openrta/capture_date=2026-12-14/rev=00"
    m = json.loads((datos / r["ruta"] / "manifest.json").read_text(encoding="utf-8"))
    assert m["estado"] == "valida" and m["ficheros"]["openrta.parquet"]["filas"] == 198
    assert "coord_x" not in m["ficheros"]["openrta.parquet"]["columnas"]
    assert m["cobertura"]["6372|46"] == 120
    assert geo.entradas_rama(datos) == [("2026-12-14", 0)]
    assert runs(datos)[-1]["estado"] == "ok"
    assert ".staging/" in (datos / ".gitignore").read_text(encoding="utf-8")


def test_reejecucion_misma_fuente_no_duplica(datos):
    filas = generar_filas()
    ejecutar(datos, filas, DIA1)
    r = ejecutar(datos, filas, DIA1.replace(hour=15))
    assert r["estado"] == "sin_cambios"
    assert r["igual_a"] == "bronze/openrta/capture_date=2026-12-14/rev=00"
    assert len(Almacen(datos).capturas("bronze")) == 1
    assert [x["estado"] for x in runs(datos)] == ["ok", "sin_cambios"]


def test_reejecucion_con_fuente_nueva_crea_revision_sin_sobrescribir(datos):
    ejecutar(datos, generar_filas(), DIA1)
    rev0 = datos / "bronze/openrta/capture_date=2026-12-14/rev=00/openrta.parquet"
    antes = rev0.read_bytes()
    r = ejecutar(datos, generar_filas(celdas_con(vut=121)), DIA1.replace(hour=16))
    assert r["estado"] == "ok" and r["rev"] == 1
    assert rev0.read_bytes() == antes
    assert [(c.fecha, c.rev) for c in Almacen(datos).capturas("bronze")] == [("2026-12-14", 0), ("2026-12-14", 1)]


def test_cuarentena_por_caida_de_celda(datos):
    ejecutar(datos, generar_filas(), DIA1)
    r = ejecutar(datos, generar_filas(celdas_con(vut=60)), DIA2)
    assert r["estado"] == "cuarentena"
    assert r["ruta"].startswith("quarantine/openrta/capture_date=2026-12-15/rev=00")
    assert any("municipio 6372 tipo 46" in m for m in r["motivos"])
    m = json.loads((datos / r["ruta"] / "manifest.json").read_text(encoding="utf-8"))
    assert m["estado"] == "cuarentena" and m["motivos"]
    # No cuenta como captura válida; sus coordenadas sí van a geo (por si se libera).
    assert len(Almacen(datos).capturas("bronze")) == 1
    assert geo.entradas_rama(datos) == [("2026-12-14", 0), ("2026-12-15", 0)]
    # La misma fuente otra vez sigue en cuarentena, sin crear otra revisión.
    r2 = ejecutar(datos, generar_filas(celdas_con(vut=60)), DIA2.replace(hour=15))
    assert r2["estado"] == "cuarentena" and r2["igual_a"] == r["ruta"] and r2["motivos"] == r["motivos"]
    assert len(Almacen(datos).capturas("quarantine")) == 1


def test_cuarentena_por_total(datos):
    ejecutar(datos, generar_filas(), DIA1)
    celdas = dict(CELDAS_BASE)
    celdas[(6500, "UTRERA", 46, "Vivienda de uso turístico")] = 25  # celda nueva: +12,6 % en el total
    r = ejecutar(datos, generar_filas(celdas), DIA2)
    assert r["estado"] == "cuarentena"
    assert any(m.startswith("cobertura: total") for m in r["motivos"])


def test_celda_pequena_que_desaparece_no_bloquea(datos):
    ejecutar(datos, generar_filas(), DIA1)
    celdas = dict(CELDAS_BASE)
    del celdas[(6401, "CARMONA", 46, "Vivienda de uso turístico")]  # mediana 3 < 5
    assert ejecutar(datos, generar_filas(celdas), DIA2)["estado"] == "ok"


def test_cuarentena_por_contrato_duplicado_y_columna(datos):
    filas = generar_filas()
    filas[1]["registration_code"] = filas[0]["registration_code"].lower()
    r = ejecutar(datos, filas, DIA1)
    assert r["estado"] == "cuarentena"
    assert any("duplicados" in m for m in r["motivos"])

    filas = generar_filas()
    for f in filas:
        del f["postal_code"]
    r = ejecutar(datos, filas, DIA2)
    assert r["estado"] == "cuarentena"
    assert any("faltan columnas ['postal_code']" in m for m in r["motivos"])
    assert Almacen(datos).capturas("bronze") == []


def test_cuarentena_por_tipo_no_convertible(datos):
    filas = generar_filas()
    filas[3]["registration_date"] = "15/01/2020"
    r = ejecutar(datos, filas, DIA1)
    assert r["estado"] == "cuarentena"
    assert any("registration_date no convierten" in m for m in r["motivos"])


def test_fallo_a_mitad_no_deja_nada_visible(datos, monkeypatch):
    def romper(self, destino, manifiesto):
        raise OSError("disco lleno simulado")

    monkeypatch.setattr(Almacen, "_escribir_manifiesto", romper)
    r = ejecutar(datos, generar_filas(), DIA1)
    assert r["estado"] == "error"
    alm = Almacen(datos)
    assert alm.capturas("bronze") == [] and alm.capturas("quarantine") == []
    assert not (datos / "bronze/openrta/capture_date=2026-12-14/rev=00").exists()
    assert geo.entradas_rama(datos) == []
    monkeypatch.undo()
    assert ejecutar(datos, generar_filas(), DIA1.replace(hour=15))["estado"] == "ok"


def test_revision_huerfana_se_aparta(datos):
    huerfana = datos / "bronze/openrta/capture_date=2026-12-13/rev=00"
    huerfana.mkdir(parents=True)
    (huerfana / "openrta.parquet").write_bytes(b"incompleto")
    r = ejecutar(datos, generar_filas(), DIA1)
    assert r["estado"] == "ok"
    assert not huerfana.exists()
    assert any("incompletas apartadas" in a for a in r["avisos"])


def test_cerrojo_impide_dos_escritores(datos):
    Almacen(datos).preparar()
    (datos / ".staging" / "captura.lock").write_text("123", encoding="utf-8")
    r = ejecutar(datos, generar_filas(), DIA1)
    assert r["estado"] == "error" and "otra captura en curso" in r["motivos"][0]


def test_rama_geo_caduca_por_fecha_en_un_solo_commit(datos):
    config = captura.cargar_config()
    config["geo"]["retener_dias"] = 1
    for i, dia in enumerate((DIA1, DIA2, DIA3)):
        assert ejecutar(datos, generar_filas(celdas_con(vut=120 + i)), dia, config=config)["estado"] == "ok"
    assert geo.entradas_rama(datos) == [("2026-12-15", 0), ("2026-12-16", 0)]
    n = subprocess.run(["git", "-C", str(datos), "rev-list", "--count", "geo"], capture_output=True, text=True)
    assert n.stdout.strip() == "1"
    # La rama principal no tiene coordenadas en ningún fichero.
    assert not list(datos.rglob("geo.parquet"))


def test_pii_en_columna_permitida_aborta_sin_guardar(datos):
    filas = generar_filas()
    filas[0]["categories"] = EMAIL_FALSO
    r = ejecutar(datos, filas, DIA1)
    assert r["estado"] == "error" and r["motivos"][0].startswith("E_PRIVACIDAD")
    assert EMAIL_FALSO not in json.dumps(r)
    assert not (datos / "bronze").exists() or not list((datos / "bronze").rglob("*.parquet"))


def test_sin_pii_en_salidas_ni_logs(datos, capsys):
    fuente = escribir_json(datos.parent / "f.json", generar_filas())
    assert main(["capturar", "--datos", str(datos), "--local", str(fuente)]) == 0
    assert main(["capturar", "--datos", str(datos), "--local", str(fuente)]) == 0  # sin cambios
    salida = capsys.readouterr().out
    log = (datos / "ops" / "pipeline_runs.jsonl").read_text(encoding="utf-8")
    for texto in (salida, log):
        assert privacidad.problemas_texto(texto) == []
        for prohibido in (EMAIL_FALSO, TELEFONO_FALSO, "Titular Ficticio", "Calle Ficticia", "VUT/XX/"):
            assert prohibido not in texto
    for ruta in datos.rglob("*"):
        if ruta.is_file() and ".git" not in ruta.parts:
            contenido = ruta.read_bytes()
            for prohibido in (EMAIL_FALSO, TELEFONO_FALSO, "Titular Ficticio", "Calle Ficticia", "235001,5"):
                assert prohibido.encode() not in contenido, (ruta, prohibido)
            if ruta.suffix == ".parquet":
                c = captura.contrato_mod.cargar_contrato()
                permitidas = COLUMNAS_BARRIOS if "asignacion_barrio" in ruta.parts else c["columns"]
                assert privacidad.problemas_parquet(ruta, set(permitidas)) == []


def test_cli_codigo_de_salida_cuarentena(datos):
    f1 = escribir_json(datos.parent / "a.json", generar_filas())
    f2 = escribir_json(datos.parent / "b.json", generar_filas(celdas_con(vut=10)))
    assert main(["capturar", "--datos", str(datos), "--local", str(f1)]) == 0
    assert main(["capturar", "--datos", str(datos), "--local", str(f2)]) == 3


def test_registro_sensible_se_redacta():
    assert privacidad.problemas_registro({"motivos": ["fallo en VUT/XX/01234"]}) == ["codigo_registro"]
    assert privacidad.problemas_registro({"fuente": {"sha256": "6" * 64}}) == []
    assert "coordenada" in privacidad.problemas_texto("x=235001,5")


def test_importar_captura_f0(datos, tmp_path):
    import duckdb

    from collacion import contrato as contrato_mod
    from collacion import fuente

    c = contrato_mod.cargar_contrato()
    origen = escribir_json(tmp_path / "f0.json", generar_filas())
    f0 = tmp_path / "f0" / "2026-12-14"
    f0.mkdir(parents=True)
    con = duckdb.connect()
    fuente.cargar_json(con, origen)
    ficheros = {}
    for nombre, cols in (("openrta.parquet", c["columns"]), ("geo.parquet", c["geo_columns"])):
        ruta = f0 / nombre
        sel = contrato_mod.expresion_select(cols)
        con.execute(f"copy (select {sel} from src where province_id = 11) to '{ruta.as_posix()}' (format parquet)")
        ficheros[nombre] = {"sha256": fuente.sha256_fichero(ruta), "bytes": ruta.stat().st_size, "filas": 198}
    manifiesto = {"fuente": "openrta", "capture_date": "2026-12-14", "fuente_sha256": "abc", "ficheros": ficheros}
    (f0 / "manifest.json").write_text(json.dumps(manifiesto), encoding="utf-8")

    r = captura.importar_captura_f0(datos, f0)
    assert r["estado"] == "ok" and r["ruta"] == "bronze/openrta/capture_date=2026-12-14/rev=00"
    assert geo.entradas_rama(datos) == [("2026-12-14", 0)]
    assert captura.importar_captura_f0(datos, f0)["estado"] == "sin_cambios"
    # Un Parquet alterado no se importa.
    (f0 / "openrta.parquet").write_bytes(b"alterado")
    with pytest.raises(ErrorCaptura):
        captura.importar_captura_f0(Path(tmp_path / "otro"), f0)


@pytest.mark.parametrize(("recuento", "avisa"), [(203, False), (204, False), (250, True), (100, True)])
def test_recuento_de_la_api_con_tolerancia(datos, recuento, avisa):
    """La fuente tiene 203 registros; con un 1 % de tolerancia, una diferencia pequeña no avisa."""
    config = captura.cargar_config()
    config["fuente"]["recuento_tolerancia"] = 0.01
    origen = escribir_json(datos.parent / "f.json", generar_filas())

    def descargador(_url, destino):
        destino.write_bytes(origen.read_bytes())
        return {"sha256": captura.fuente.sha256_fichero(destino), "bytes_recibidos": 1}

    consultas = {"fecha_fuente": None, "recuento_api": recuento}
    r = captura.capturar(datos, config=config, descargador=descargador, consultas=lambda: consultas, ahora=DIA1)
    assert r["estado"] == "ok" and r["recuento"] == {"api": recuento, "fichero": 203}
    assert any("la API cuenta" in a for a in r["avisos"]) is avisa
