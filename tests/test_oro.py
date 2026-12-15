"""Capa oro (F6): supresión, ataque de deducción, exportación y contratos. Todo con datos sintéticos."""

from __future__ import annotations

import copy
import itertools
import json
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import duckdb
import jinja2
import pytest

import cimiento
from cimiento import captura, cli, deduccion, oro
from cimiento.errores import ErrorCaptura
from tests.sinteticos import BARRIOS_ORO, construir, construir_oro
from tests.test_plata import RAIZ, construir_plata, consulta, dbt, fallidos

MARZO, ABRIL = "2026-03-05", "2026-04-02"


def publicado(valor):
    return {"estado": "publicado", "valor": valor}


SUPRIMIDO, SIN_DATO, NO_APLICA = {"estado": "suprimido"}, {"estado": "sin_dato"}, {"estado": "no_aplica"}


@pytest.fixture(scope="module")
def datos_oro(tmp_path_factory) -> Path:
    return construir_oro(tmp_path_factory.mktemp("oro") / "datos")


@pytest.fixture(scope="module")
def base(datos_oro, tmp_path_factory) -> Path:
    return construir_plata(datos_oro, tmp_path_factory.mktemp("base"))


@pytest.fixture(scope="module")
def docs(base) -> tuple[dict, dict]:
    return oro.componer(base / "plata.duckdb")


@pytest.fixture(scope="module")
def docs_marzo(tmp_path_factory) -> tuple[dict, dict]:
    """La misma historia vista a 05/03, con marzo en curso y una ausencia sin resolver."""
    raiz = tmp_path_factory.mktemp("marzo")
    return oro.componer(construir_plata(construir_oro(raiz / "datos", MARZO), raiz / "p") / "plata.duckdb")


def mes(doc: dict, m: str) -> dict:
    return next(x for x in doc["meses"] if x["mes"] == m)


def medidas(m: dict) -> list[dict]:
    campos = ("viviendas", "altas_observadas", "bajas_inferidas", "ausentes_provisionales")
    return [m[c] for c in campos]


# ---- contenido -------------------------------------------------------------------------------


def test_ciudad_por_mes(docs):
    ciudad, _ = docs
    assert [m["mes"] for m in ciudad["meses"]] == ["2026-01", "2026-02", "2026-03", "2026-04"]
    # Enero cerrado: 6 altas y 0 bajas. El cero arrastra a las altas: solas lo delatarían.
    assert medidas(mes(ciudad, "2026-01")) == [publicado(119), SUPRIMIDO, SUPRIMIDO, NO_APLICA]
    assert medidas(mes(ciudad, "2026-02")) == [SIN_DATO] * 4
    assert medidas(mes(ciudad, "2026-03")) == [publicado(116), publicado(5), publicado(8), NO_APLICA]
    # Abril, con dos observaciones: todavía no puede haberse inferido ninguna baja suya.
    assert medidas(mes(ciudad, "2026-04")) == [publicado(116), SUPRIMIDO, NO_APLICA, SUPRIMIDO]


def test_calendario(docs, docs_marzo):
    ciudad, barrios = docs
    campos = ("fecha_observacion", "dias_observados", "dias_desconocidos", "provisional", "parcial")
    esperado = {
        "2026-01": ("2026-01-30", 3, 15, False, True),
        "2026-02": (None, 0, 28, False, False),
        "2026-03": ("2026-03-05", 4, 27, False, False),
        "2026-04": ("2026-04-02", 2, 0, True, False),
    }
    for doc in (ciudad, barrios):
        assert {m["mes"]: tuple(m[c] for c in campos) for m in doc["meses"]} == esperado
    assert [m["bajas_cerradas"] for m in ciudad["meses"]] == [True, False, True, False]
    assert mes(docs_marzo[0], "2026-03")["provisional"] and not mes(docs_marzo[0], "2026-03")["bajas_cerradas"]


def test_mes_en_curso_y_su_revision(docs, docs_marzo):
    """El 05/03 hay 7 bajas y 1 ausencia sin resolver: solo se conoce su suma. Después, marzo se revisa a 8 bajas."""
    assert medidas(mes(docs_marzo[0], "2026-03")) == [publicado(116), publicado(5), SUPRIMIDO, SUPRIMIDO]
    assert mes(docs[0], "2026-03")["bajas_inferidas"] == publicado(8)
    ataque = [h for h in deduccion.atacar(*docs_marzo) if (h.tabla, h.mes) == ("ciudad", "2026-03")]
    assert {(h.medida, h.minimo, h.maximo) for h in ataque} == {
        ("bajas_inferidas", 0, 8),
        ("ausentes_provisionales", 0, 8),
    }


def test_barrios_con_supresion_primaria_y_complementaria(docs):
    _, barrios = docs
    enero = mes(barrios, "2026-01")
    publicados = {k: c["viviendas"] for k, c in enero["publicados"].items()}
    assert publicados == {"01-santa-cruz": 56, "06-triana-este": 30, "03-nervion": 12, "01-feria": 9}
    # Pequeñas, a cero, «sin barrio» y la complementaria (La Corza, 6) salen igual.
    assert {"04-amate", "11-tablada", "08-la-corza", "sin-barrio", "10-bellavista"} <= set(enero["suprimidos"])
    assert len(enero["publicados"]) + len(enero["suprimidos"]) == len(barrios["barrios"]) == 110
    assert mes(docs[0], "2026-01")["pct_con_barrio"] == SUPRIMIDO
    febrero = mes(barrios, "2026-02")
    assert (febrero["estado"], febrero["publicados"], febrero["suprimidos"]) == ("sin_dato", {}, [])


def test_modelo_distingue_suprimido_de_sin_dato(base):
    filas = consulta(base, "select month(mes), estado, count(*), count(viviendas), count(plazas) "
                           "from mart_barrio_mes group by all order by all")  # fmt: skip
    assert filas == [(1, "publicado", 4, 4, 4), (1, "suprimido", 106, 0, 0), (2, "sin_dato", 110, 0, 0),
                     (3, "publicado", 4, 4, 4), (3, "suprimido", 106, 0, 0),
                     (4, "publicado", 4, 4, 4), (4, "suprimido", 106, 0, 0)]  # fmt: skip


def test_serie_registral_aparte(docs):
    serie = docs[0]["inscripciones_registrales"]
    valores = {m["mes"]: m.get("valor") for m in serie["meses"] if m["estado"] == "publicado"}
    # 61 inscritas en 07/2019 menos las 8 que ya no están: solo se ven las supervivientes.
    assert valores == {"2016-05": 40, "2019-07": 53, "2020-01": 7, "2026-01": 6}
    assert len(serie["meses"]) == 120 and serie["fecha_observacion"] == ABRIL
    # 4 de 02/2020 (primaria), 5 de 03/2026 (complementaria), una de 2411 y los meses a cero.
    assert serie["sin_fecha_o_fuera_de_serie"] == SUPRIMIDO


def test_ciudad_pequena_no_publica_ni_el_total(tmp_path):
    """Con 2 barrios ocupados la tabla se suprime entera; con menos de 5 viviendas, también el total."""
    plata = construir_plata(construir(tmp_path / "datos", hasta=3), tmp_path / "p")
    ciudad, barrios = oro.componer(plata / "plata.duckdb")
    assert barrios["meses"][0]["publicados"] == {} and ciudad["meses"][0]["viviendas"]["estado"] == "publicado"
    assert deduccion.determinadas(ciudad, barrios) == []
    salida = construir_plata(tmp_path / "datos", tmp_path / "p2", "--vars", "{min_celda: 50}")
    ciudad, barrios = oro.componer(salida / "plata.duckdb")
    assert medidas(ciudad["meses"][0])[0] == SUPRIMIDO and barrios["meses"][0]["publicados"] == {}
    assert {m["estado"] for m in ciudad["inscripciones_registrales"]["meses"]} == {"suprimido"}


# ---- regla de supresión, de forma exhaustiva ---------------------------------------------------


def macro(nombre: str, *args) -> str:
    """El SQL de un macro de dbt, sin dbt: se prueba la regla real, no una copia."""
    texto = (RAIZ / "dbt" / "macros" / "cimiento.sql").read_text(encoding="utf-8")
    plantilla = jinja2.Environment().from_string(texto, globals={"var": {"min_celda": 5}.__getitem__})
    return str(getattr(plantilla.module, nombre)(*args))


def test_conocer_la_regla_no_determina_ninguna_celda():
    """Todas las tablas de 4 celdas de 0 a 8 viviendas con 1 o 2 plazas por vivienda: agrupadas por lo que se
    publica, cada celda suprimida admite varios valores, aunque se conozcan la regla y sus parámetros."""
    celdas = [(v, v * p) for v in range(9) for p in (1, 2) if v or p == 1]
    tablas = list(itertools.product(celdas, repeat=4))
    con = duckdb.connect()
    con.execute("create table c as select cast(row_number() over () - 1 as integer) as i, a[1] as v, a[2] as p "
                "from (select unnest(?::integer[][]) as a)", [celdas])  # fmt: skip
    n = len(celdas)
    con.execute(f"""
        create table t as
        select g, c.v as viviendas, c.p as plazas
        from range({n**4}) as r(g) cross join range(4) as k(j)
        inner join c on c.i = (g // cast({n} ** (3 - j) as bigint)) % {n}""")
    umbrales = con.execute(macro("umbral_supresion", "t", "g", "plazas")).fetchall()
    assert len(umbrales) == len(tablas)
    mundos = defaultdict(list)
    for g, umbral, total_suprimible in sorted(umbrales):
        if umbral is None or total_suprimible:
            continue
        t = tablas[g]
        visto = tuple(c if c[0] > umbral else None for c in t)
        assert all(v > umbral for v, _ in filter(None, visto)) and min(v for v, _ in t) < 5 <= umbral
        mundos[visto, sum(v for v, _ in t), sum(p for _, p in t)].append(t)
    assert len(mundos) > 200
    for (visto, _, _), posibles in mundos.items():
        for i, celda in enumerate(visto):
            if celda is None:
                assert len({t[i][0] for t in posibles}) > 1 and len({t[i][1] for t in posibles}) > 1


def test_conocer_la_regla_no_determina_ningun_movimiento():
    """Todas las combinaciones de altas, bajas y ausentes de 0 a 20, con la variación del stock a la vista."""
    oculta, salidas = macro("oculta_movimientos", "a", "b", "v"), macro("oculta_salidas", "b", "v")
    for admite_bajas, admite_ausentes in ((True, True), (True, False), (False, True)):
        sql = f"""
            with t as (
                select
                    a.x as a, case when {admite_bajas} then b.x end as b, case when {admite_ausentes} then v.x end as v
                from range(21) as a(x), range(21) as b(x), range(21) as v(x)
            )
            select distinct a, b, v, {oculta} as todo, coalesce({salidas}, false) as salidas from t"""
        mundos = defaultdict(set)
        for a, b, v, todo, sal in duckdb.execute(sql).fetchall():
            visto = (None if todo else a, None if todo or sal else b, None if todo or sal else v)
            assert all(x is None or x >= 5 for x in visto)
            mundos[visto, a - (b or 0) - (v or 0)].add((a, b, v))
        for (visto, saldo), posibles in mundos.items():
            if not -8 <= saldo <= 8:  # en los extremos el límite lo pone la rejilla, no la regla
                continue
            for i, admite in enumerate((True, admite_bajas, admite_ausentes)):
                if visto[i] is None and admite:
                    assert len({p[i] for p in posibles}) > 1, (visto, saldo)


# ---- ataque de deducción -----------------------------------------------------------------------


def test_ataque_no_determina_nada_en_la_salida(docs, docs_marzo):
    for ciudad, barrios in (docs, docs_marzo):
        hallazgos = deduccion.atacar(ciudad, barrios)
        assert {h.tabla for h in hallazgos} == {"ciudad", "barrios", "inscripciones"}
        assert [h for h in hallazgos if h.determinada] == []


def test_ataque_despeja_si_falta_la_complementaria(docs):
    """Caso construido: se publican todas las celdas menos una. La resta con el total la devuelve."""
    ciudad, barrios = copy.deepcopy(docs)
    enero = mes(barrios, "2026-01")
    for b in enero["suprimidos"]:
        enero["publicados"][b] = {"viviendas": BARRIOS_ORO.get(b, 0), "plazas": 0}
    enero["publicados"]["sin-barrio"]["viviendas"] = 2
    del enero["publicados"]["04-amate"]
    enero["suprimidos"] = ["04-amate"]
    halladas = {(h.celda, h.medida): h.minimo for h in deduccion.determinadas(ciudad, barrios)}
    assert halladas["04-amate", "viviendas"] == 3 and halladas["04-amate", "plazas"] > 0


def test_ataque_despeja_si_las_suprimidas_suman_cero():
    grupo = deduccion._atacar_grupo("barrios", "m", (20, 40), {"a": (20, 40)}, ["b", "c", "d"], 5)
    assert {(h.medida, h.minimo, h.maximo) for h in grupo} == {("viviendas", 0, 0), ("plazas", 0, 0)}


def test_ataque_usa_el_porcentaje_redondeado(docs):
    """Publicar 98,3 % de 119 con «sin barrio» suprimido la determina: 2 viviendas."""
    ciudad, barrios = copy.deepcopy(docs)
    mes(ciudad, "2026-01")["pct_con_barrio"] = publicado(98.3)
    halladas = deduccion.determinadas(ciudad, barrios)
    assert [(h.celda, h.medida, h.minimo) for h in halladas] == [("sin-barrio", "viviendas", 2)]


def test_ataque_cuadra_el_stock_con_los_movimientos(docs_marzo):
    """Suprimir solo las ausencias (1) no basta: 119 + 5 - 7 - x = 116."""
    ciudad, barrios = copy.deepcopy(docs_marzo)
    mes(ciudad, "2026-03")["bajas_inferidas"] = publicado(7)
    halladas = deduccion.determinadas(ciudad, barrios)
    assert [(h.mes, h.medida, h.minimo) for h in halladas] == [("2026-03", "ausentes_provisionales", 1)]
    with pytest.raises(ErrorCaptura, match="E_DEDUCCION"):  # cumple el esquema, pero no se publica
        validar_con_meta(ciudad, barrios)


def test_ataque_recupera_un_total_suprimido(docs):
    ciudad, barrios = copy.deepcopy(docs)
    mes(ciudad, "2026-03")["viviendas"] = SUPRIMIDO
    halladas = {(h.mes, h.medida, h.minimo) for h in deduccion.determinadas(ciudad, barrios)}
    assert ("2026-03", "viviendas", 116) in halladas


# ---- exportación -------------------------------------------------------------------------------


def validar_con_meta(ciudad: dict, barrios: dict) -> dict:
    contenidos = {"ciudad.json": oro.serializar(ciudad), "barrios.json": oro.serializar(barrios)}
    meta = oro.componer_meta(ciudad, barrios, contenidos, [])
    oro.validar({"ciudad.json": ciudad, "barrios.json": barrios, "meta.json": meta})
    return meta


def contenido(salida: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in salida.iterdir()}


@pytest.fixture(scope="module")
def exportado(datos_oro, tmp_path_factory) -> Path:
    salida = tmp_path_factory.mktemp("web") / "oro"
    assert oro.exportar(datos_oro, salida)["estado"] == "ok"
    return salida


def test_exportar_es_reproducible(datos_oro, exportado, tmp_path, capsys):
    antes = contenido(exportado)
    assert set(antes) == {"ciudad.json", "barrios.json", "meta.json"}
    assert cli.main(["exportar-oro", "--datos", str(datos_oro), "--salida", str(tmp_path / "otra")]) == 0
    assert contenido(tmp_path / "otra") == antes
    resumen = json.loads(capsys.readouterr().out)
    assert resumen["deduccion"]["determinados"] == 0 and resumen["datos_hasta"] == ABRIL
    assert oro.publicar(antes, exportado) == "sin_cambios"


def test_meta_con_atribuciones_y_huellas(exportado):
    meta = json.loads((exportado / "meta.json").read_text(encoding="utf-8"))
    textos = [a["atribucion"] for a in meta["atribuciones"] + meta["cartografias"]]
    assert all("CC BY 4.0" in t for t in textos)
    assert "Junta de Andalucía" in textos[0] and "IDE.SEVILLA" in textos[1]
    assert meta["versiones"]["cimiento"] == cimiento.__version__ and meta["parametros"]["min_celda"] == 5
    assert meta["ficheros"]["barrios.json"]["bytes"] == (exportado / "barrios.json").stat().st_size


def test_salida_sin_datos_por_alojamiento(exportado, datos_oro):
    textos = "".join(c.decode("utf-8") for c in contenido(exportado).values())
    for prohibido in ("VUT/", "codigo", "coord", "registration", "umbral", "captura", str(datos_oro), "\\"):
        assert prohibido not in textos


def test_esquema_es_una_lista_blanca(docs):
    """Ni un campo de más ni un valor junto a «suprimido», en ningún nivel."""
    validar_con_meta(*docs)
    alteraciones = (
        lambda c, b: c.update(extra=1),
        lambda c, b: mes(c, "2026-01")["altas_observadas"].update(valor=6),
        lambda c, b: mes(b, "2026-01").update(umbral=6),
        lambda c, b: mes(b, "2026-01")["publicados"].update({"VUT/XX/00001": {"viviendas": 9, "plazas": 9}}),
        lambda c, b: mes(b, "2026-01")["publicados"].update({"04-amate": {"viviendas": 3, "plazas": 9}}),
    )
    for alterar in alteraciones:
        ciudad, barrios = copy.deepcopy(docs)
        alterar(ciudad, barrios)
        with pytest.raises(ErrorCaptura, match="E_ESQUEMA_ORO"):
            validar_con_meta(ciudad, barrios)
    ciudad, barrios = copy.deepcopy(docs)
    barrios["barrios"][0]["nombre"] = "VUT/SE/00001"
    with pytest.raises(ErrorCaptura, match="E_PRIVACIDAD"):
        validar_con_meta(ciudad, barrios)


def test_si_falla_dbt_se_conserva_el_ultimo_oro(exportado, tmp_path, capsys):
    salida = tmp_path / "oro"
    shutil.copytree(exportado, salida)
    antes = contenido(salida)
    datos = construir_oro(tmp_path / "datos", "2026-01-30")
    capturas = sorted((datos / "bronze" / "openrta").rglob("openrta.parquet"))
    capturas[-1].write_bytes(capturas[0].read_bytes())  # no coincide con su manifiesto
    assert cli.main(["exportar-oro", "--datos", str(datos), "--salida", str(salida)]) == 1
    error = capsys.readouterr().err
    assert "E_DBT" in error and "bronce_integro" in error and "VUT/" not in error and str(tmp_path) not in error
    assert contenido(salida) == antes and [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []


def test_cambio_de_directorio_atomico(tmp_path, monkeypatch):
    salida = tmp_path / "oro"
    assert oro.publicar({"a.json": b"1", "b.json": b"1"}, salida) == "ok"
    reemplazar = os.replace

    def falla_al_final(origen, destino):
        if Path(origen).name == ".oro.nuevo":
            raise OSError("disco lleno")
        reemplazar(origen, destino)

    monkeypatch.setattr(os, "replace", falla_al_final)
    with pytest.raises(OSError):
        oro.publicar({"a.json": b"2", "b.json": b"2"}, salida)
    monkeypatch.undo()
    assert contenido(salida) == {"a.json": b"1", "b.json": b"1"}
    # Proceso muerto entre los dos cambios de nombre: la siguiente exportación recupera y sigue.
    os.replace(salida, tmp_path / ".oro.anterior")
    assert oro.publicar({"a.json": b"1", "b.json": b"1"}, salida) == "sin_cambios"
    assert oro.publicar({"a.json": b"3", "b.json": b"3"}, salida) == "ok"
    assert [p.name for p in tmp_path.iterdir()] == ["oro"]
    (salida / "ajeno.txt").write_text("no es nuestro", encoding="utf-8")
    with pytest.raises(ErrorCaptura, match="E_SALIDA"):
        oro.publicar({"a.json": b"4", "b.json": b"4"}, salida)


# ---- contratos, catálogo y versión de proceso ---------------------------------------------------


def test_cambiar_un_tipo_rompe_el_build(base, datos_oro, tmp_path):
    """El contrato de oro se comprueba antes de crear la tabla: la anterior sigue ahí."""
    proyecto, salida = tmp_path / "dbt", tmp_path / "p"
    shutil.copytree(RAIZ / "dbt", proyecto, ignore=shutil.ignore_patterns("target", "logs"))
    salida.mkdir()
    shutil.copy(base / "plata.duckdb", salida)
    env = os.environ | {
        "CIMIENTO_DATOS": str(datos_oro),
        "CIMIENTO_PLATA": str(salida / "plata.duckdb"),
        "DBT_TARGET_PATH": str(salida / "target"),
        "DBT_LOG_PATH": str(salida / "logs"),
        "PYTHONUTF8": "1",
    }

    def ejecutar() -> subprocess.CompletedProcess:
        orden = [sys.executable, "-m", "dbt.cli.main", "--no-use-colors", "run", "--select", "mart_barrio_mes"]
        orden += ["--project-dir", str(proyecto), "--profiles-dir", str(proyecto)]
        return subprocess.run(orden, cwd=RAIZ, env=env, capture_output=True, encoding="utf-8")

    assert ejecutar().returncode == 0
    modelo = proyecto / "models" / "oro" / "mart_barrio_mes.sql"
    sql = modelo.read_text(encoding="utf-8")
    cambiado = sql.replace("then c.plazas end as plazas", "then cast(c.plazas as varchar) end as plazas")
    assert cambiado != sql
    modelo.write_text(cambiado, encoding="utf-8")
    r = ejecutar()
    assert r.returncode != 0 and "contract" in r.stdout and "plazas" in r.stdout
    tipos = dict(consulta(salida, "select column_name, data_type from duckdb_columns() "
                                  "where table_name = 'mart_barrio_mes'"))  # fmt: skip
    assert tipos["plazas"] == "INTEGER"


def test_sin_catalogo_de_barrios_el_build_falla(tmp_path, monkeypatch):
    """Sin catálogo no habría barrios a cero y su ausencia los delataría."""
    datos = construir_oro(tmp_path / "datos", "2026-01-14")
    monkeypatch.setenv("CIMIENTO_CARTOGRAFIA", str(tmp_path / "no-existe"))
    assert dbt(datos, tmp_path / "p").returncode != 0
    assert "barrios_en_catalogo" in fallidos(tmp_path / "p")


def test_subir_la_version_no_reevalua_el_bronce(monkeypatch):
    antes = captura.version_proceso({"version": 1})
    assert antes == "contrato-v1+cimiento-0.3.0"  # la de las capturas ya archivadas
    monkeypatch.setattr(cimiento, "__version__", "9.9.9")
    assert captura.version_proceso({"version": 1}) == antes
